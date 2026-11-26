"""Local university onboarding and server-verified Pilot context routing."""

from hashlib import sha256
import hmac
import re
from urllib.parse import urlsplit

from university_api.gemini_review import evidence_payload, exact_mock, verified_ids
from university_api.pilot_access import PilotAccess, PilotError, UNIVERSITIES_PATH, uuid_value
from university_api.pilot_academic import CONTEXT_CUE
from university_api.pilot_knowledge import send_file
from university_api.tenant_corpus import language_for, select_evidence, verified_manifest

DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
TOKEN = re.compile(r"[a-f0-9]{64}")
TENANT_ROUTES = re.compile(UNIVERSITIES_PATH + r"/([^/]+)/(owner-invitations/accept|onboarding(?:/(?:domains|preview(?:/[^/]+/[1-9][0-9]{0,8}/pdf)?))?)")
GLOBAL_ROUTES = frozenset("/api/pilot/" + route for route in (
    "contexts", "context", "applications", "local/platform", "local/dns", "local/delivery", "local/inbox",
))
APPLICATION_FIELDS = {
    "university": 160, "country": 80, "website": 253, "representative": 120,
    "position": 120, "email": 254, "contact": 160, "notes": 1500,
}
PLATFORM_ACTIONS = {"review", "approve", "reject", "provision", "invite_owner", "resend_owner", "revoke_owner", "activate"}


def route_matches(path):
    return path in GLOBAL_ROUTES or TENANT_ROUTES.fullmatch(path) is not None


def invalid():
    return PilotError(400, "invalid_input", "Provide valid onboarding information.")


def unavailable():
    return PilotError(404, "onboarding_unavailable", "This onboarding resource is unavailable.")


def application_data(body):
    if body.keys() != APPLICATION_FIELDS.keys() | {"kind"} or body["kind"] not in ("demo", "application"):
        raise invalid()
    fields = {"kind": body["kind"]}
    for field, size in APPLICATION_FIELDS.items():
        value = body[field]
        if not isinstance(value, str) or len(value) > size:
            raise invalid()
        value = value.strip()
        if (not value and field != "notes") or any(not char.isprintable() and (field != "notes" or char != "\n") for char in value):
            raise invalid()
        fields[field] = value
    try:
        url = urlsplit(fields["website"])
        host = url.hostname
        if (url.scheme != "https" or not host or not DOMAIN.fullmatch(host) or url.username is not None
                or url.password is not None or url.port is not None or url.query or url.fragment
                or not fields["website"].isprintable()):
            raise ValueError
        email = fields["email"].lower()
        user, domain = email.split("@")
        if not re.fullmatch(r"[^\s@]+", user) or len(user)>64 or DOMAIN.fullmatch(domain) is None:
            raise ValueError
    except (TypeError, ValueError):
        raise invalid() from None
    fields.update(email=email, website_host=host.removeprefix("www."))
    return fields


def local_services(handler):
    # There is no environment flag or HTTP switch to construct this object.
    services = getattr(handler.server, "pilot_onboarding_local", None)
    if services is None:
        raise unavailable()
    return services


def submit_application(handler, read_body):
    services = local_services(handler)
    fields = application_data(read_body(handler))
    bucket = hmac.digest(services.worker.encode("ascii"), handler.client_address[0].encode("ascii"), sha256).hex()
    result = services.submit(fields, bucket)
    if result.get("error") == "application_rate":
        raise PilotError(429, "application_rate", "Too many applications were submitted. Try again later.")
    if result.get("status") != "received":
        raise invalid()
    return handler.send_json(202, result)


def verified_access(handler):
    return PilotAccess(handler.headers.get("Authorization"))


def need_platform(access):
    if not any(item["role"] == "platform_owner" for item in access.rpc("pilot_contexts", None)["contexts"]):
        raise PilotError(403, "forbidden", "Platform approval is unavailable.")


def handle_global(handler, path, read_body):
    route = path.removeprefix("/api/pilot/")
    method = handler.command
    if route == "applications" and method == "POST":
        return submit_application(handler, read_body)
    if route == "contexts" and method == "GET":
        return handler.send_json(200, verified_access(handler).rpc("pilot_contexts", None))
    if route == "context" and method == "POST":
        access = verified_access(handler)
        data = read_body(handler)
        if data.keys() != {"context"} or not isinstance(data["context"], str):
            raise invalid()
        context = "platform" if data["context"] == "platform" else uuid_value(data["context"])
        return handler.send_json(200, access.rpc("pilot_context_select", None, p_context=context))
    if not route.startswith("local/"):
        raise unavailable()
    services = local_services(handler)
    access = verified_access(handler)
    if route == "local/inbox" and method == "GET":
        return handler.send_json(200, access.rpc("pilot_mock_inbox", None, p_worker=services.worker))
    need_platform(access)
    if route == "local/platform" and method == "GET":
        return handler.send_json(200, access.rpc("pilot_platform_applications", None, p_worker=services.worker))
    if method != "POST":
        raise unavailable()
    data = read_body(handler)
    if route == "local/platform" and data.keys() == {"application", "action", "slug"}:
        if (not isinstance(data["action"], str) or data["action"] not in PLATFORM_ACTIONS
                or (data["slug"] is not None and (not isinstance(data["slug"], str) or len(data["slug"])>63))):
            raise invalid()
        result = access.rpc("pilot_platform_onboarding", None, p_application=uuid_value(data["application"]),
                            p_action=data["action"], p_slug=data["slug"], p_worker=services.worker)
    elif route == "local/delivery" and data.keys() == {"fail"} and type(data["fail"]) is bool:
        result = access.rpc("pilot_mock_delivery", None, p_worker=services.worker, p_fail=data["fail"])
    elif route == "local/dns" and data.keys() == {"domain", "value"}:
        domain = mock_domain(data["domain"])
        if not isinstance(data["value"], str) or not re.fullmatch(r"uniflyleaf=[a-f0-9]{64}", data["value"]):
            raise invalid()
        services.dns["_uniflyleaf." + domain] = data["value"]
        result = {"status": "recorded"}
    else:
        raise invalid()
    return handler.send_json(200, result)


