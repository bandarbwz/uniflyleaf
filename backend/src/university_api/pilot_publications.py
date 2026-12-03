"""Authorized pilot event publications and original poster delivery."""

from base64 import b64decode
from datetime import datetime
from io import BytesIO
import json
import os
import re

from PIL import Image

from university_api.pilot_access import PilotError, uuid_value

EVENT_FIELDS = "id,university_id,title,venue,starts_at,description,status,source_id,quote,has_poster"
EVENT_ROUTES = re.compile(r"(?:events(?:/[^/]+/poster)?|admin/(?:events(?:/[^/]+/(?:poster|publish|cancel))?|event-audit))")
ANNOUNCEMENT_ROUTES = re.compile(
    r"(?:admin/)?announcements(?:/[0-9a-fA-F-]+(?:/[0-9]{1,9}/poster|/publish|/withdraw|/cancel-schedule|/dismiss)?)?"
)
POSTER_FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG"}
MAX_POSTER = 2 * 1024 * 1024


def enabled():
    return os.getenv("PILOT_PUBLICATIONS_ENABLED") == "true"


def events(store, *, administrative=False):
    if not enabled():
        return []
    if administrative:
        store.require_admin(store.university)
        filters = {}
    else:
        filters = {"status": "eq.published"}
    return store.rows("events", EVENT_FIELDS, order="starts_at.asc,id.asc", **filters)


def event_topics(question, published):
    normalized = " ".join(re.findall(r"\w+", question.casefold()))
    matches = {
        "event:" + row["id"] for row in published
        if " " + " ".join(re.findall(r"\w+", row["title"].casefold())) + " " in " " + normalized + " "
    }
    if matches:
        return matches
    generic = re.fullmatch(
        r"(?:(?:what|which) (?:are the )?(?:upcoming |published )?events(?: are (?:coming up|available))?|upcoming events|list (?:the )?events)",
        normalized,
    )
    return {"event:" + row["id"] for row in published} if generic else set()


def publication_rpc(store, resource, action, **args):
    result = store.store.request("POST", f"/rest/v1/rpc/pilot_{resource}_{action}",
                                 json={"p_university": store.university, **args})
    if not isinstance(result, dict):
        raise PilotError(503, "unavailable", "University publications are unavailable.")
    code = result.get("error")
    if code is None:
        return result
    errors = {
        "forbidden": (403, "University admin access is required."),
        "not_found": (404, "This publication or poster is unavailable."),
        "invalid_input": (400, "Check the publication fields, audience, content and validity dates."),
        "invalid_state": (409, "The publication has changed. Reload it and try again."),
        "validity_gap": (409, "Choose an effective date before the current announcement expires."),
        "schedule_exists": (409, "Cancel the existing scheduled version before publishing a replacement."),
        "poster_required": (409, "Upload a poster before publishing."),
        "catalog_full": (409, "Cancel an existing event before publishing another one."),
    }
    status, message = errors.get(code, (503, "Event storage is unavailable."))
    raise PilotError(status, code, message)


def event_rpc(store, action, **args):
    return publication_rpc(store, "event", action, **args)


def announcement_rpc(store, action, **args):
    return publication_rpc(store, "announcement", action, **args)


def payload(handler, limit):
    if handler.headers.get_content_type() != "application/json" or handler.headers.get("Transfer-Encoding"):
        raise PilotError(415, "invalid_input", "Use application/json.")
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        if length > limit:
            raise PilotError(413, "too_large", "Choose a PNG or JPEG of at most 2 MB.")
        if length > 0:
            result = json.loads(handler.rfile.read(length))
            if isinstance(result, dict):
                return result
    except (ValueError, RecursionError):
        pass
    raise PilotError(400, "invalid_input", "Invalid publication request.")


