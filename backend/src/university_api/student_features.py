"""Student-facing data is scoped by the authenticated Supabase session."""

import base64
import binascii
from io import BytesIO

from university_api.private_chats import AccountError
from university_api.university_requests import MAX_UPLOAD, universities

CITY = universities()[0]["name"]


def fields(body, required, optional=()):
    if not isinstance(body, dict) or not set(required) <= body.keys() <= set(required) | set(optional):
        raise AccountError(400, "Invalid request fields.")


def text(value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise AccountError(400, "Text is missing or too long.")
    return value.strip()


def file_bytes(value, limit, signatures):
    if not isinstance(value, str) or len(value) > 4 * ((limit + 2) // 3):
        raise AccountError(400, "Invalid upload size.")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise AccountError(400, "Invalid file encoding.") from exc
    if len(raw) > limit or not raw.startswith(signatures):
        raise AccountError(400, "Unsupported file.")
    return raw


def read_profile(store):
    rows = store.request("GET", "/rest/v1/student_profiles", params={"select": "name,photo,university"})
    profile = rows[0] if rows else {"name": "", "photo": None, "university": CITY}
    if profile["photo"]:
        profile["photo"] = base64.b64encode(bytes.fromhex(profile["photo"][2:])).decode()
    return profile


def write_feature(store, path, body):
    if path == "/api/profile":
        fields(body, ["name"], ["photo", "university"])
        if body.get("university", CITY) != CITY:
            raise AccountError(400, "Choose an active university.")
        row = {"owner_id": store.user_id, "name": text(body["name"], 100), "university": CITY}
        if "photo" in body:
            row["photo"] = None
            if body["photo"] is not None:
                raw = file_bytes(body["photo"], 524288, (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
                from PIL import Image
                try:
                    with Image.open(BytesIO(raw), formats=("PNG", "JPEG")) as image:
                        if image.width * image.height > 4000000:
                            raise AccountError(400, "Photo dimensions are too large.")
                        image.verify()
                except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
                    raise AccountError(400, "Invalid photo.") from exc
                row["photo"] = "\\x" + raw.hex()
        store.request("POST", "/rest/v1/student_profiles", json=row,
                      headers={**store.headers, "Prefer": "resolution=merge-duplicates"})
        return 200, read_profile(store)
    if path == "/api/feedback":
        fields(body, ["conversation_id", "note"])
        chat = store.conversation(body["conversation_id"])
        row = {"chat_id": chat["id"], "note": text(body["note"], 2000)}
        store.request("POST", "/rest/v1/chat_feedback", json=row)
        return 201, {"status": "received"}
    fields(body, ["name", "handbook"])
    raw = file_bytes(body["handbook"], MAX_UPLOAD, b"%PDF-")
    if b"%%EOF" not in raw[-1024:]:
        raise AccountError(400, "Incomplete PDF.")
    from pypdf import PdfReader
    try:
        reader = PdfReader(BytesIO(raw), strict=True)
        if reader.is_encrypted or not reader.pages:
            raise ValueError("A readable page is required.")
    except Exception as exc:
        raise AccountError(400, "Provide a readable, unencrypted PDF.") from exc
    rows = store.request("POST", "/rest/v1/university_submissions",
                         params={"select": "id,status"}, json={"name": text(body["name"], 160), "handbook": "\\x" + raw.hex()},
                         headers={**store.headers, "Prefer": "return=representation"})
    return 201, rows[0]
