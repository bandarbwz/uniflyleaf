"""Tenant-scoped branding metadata, draft workflow and private raster delivery."""

from base64 import b64decode
from io import BytesIO
import os
import re

from PIL import Image

from university_api.pilot_access import PilotError
from university_api.pilot_knowledge import validate_upload
from university_api.pilot_publications import payload, send_poster

BRANDING_ROUTES = re.compile(r"(?:admin/)?branding(?:/[0-9]{1,9}/logo)?")
MAX_LOGO_EDGE = 4096


def invalid_branding():
    return PilotError(400, "invalid_input", "Provide a branding action, the current draft revision and valid theme fields.")


def validate_logo(upload):
    validated = validate_upload("image", upload)
    # The existing validator verifies format, bytes, pixel budget, animation
    # and full decoding. A logo also has a bound on either individual edge.
    with Image.open(BytesIO(b64decode(validated["original"], validate=True))) as preview:
        if max(preview.size) > MAX_LOGO_EDGE:
            raise PilotError(400, "invalid_logo_dimensions", "Logo width and height must each be at most 4096 pixels.")
    return {key: validated[key] for key in ("mime", "original")}


def handle_branding(handler, store, path):
    parts = path.split("/")
    administrative = parts[0] == "admin"
    base = 2 if administrative else 1
    if administrative:
        store.require_admin(store.university)
    if handler.command in {"GET", "HEAD"} and len(parts) == base + 2:
        logo = store.rpc("pilot_branding_logo", store.university, p_version=int(parts[base]), p_admin=administrative)
        return send_poster(handler, logo)
    if handler.command == "GET" and len(parts) == base:
        return handler.send_json(200, store.rpc("pilot_branding_get", store.university, p_admin=administrative))
    if handler.command != "POST" or not administrative or len(parts) != base:
        raise PilotError(404, "not_found", "This branding route is unavailable.")
    access = store.rpc("pilot_branding_get", store.university, p_admin=True)
    body = payload(handler, 2_810_000)
    action, revision = body.get("action"), body.get("revision")
    if action not in ("save", "publish", "discard", "restore") or type(revision) is not int or not 0 <= revision <= 999_999_999:
        raise invalid_branding()
    capability = "publish" if action == "publish" else "write"
    if not access["permissions"][capability]:
        raise PilotError(403, "forbidden", "This branding action is unavailable.")
    upload = None
    if action == "save":
        required = {"action", "revision", "config", "logo_action"}
        if not required <= body.keys() <= required | {"file"} or not isinstance(body["config"], dict):
            raise invalid_branding()
        name = body["config"].get("display_name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 160 or any(ord(char) < 32 or ord(char) == 127 for char in name):
            raise PilotError(400, "branding_name", "Enter a university display name of 1–160 characters without line breaks.")
        try:
            name.encode("utf-8")
        except UnicodeError:
            raise invalid_branding() from None
        logo_action = body["logo_action"]
        if logo_action not in ("keep", "remove", "replace") or ("file" in body) != (logo_action == "replace"):
            raise invalid_branding()
        if logo_action == "replace":
            upload = validate_logo(body["file"])
    elif body.keys() != {"action", "revision"}:
        raise invalid_branding()
    result = store.rpc("pilot_branding_change", store.university, p_revision=revision, p_action=action,
                       p_config=body.get("config"), p_logo_action=body.get("logo_action"), p_file=upload,
                       p_worker=os.getenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", "") if upload else None)
    return handler.send_json(200, result)