def original_poster(mime, encoded):
    try:
        if mime not in POSTER_FORMATS or not isinstance(encoded, str):
            raise ValueError()
        data = b64decode(encoded, validate=True)
        if not 8 <= len(data) <= MAX_POSTER:
            raise ValueError()
        with Image.open(BytesIO(data), formats=[POSTER_FORMATS[mime]]) as preview:
            if preview.width * preview.height > 12_000_000:
                raise ValueError()
            preview.verify()
    except (ValueError, OSError, TypeError, Image.DecompressionBombError):
        raise PilotError(400, "invalid_poster", "Choose a valid PNG or JPEG of at most 2 MB.") from None
    return data


def event_fields(body):
    if body.keys() != {"title", "venue", "starts_at", "description"} or not all(isinstance(v, str) for v in body.values()):
        raise PilotError(400, "invalid_input", "Provide a title, venue and start time.")
    try:
        start = datetime.fromisoformat(body["starts_at"])
        if start.tzinfo is None or not 2020 <= start.year < 2100:
            raise ValueError()
    except ValueError:
        raise PilotError(400, "invalid_input", "Provide a valid event time and time zone.") from None
    return {"p_" + key: (" ".join(value.split()) if key != "starts_at" else start.isoformat())
            for key, value in body.items()}


def handle_publication(handler, store, path):
    if not enabled():
        raise PilotError(404, "not_found", "This route is unavailable.")
    parts = path.split("/")
    if parts[0] == "admin":
        store.require_admin(store.university)
    if handler.command == "GET" and path in {"events", "admin/events", "admin/event-audit"}:
        if path.startswith("admin/"):
            announcement_rpc(store, "feed", p_admin=True, p_id=None)
        if path == "admin/event-audit":
            result = store.rows("event_audit", "event_id,actor_id,action,occurred_at", order="id.desc", limit="60")
            store.require_admin(store.university)
            return handler.send_json(200, {"audit": result})
        result = events(store, administrative=path.startswith("admin/"))
        store.require_membership(store.university)
        return handler.send_json(200, {"events": result})
    if handler.command in {"GET", "HEAD"} and parts[0] == "events" and len(parts) == 3:
        result = event_rpc(store, "poster", p_event=uuid_value(parts[1]))
        store.require_membership(store.university)
        return send_poster(handler, result)
    if handler.command == "POST" and parts[0] == "admin":
        if path == "admin/events":
            result = event_rpc(store, "create", **event_fields(payload(handler, 4096)))
            return handler.send_json(201, result)
        if len(parts) == 4:
            event_id = uuid_value(parts[2])
            if parts[3] == "poster":
                body = payload(handler, 2_797_000)
                if body.keys() != {"mime", "original"}:
                    raise PilotError(400, "invalid_poster", "Choose a valid poster.")
                original_poster(body["mime"], body["original"])
                result = event_rpc(store, "upload", p_event=event_id, p_mime=body["mime"], p_original=body["original"])
            elif parts[3] in {"publish", "cancel"} and not payload(handler, 256):
                result = event_rpc(store, "transition", p_event=event_id, p_action=parts[3])
            else:
                raise PilotError(400, "invalid_input", "Invalid event action.")
            return handler.send_json(200, result)
    raise PilotError(404, "not_found", "This route is unavailable.")


def send_poster(handler, file):
    mime = file["mime"]
    data = original_poster(mime, file["original"])
    extension = "png" if mime == "image/png" else "jpg"
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Content-Disposition", f'inline; filename="poster.{extension}"')
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    if handler.command == "GET":
        handler.wfile.write(data)


def invalid_announcement():
    return PilotError(400, "invalid_input", "Check the publication fields, audience, content and validity dates.")


def announcement_identifier(value, *, optional=False):
    if optional and value is None:
        return None
    if type(value) is not int or not 0 <= value <= 999_999_999:
        raise invalid_announcement()
    return value


def announcement_date(value):
    if value is None:
        return None
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None or not 2020 <= result.year < 2100:
            raise ValueError()
    except (TypeError, ValueError):
        raise invalid_announcement() from None
    return result.isoformat()


