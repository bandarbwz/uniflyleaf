"""University team management for verified, loopback-only Pilot sessions."""

import re

from university_api.pilot_access import PilotAccess, PilotError, uuid_value
from university_api.pilot_students import delivery

SETTINGS_ROUTES = re.compile(
    r"admin/(?:access|settings(?:/invitations(?:/[^/]+)?|/members/[^/]+/(?:permissions|status))?)"
)
ADMIN_INVITATION_ACCEPT = "admin-invitations/accept"


def invalid_settings():
    return PilotError(400, "invalid_input", "Provide a valid team action and the current record revision.")


def accept_admin_invitation(handler, university, read_body):
    if handler.command != "POST":
        raise PilotError(404, "not_found", "This invitation route is unavailable.")
    access = PilotAccess(handler.headers.get("Authorization"))
    body = read_body(handler)
    if body.keys() != {"token"} or not isinstance(body["token"], str) or not re.fullmatch(r"[a-f0-9]{64}", body["token"]):
        raise PilotError(404, "invitation_unavailable", "Invitation unavailable.")
    result = access.rpc("pilot_team_accept", university, p_token=body["token"])
    return handler.send_json(200, result)


def handle_settings(handler, store, path, read_body):
    university = store.university
    if handler.command == "GET" and path == "admin/access":
        store.require_admin(university)
        return handler.send_json(200, store.rpc("pilot_admin_access", university))

    store.require_owner(university)
    parts = path.split("/")[2:]
    if handler.command == "GET" and not parts:
        return handler.send_json(200, store.rpc("pilot_team_settings", university))
    if handler.command != "POST" or not parts:
        raise PilotError(404, "not_found", "This settings route is unavailable.")

    body = read_body(handler)
    if parts[0] == "invitations":
        if len(parts) == 1 and body.keys() == {"email"} and isinstance(body["email"], str) and len(body["email"]) <= 254:
            return handler.send_json(201, delivery(store.rpc("pilot_team_invite", university, p_email=body["email"])))
        if (len(parts) == 2 and body.keys() == {"action", "confirm"}
                and body["action"] in ("resend", "revoke") and body["confirm"] is True):
            result = store.rpc("pilot_team_invitation_action", university, p_invitation=uuid_value(parts[1]),
                               p_action=body["action"])
            return handler.send_json(200, delivery(result))
        raise invalid_settings()

    revision = body.get("revision")
    if type(revision) is not int or not 0 <= revision <= 2_147_483_647:
        raise invalid_settings()
    member = uuid_value(parts[1])
    if parts[2] == "permissions":
        permissions = body.get("permissions")
        if (body.keys() != {"revision", "permissions"} or not isinstance(permissions, list)
                or len(permissions) > 32 or any(not isinstance(value, str) or not re.fullmatch(r"[a-z_]{1,48}", value)
                                                 for value in permissions)):
            raise invalid_settings()
        result = store.rpc("pilot_team_permissions", university, p_member=member, p_revision=revision,
                           p_permissions=permissions)
    else:
        if (body.keys() != {"revision", "action", "confirm"} or body["confirm"] is not True
                or body["action"] not in ("suspend", "reactivate", "revoke")):
            raise invalid_settings()
        result = store.rpc("pilot_team_member_action", university, p_member=member, p_revision=revision,
                           p_action=body["action"])
    return handler.send_json(200, result)
