"""Local pilot student administration, registration and synthetic invite delivery."""

import csv
from io import StringIO
import json
import re

from university_api.pilot_access import PilotAccess, PilotError, uuid_value

REGISTRATION = "/api/pilot/registration"
STUDENT_ROUTES = re.compile(
    r"admin/students(?:/(?:invitations(?:/(?:bulk|[0-9a-fA-F-]+))?|template|settings|limits|"
    r"[0-9a-fA-F-]+/(?:status|decision|academic|eligibility|limits)))?"
)
LIMIT_FIELDS = {
    f"{kind}_{period}" for kind in ("questions", "conversations") for period in ("day", "week", "month")
}
MAX_CSV_BYTES = 32_768
MAX_CSV_ROWS = 100


def invalid(message="Check the student management request."):
    return PilotError(400, "invalid_input", message)


def body_json(handler, limit=70_000):
    if handler.headers.get_content_type() != "application/json" or handler.headers.get("Transfer-Encoding"):
        raise PilotError(415, "invalid_input", "Use application/json.")
    try:
        size = int(handler.headers.get("Content-Length", "0"))
        if size > limit:
            raise PilotError(413, "invalid_input", "The student management request is too large.")
        if size < 1:
            raise ValueError()
        body = json.loads(handler.rfile.read(size))
        if isinstance(body, dict):
            return body
    except (ValueError, RecursionError):
        pass
    raise invalid()


def csv_emails(value):
    if not isinstance(value, str) or "\0" in value:
        raise invalid("Choose a valid UTF-8 CSV.")
    try:
        if len(value.encode()) > MAX_CSV_BYTES:
            raise PilotError(413, "invalid_input", "CSV files are limited to 32 KiB.")
        reader = csv.reader(StringIO(value.removeprefix("\ufeff"), newline=""), strict=True)
        header = next(reader, [])
        if [column.strip().lower() for column in header] != ["email"]:
            raise invalid("Use the example CSV with a single email column.")
        emails = []
        for row in reader:
            if len(emails) >= MAX_CSV_ROWS:
                raise invalid("A CSV can contain up to 100 invitation rows.")
            emails.append(row[0].strip().lower() if len(row) == 1 and len(row[0].strip()) <= 254 else None)
    except (UnicodeError, csv.Error):
        raise invalid("The CSV is malformed.") from None
    if not emails:
        raise invalid("Add at least one student email.")
    return emails


def send_template(handler):
    # Only fixed cells are exported. Student-provided values never enter this CSV.
    data = b"email\r\nstudent@example.invalid\r\n"
    handler.send_response(200)
    handler.send_header("Content-Type", "text/csv; charset=utf-8")
    handler.send_header("Content-Disposition", 'attachment; filename="student-invitations.csv"')
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(data)


def delivery(result):
    """Show the one-time code only to the authorized inviter in the local demo."""
    result = dict(result)
    if "token" in result:
        result["local_delivery_code"] = result.pop("token")
    return result


def handle_registration(handler):
    if handler.command != "POST" or body_json(handler, 256):
        raise invalid("Send an empty request to register with your verified email.")
    access = PilotAccess(handler.headers.get("Authorization"))
    return handler.send_json(200, access.rpc("pilot_student_register", None))