def mock_domain(value):
    if not isinstance(value, str) or len(value)>240:
        raise invalid()
    value = value.strip().lower().removesuffix(".")
    if not value.endswith(".invalid") or DOMAIN.fullmatch(value) is None:
        raise invalid()
    return value


def preview(store, question, worker, conflict_check):
    slot = store.rpc("pilot_onboarding_preview_slot", store.university, p_worker=worker)
    versions, registrations = store.versions(), store.registrations()
    material = store.managed_material(versions)
    eligible = [row for row in versions if row.get("effective_at") and
                verified_manifest(row, material.get((row["document_id"], row["version"])))["kind"] in (
                    "pdf", "instruction", "image",
                )]
    eligible_keys = {(row["document_id"], row["version"]) for row in eligible}
    eligible_registrations = {source: row for source, row in registrations.items()
                              if (row["document_id"], row["version"]) in eligible_keys}
    language = language_for(question, None, "")
    evidence = select_evidence(store.university, eligible, eligible_registrations, question, "", (),
                               managed=material, owner_publications_only=True)
    citations = []
    answer = "I could not verify this from the available handbook."
    if CONTEXT_CUE.search(question):
        answer = "An academic context is required. This preview uses university-wide sources."
    elif evidence and conflict_check(evidence):
        answer = "The available handbook sources disagree. Confirm the rule with the university."
    elif evidence:
        package = evidence_payload(store.university, evidence, language)
        allowed = {item["source_id"]: item["text"] for item in package}
        approved = set(verified_ids(exact_mock({"question":question,"language":language,"evidence":package}), allowed))
        download_permissions = {}
        for item in evidence:
            if item.id not in approved:
                continue
            path = f"{UNIVERSITIES_PATH}/{store.university}/onboarding/preview/{item.document_id}/{item.version}/pdf"
            key = (item.document_id, item.version)
            if item.kind == "managed_pdf" and key not in download_permissions:
                detail = store.rpc("pilot_knowledge_version", store.university, p_document=item.document_id, p_version=item.version)
                download_permissions[key] = detail.get("allow_download") is True
            citations.append({"id":item.id,"title":item.title,"quote":allowed[item.id],
                              "pdf_page":item.page if item.kind == "managed_pdf" else None,
                              "pdf_url":path if download_permissions.get(key) else None})
        if citations:
            answer = "\n".join(item["quote"] for item in citations)
    store.authorize_current(versions, registrations)
    return {"text":answer,"sources":citations,"remaining":slot["remaining"]}


def handle_tenant(handler, match, read_body, store_class, conflict_check):
    university, route = match.groups()
    university = uuid_value(university)
    method = handler.command
    if route == "owner-invitations/accept" and method == "POST":
        data = read_body(handler)
        if data.keys() != {"token"} or not isinstance(data["token"], str) or not TOKEN.fullmatch(data["token"]):
            raise invalid()
        access = verified_access(handler)
        return handler.send_json(200, access.rpc("pilot_first_owner_accept", university, p_token=data["token"]))
    store = store_class(handler.headers.get("Authorization"), university)
    store.require_owner(university)
    if route == "onboarding" and method == "GET":
        return handler.send_json(200, store.rpc("pilot_onboarding_status", university))
    if route == "onboarding" and method == "POST":
        data = read_body(handler)
        if (data.keys() != {"stage", "submit"} or type(data["stage"]) is not int
                or data["stage"] not in range(1, 5) or type(data["submit"]) is not bool):
            raise invalid()
        return handler.send_json(200, store.rpc("pilot_onboarding_save", university,
                                                p_stage=data["stage"], p_submit=data["submit"]))
    services = local_services(handler)
    if route == "onboarding/domains" and method == "POST":
        data = read_body(handler)
        if data.keys() != {"domain","action"} or data["action"] not in ("start","verify","revoke"):
            raise invalid()
        domain = mock_domain(data["domain"])
        proof = services.dns.get("_uniflyleaf." + domain) if data["action"] == "verify" else None
        return handler.send_json(200, store.rpc("pilot_domain_action", university, p_domain=domain,
                                               p_action=data["action"], p_worker=services.worker, p_record=proof))
    if route == "onboarding/preview" and method == "POST":
        data = read_body(handler)
        question = data.get("question")
        if data.keys() != {"question"} or not isinstance(question, str) or not question.strip() or len(question)>1000 or "\0" in question:
            raise invalid()
        return handler.send_json(200, preview(store,question.strip(),services.worker,conflict_check))
    if route.endswith("/pdf") and method in ("GET","HEAD"):
        _, _, source, version, _ = route.split("/")
        return send_file(handler, store.rpc("pilot_onboarding_preview_pdf", university, p_document=uuid_value(source),
                                            p_version=int(version), p_worker=services.worker))
    raise unavailable()


def handle_onboarding(handler, path, read_body, store_class, conflict_check):
    match = TENANT_ROUTES.fullmatch(path)
    if match:
        return handle_tenant(handler,match,read_body,store_class,conflict_check)
    return handle_global(handler,path,read_body)
