"""Authorize pilot routes with verified Supabase sessions and tenant-scoped SQL."""

import json
import os
import re
from uuid import UUID

from university_api.private_chats import AccountError, StudentChats

UNIVERSITIES_PATH = "/api/pilot/universities"
ROUTE = re.compile(
    UNIVERSITIES_PATH + r"/([^/]+)(/capacity|/invitations|/invitations/accept|"
    r"/invitations/revoke|/students/revoke)?"
)
RPC_ERRORS = {
    "platform_unavailable": (404, "This platform resource is unavailable."),
    "university_unavailable": (404, "This university is unavailable."),
    "subscription_unavailable": (404, "This subscription period is unavailable."),
    "subscription_ineligible": (409, "An eligible active subscription is required."),
    "invalid_subscription_transition": (409, "This subscription change conflicts with its lifecycle. Use a renewal or separate credit adjustment."),
    "subscription_overlap": (409, "Subscription dates overlap an existing confirmed period."),
    "revision_conflict": (409, "This contract changed. Refresh before saving."),
    "seat_reduction": (409, "The allowance cannot be lower than occupied and reserved seats."),
    "credit_adjustment_exceeds_balance": (409, "This adjustment would reduce the balance below existing reservations or usage."),
    "onboarding_unavailable": (404, "This onboarding resource is unavailable."),
    "onboarding_incomplete": (409, "Complete the required setup before submitting or activating the university."),
    "onboarding_slug_taken": (409, "This university identifier is already in use."),
    "domain_unverified": (409, "The expected DNS proof was not found or has expired."),
    "domain_unavailable": (409, "This domain is unavailable for verification."),
    "preview_limit": (429, "The university's onboarding preview allowance is used for today."),
    "team_changed": (409, "This administrator record changed. Refresh before saving."),
    "permission_dependency": (400, "Select the required grants or remove the dependent permission."),
    "audit_unavailable": (404, "This audit record is unavailable."),
    "audit_cursor_invalid": (400, "This audit page is no longer available. Start from the first page."),
    "branding_name": (400, "Enter a university display name of 1–160 characters without line breaks."),
    "branding_color": (400, "Use a six-digit hexadecimal color for every theme token."),
    "branding_light_primary_contrast": (400, "The Light Mode primary color needs more contrast. Choose a darker color."),
    "branding_light_secondary_contrast": (400, "The Light Mode secondary color needs more contrast. Choose a darker color."),
    "branding_dark_primary_contrast": (400, "The Dark Mode primary color needs more contrast. Choose a lighter color."),
    "branding_dark_secondary_contrast": (400, "The Dark Mode secondary color needs more contrast. Choose a lighter color."),
    "branding_changed": (409, "The branding draft changed. Reload it before making another edit."),
    "branding_logo_unavailable": (404, "The authorized branding logo is unavailable."),
    "forbidden": (403, "University access is unavailable."),
    "invalid_input": (400, "Invalid university request."),
    "draft_unavailable": (404, "This question is unavailable for a knowledge draft."),
    "knowledge_unavailable": (404, "This knowledge record is unavailable."),
    "knowledge_changed": (409, "This draft has changed. Reopen it before saving or deleting."),
    "knowledge_schedule": (409, "The validity range is invalid or conflicts with an existing version schedule."),
    "knowledge_ocr_pending": (409, "Extract and review the missing text before publishing."),
    "knowledge_conflict": (409, "Resolve flagged conflicts or provide an authorized override reason."),
    "academic_scope_required": (409, "Confirm an eligible academic scope on the draft before publishing."),
    "academic_relationship": (400, "The academic relationship is invalid or is not selectable in this university."),
    "academic_duplicate": (409, "This academic name, code or alias is already reserved in this university."),
    "invalid_email": (400, "Enter a valid email address."),
    "invitation_unavailable": (404, "Invitation unavailable."),
    "membership_unavailable": (404, "Membership unavailable."),
    "invite_pending": (409, "An invitation for this address is already pending."),
    "invalid_state": (409, "The student record changed or the action is unavailable."),
    "registration_unavailable": (409, "Registration is unavailable for this method or verified email."),
    "idempotency_conflict": (409, "This import identifier is already bound to another file."),
    "seat_limit": (409, "No pilot seats are available."),
    "already_member": (409, "This address already has a university membership record."),
}


class PilotError(AccountError):
    def __init__(self, status, code, message):
        super().__init__(status, message)
        self.code = code


def uuid_value(value):
    try:
        return str(UUID(value))
    except (AttributeError, TypeError, ValueError):
        raise PilotError(400, "invalid_id", "Invalid identifier.") from None