def handle_students(handler, store, path):
    store.require_admin(store.university)
    parts = path.split("/")[2:]
    if handler.command == "GET":
        if not parts:
            return handler.send_json(200, store.rpc("pilot_students_admin", store.university))
        if parts == ["template"]:
            feed = store.rpc("pilot_students_admin", store.university)
            if not feed["permissions"]["invite"]:
                raise PilotError(403, "forbidden", "Invitation management is unavailable.")
            return send_template(handler)
        if len(parts) == 2 and parts[-1] == "eligibility":
            return handler.send_json(200, store.rpc("pilot_student_eligibility", store.university,
                p_user=uuid_value(parts[0]), p_audience=None))
        if parts[-1] == "limits":
            student = uuid_value(parts[0]) if len(parts) == 2 else None
            return handler.send_json(200, store.rpc("pilot_student_limits", store.university, p_student=student))
    if handler.command != "POST" or not parts:
        raise PilotError(404, "not_found", "This student management action is unavailable.")
    body = body_json(handler)
    if parts == ["invitations"] and body.keys() == {"email"} and isinstance(body["email"], str):
        if not 1 <= len(body["email"]) <= 254 or "\0" in body["email"]:
            raise invalid("Provide a valid student email.")
        return handler.send_json(201, delivery(store.invite_student(store.university, body["email"])))
    if parts == ["invitations", "bulk"] and body.keys() == {"csv", "batch", "confirm"}:
        if type(body["confirm"]) is not bool or (not body["confirm"] and body["batch"] is not None):
            raise invalid()
        result = store.rpc("pilot_student_invite_batch", store.university, p_emails=csv_emails(body["csv"]),
                           p_batch=uuid_value(body["batch"]) if body["confirm"] else None, p_confirm=body["confirm"])
        return handler.send_json(200, {**result, "rows": [delivery(row) for row in result["rows"]]})
    if len(parts) == 2 and parts[0] == "invitations" and body.keys() == {"action"}:
        result = store.rpc("pilot_student_invitation_action", store.university, p_invitation=uuid_value(parts[1]),
                           p_action=choice(body["action"], ("resend", "revoke")))
        return handler.send_json(200, delivery(result))
    if parts == ["settings"] and body.keys() == {"settings", "domains"}:
        fields, domains = body["settings"], body["domains"]
        if (not isinstance(fields, dict) or fields.keys() != {"individual","bulk","domain","automatic"}
                or any(type(value) is not bool for value in fields.values()) or not isinstance(domains, list)
                or len(domains)>100 or any(not isinstance(domain, str) or not 1<=len(domain)<=253 or "\0" in domain for domain in domains)):
            raise invalid()
        return handler.send_json(200, store.rpc("pilot_student_registration_settings", store.university,
                                               p_settings=fields, p_domains=domains))
    action = parts[-1]
    student = uuid_value(parts[0]) if len(parts) == 2 else None
    if action == "limits" and body.keys() == {"limits"}:
        limits = body["limits"]
        if not isinstance(limits, dict) or limits.keys() - LIMIT_FIELDS or any(
            value is not None and (type(value) is not int or not 0 <= value <= 10_000) for value in limits.values()
        ):
            raise invalid("Use an integer from 0 to 10,000 or Unlimited.")
        return handler.send_json(200, store.rpc("pilot_student_limits_save", store.university,
                                               p_student=student, p_limits=limits))
    if student is not None and action in {"status", "decision"} and body.keys() == {"action"}:
        rpc, choices = ("pilot_student_status", ("suspend", "reactivate", "revoke")) if action == "status" else (
            "pilot_student_registration_decide", ("approve", "reject"))
        return handler.send_json(200, store.rpc(rpc, store.university, p_student=student, p_action=choice(body["action"], choices)))
    if student is not None and action == "eligibility" and body.keys() == {"audience"}:
        return handler.send_json(200, store.rpc("pilot_student_eligibility", store.university, p_user=student,
            p_audience=choice(body["audience"], ("local", "international", "unknown"))))
    if student is not None and action == "academic" and body.keys() == {"programme", "intake", "additional"}:
        additional = body["additional"]
        if not isinstance(additional, list) or len(additional)>9 or any(
            not isinstance(row, dict) or row.keys() != {"programme","intake"} for row in additional
        ):
            raise invalid("Choose valid programme and intake pairs.")
        records = [{key: uuid_value(value) for key, value in row.items()} for row in additional]
        return handler.send_json(200, store.rpc("pilot_student_academic", store.university, p_user=student,
                p_primary=uuid_value(body["programme"]), p_intake=uuid_value(body["intake"]), p_additional=records))
    raise invalid()


def choice(value, allowed):
    if value not in allowed:
        raise invalid()
    return value