def save_announcement(handler, store, document):
    from university_api.pilot_knowledge import validate_upload

    # Check grants before processing a potentially large upload. SQL rechecks
    # both capabilities, membership and revision inside the write transaction.
    access = announcement_rpc(store, "feed", p_admin=True, p_id=document)
    if not access["permissions"]["write"]:
        raise PilotError(403, "forbidden", "Announcement editing is unavailable.")
    body = payload(handler, 2_850_000)
    required = {"title", "body", "poster_text", "poster_verified", "targets", "revision", "from_version", "remove_poster"}
    if not required <= body.keys() <= required | {"file"} or not all(
        isinstance(body[key], str) and "\0" not in body[key] for key in ("title", "body", "poster_text")
    ) or not all(type(body[key]) is bool for key in ("poster_verified", "remove_poster")):
        raise invalid_announcement()
    targets = body["targets"]
    if not isinstance(targets, list) or len(targets) > 20:
        raise invalid_announcement()
    targets = [uuid_value(target) for target in targets]
    try:
        if not 1 <= len(body["title"].strip()) <= 120 or len((body["body"] + body["poster_text"]).encode()) > 4800:
            raise invalid_announcement()
        body["title"].encode()
    except UnicodeError:
        raise invalid_announcement() from None
    file = validate_upload("image", body["file"]) if "file" in body else None
    return announcement_rpc(store, "save", p_id=document, p_revision=announcement_identifier(body["revision"], optional=True),
        p_from=announcement_identifier(body["from_version"], optional=True), p_title=body["title"], p_body=body["body"],
        p_poster_text=body["poster_text"], p_verified=body["poster_verified"], p_targets=targets,
        p_file={key: file[key] for key in ("mime", "original")} if file else None, p_remove=body["remove_poster"],
        p_worker=os.getenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", "") if file else None)


def handle_announcements(handler, store, path):
    if not enabled():
        raise PilotError(404, "not_found", "This route is unavailable.")
    parts = path.split("/")
    administrative = parts[0] == "admin"
    tail = parts[2:] if administrative else parts[1:]
    document = uuid_value(tail[0]) if tail else None
    command = handler.command
    if command in {"GET", "HEAD"} and len(tail) == 3 and tail[2] == "poster":
        file = announcement_rpc(store, "image", p_id=document, p_version=int(tail[1]), p_admin=administrative)
        return send_poster(handler, file)
    if command == "GET" and len(tail) < 2:
        result = announcement_rpc(store, "feed", p_admin=administrative, p_id=document)
        if document and not result["versions"] and not result.get("drafts"):
            raise PilotError(404, "not_found", "This announcement is unavailable.")
        return handler.send_json(200, result)
    if command == "POST":
        if administrative and len(tail) < 2:
            return handler.send_json(200 if document else 201, save_announcement(handler, store, document))
        if len(tail) == 2:
            body = payload(handler, 1024)
            action = tail[1]
            if not administrative and action == "dismiss" and body.keys() == {"version"}:
                return handler.send_json(200, announcement_rpc(store, "dismiss", p_id=document,
                    p_version=announcement_identifier(body["version"])))
            if administrative and action == "publish" and body.keys() == {"revision", "effective_at", "expires_at", "notify"}:
                if type(body["notify"]) is not bool:
                    raise invalid_announcement()
                return handler.send_json(200, announcement_rpc(store, "publish", p_id=document,
                    p_revision=announcement_identifier(body["revision"]), p_effective=announcement_date(body["effective_at"]),
                    p_expires=announcement_date(body["expires_at"]), p_notify=body["notify"]))
            if administrative and action in {"withdraw", "cancel-schedule"} and body.keys() == {"version"}:
                return handler.send_json(200, announcement_rpc(store, "transition", p_id=document,
                    p_version=announcement_identifier(body["version"]), p_action=action.replace("-", "_")))
    raise PilotError(404, "not_found", "This route is unavailable.")
