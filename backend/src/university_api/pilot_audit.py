"""Read-only access to the authorized, privacy-filtered university audit trail."""

from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from datetime import date
import hmac
import json
import re
from secrets import token_bytes
from urllib.parse import parse_qsl

from university_api.pilot_access import PilotError, uuid_value

AUDIT_ROUTES = re.compile(r"admin/audit(?:/(?:knowledge|event|platform|credit)-[1-9][0-9]{0,18})?")
CURSOR_KEY = token_bytes(32)
MAX_CURSOR = 33_000
FILTER_KEYS = {"q", "category", "action", "actor", "from", "to"}


def invalid_query():
    return PilotError(400, "invalid_input", "Enter valid audit filters and a date range.")


def invalid_cursor():
    return PilotError(400, "audit_cursor_invalid", "This audit page is no longer available. Start from the first page.")


def encode_cursor(position):
    body = json.dumps(position, separators=(",", ":"), sort_keys=True).encode("utf-8")
    signature = hmac.digest(CURSOR_KEY, body, "sha256")
    return urlsafe_b64encode(signature + body).decode("ascii").rstrip("=")


def decode_cursor(token, university, filters):
    if len(token) > MAX_CURSOR or re.fullmatch(r"[a-zA-Z0-9_-]+", token) is None:
        raise invalid_cursor()
    try:
        decoded = b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        signature, body = decoded[:32], decoded[32:]
        if (urlsafe_b64encode(decoded).decode("ascii").rstrip("=") != token
                or not hmac.compare_digest(signature, hmac.digest(CURSOR_KEY, body, "sha256"))):
            raise ValueError
        position = json.loads(body)
        if not isinstance(position, dict) or position.get("tenant") != university or position.get("filters") != filters:
            raise ValueError
    except (Base64Error, ValueError):
        raise invalid_cursor() from None
    return position


def audit_query(query):
    if len(query) > MAX_CURSOR + 2500:
        raise invalid_query()
    try:
        pairs = parse_qsl(query, strict_parsing=True, errors="strict", max_num_fields=8)
    except ValueError:
        raise invalid_query() from None
    params = dict(pairs)
    if len(params) != len(pairs) or params.keys() - FILTER_KEYS - {"limit", "cursor"}:
        raise invalid_query()
    token = params.pop("cursor", None)
    limit = params.pop("limit", "25")
    if re.fullmatch(r"[1-9][0-9]?", limit) is None or int(limit) > 50:
        raise invalid_query()
    filters = {key: value.strip() for key, value in params.items() if value.strip()}
    for key, value in filters.items():
        if len(value) > (100 if key == "q" else 80) or not value.isprintable():
            raise invalid_query()
        if key in {"from", "to"}:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except ValueError:
                raise invalid_query() from None
    if filters.get("from", "") > filters.get("to", "9999-12-31"):
        raise invalid_query()
    if "actor" in filters:
        filters["actor"] = uuid_value(filters["actor"])
    return filters, int(limit), token


def handle_audit(handler, store, path, query):
    if handler.command != "GET":
        raise PilotError(404, "not_found", "This audit route is unavailable.")
    university = store.university
    store.require_admin(university)
    if store.rpc("pilot_audit_access", university).get("allowed") is not True:
        raise PilotError(403, "forbidden", "Audit History requires View Audit History permission.")
    if path != "admin/audit":
        source, original_id = path.rsplit("/", 1)[1].split("-")
        if query or int(original_id) > 9_223_372_036_854_775_807:
            raise invalid_query()
        result = store.rpc("pilot_audit_record", university, p_source=source, p_id=int(original_id))
    else:
        filters, limit, token = audit_query(query)
        position = decode_cursor(token, university, filters) if token is not None else None
        result = store.rpc("pilot_audit_list", university, p_filters=filters, p_limit=limit, p_cursor=position)
        for field in ("page_cursor", "next_cursor"):
            if result.get(field) is not None:
                result[field] = encode_cursor(result[field])
    return handler.send_json(200, result)