class PilotAccess:
    def __init__(self, authorization):
        self.store = StudentChats(authorization)

    def memberships(self, university_id=None):
        params = {
            "select": "university_id,role,pilot_universities!inner(slug,display_name)",
            "order": "university_id",
        }
        if university_id is not None:
            params["university_id"] = "eq." + uuid_value(university_id)
        rows = self.store.request("GET", "/rest/v1/pilot_memberships", params=params)
        return [
            {"university_id": row["university_id"], "role": row["role"],
             "slug": row["pilot_universities"]["slug"],
             "display_name": row["pilot_universities"]["display_name"]}
            for row in rows
        ]

    def require_membership(self, university_id, role=None):
        rows = self.memberships(university_id)
        if not rows or (role is not None and rows[0]["role"] != role):
            raise PilotError(403, "forbidden", RPC_ERRORS["forbidden"][1])
        return rows[0]

    def require_student(self, university_id):
        return self.require_membership(university_id, "student")

    def require_admin(self, university_id):
        return self.require_membership(university_id, "university_admin")

    def require_owner(self, university_id):
        self.require_admin(university_id)
        if self.rpc("pilot_admin_access", university_id).get("owner") is not True:
            raise PilotError(403, "forbidden", "This action requires the University Owner.")

    def rpc(self, name, university_id, **fields):
        result = self.store.request("POST", "/rest/v1/rpc/" + name, json={
            **({"p_university": uuid_value(university_id)} if university_id is not None else {}), **fields,
        })
        if not isinstance(result, dict) or not result:
            raise PilotError(503, "unavailable", "Pilot access is temporarily unavailable.")
        if "error" in result:
            code = result["error"]
            if not isinstance(code, str) or code not in RPC_ERRORS:
                raise PilotError(503, "unavailable", "Pilot access is temporarily unavailable.")
            status, message = RPC_ERRORS[code]
            raise PilotError(status, code, message)
        return result

    def capacity(self, university_id):
        self.require_owner(university_id)
        return self.rpc("pilot_seat_capacity", university_id)

    def invite_student(self, university_id, email):
        return self.rpc("pilot_invite_student", university_id, p_email=email)

    def accept_invitation(self, university_id, token):
        return self.rpc("pilot_accept_invitation", university_id, p_token=token)

    def revoke_invitation(self, university_id, invitation_id):
        return self.rpc("pilot_revoke_invitation", university_id, p_invitation=uuid_value(invitation_id))

    def revoke_student(self, university_id, user_id):
        return self.rpc("pilot_revoke_student", university_id, p_student=uuid_value(user_id))


POST_ACTIONS = {
    "/invitations": ("invite_student", "email"),
    "/invitations/accept": ("accept_invitation", "token"),
    "/invitations/revoke": ("revoke_invitation", "invitation_id"),
    "/students/revoke": ("revoke_student", "user_id"),
}


def read_value(handler, name):
    if handler.headers.get_content_type() != "application/json":
        raise PilotError(415, "invalid_body", "Use application/json.")
    if handler.headers.get("Transfer-Encoding"):
        raise PilotError(400, "invalid_body", "Unsupported transfer encoding.")
    try:
        size = int(handler.headers.get("Content-Length", "0"))
        if size > 2048:
            raise PilotError(413, "invalid_body", "Pilot request is too large.")
        if size <= 0:
            raise ValueError()
        body = json.loads(handler.rfile.read(size))
        if isinstance(body, dict) and body.keys() == {name} and isinstance(body[name], str):
            return body[name]
    except (ValueError, RecursionError):
        pass
    raise PilotError(400, "invalid_body", "Invalid pilot request.")


def pilot_request(handler):
    route = ROUTE.fullmatch(handler.path)
    if not handler.server.accounts or os.getenv("PILOT_MEMBERSHIPS_ENABLED") != "true":
        return handler.send_json(404, {"code": "not_found", "error": "Route not found."})
    try:
        if handler.command == "GET" and handler.path == UNIVERSITIES_PATH:
            access = PilotAccess(handler.headers.get("Authorization"))
            return handler.send_json(200, {"memberships": access.memberships()})
        if route:
            university_id, action = route.groups()
            if handler.command == "GET" and action in (None, "/capacity"):
                access = PilotAccess(handler.headers.get("Authorization"))
                result = (access.capacity(university_id) if action
                          else access.require_membership(university_id))
                return handler.send_json(200, result)
            if handler.command == "POST" and action in POST_ACTIONS:
                access = PilotAccess(handler.headers.get("Authorization"))
                method, field = POST_ACTIONS[action]
                result = getattr(access, method)(university_id, read_value(handler, field))
                return handler.send_json(201 if action == "/invitations" else 200, result)
        return handler.send_json(404, {"code": "not_found", "error": "Route not found."})
    except PilotError as exc:
        return handler.send_json(exc.status, {"code": exc.code, "error": str(exc)})
    except AccountError as exc:
        if exc.status == 401:
            return handler.send_json(401, {"code": "sign_in_required", "error": "Sign in again."})
        if exc.status == 403:
            return handler.send_json(403, {"code": "forbidden", "error": RPC_ERRORS["forbidden"][1]})
        return handler.send_json(503, {"code": "unavailable", "error": "Pilot access is temporarily unavailable."})
