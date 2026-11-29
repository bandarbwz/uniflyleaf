"""Tenant-scoped local Knowledge Base drafts and read-only registry previews."""

from base64 import b64decode
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from threading import BoundedSemaphore

from PIL import Image

from university_api.pilot_access import PilotError, uuid_value
from university_api.pilot_publications import original_poster, MAX_POSTER
from university_api.tenant_corpus import BUNDLES, fixture_bundle
from university_api.pilot_knowledge_ocr import MAX_OCR_TEXT, local_ocr_available, recognize
from university_api.pilot_knowledge_review import hosted_review, publication_plan, publish, reason, revision
from university_api.pilot_local_publication import directory_ocr_suggestion

KNOWLEDGE_ROUTES = re.compile(
    r"admin/knowledge(?:/[^/]+(?:/(?:file|save|delete|review|publish|transition|scope|ocr-suggestion|ocr-correction))?"
    r"|/sources/[^/]+/[^/]+(?:/(?:clone|withdraw|download|file))?)?"
)
FILE_TYPES = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}
UPLOAD_SLOTS = BoundedSemaphore(2)
MIB = 1024 * 1024


def configured_limit(name, default, maximum):
    value = os.getenv(name, "")
    try:
        value = int(value)
    except ValueError:
        return default
    return value if 0 < value <= maximum else default


def knowledge_limits():
    return {
        "pdf_bytes": configured_limit("PILOT_KNOWLEDGE_PDF_BYTES", 10 * MIB, 20 * MIB),
        "pdf_pages": configured_limit("PILOT_KNOWLEDGE_PDF_PAGES", 200, 400),
        "image_bytes": configured_limit("PILOT_KNOWLEDGE_IMAGE_BYTES", 2 * MIB, MAX_POSTER),
    }


def knowledge_body_limit():
    limits = knowledge_limits()
    # Encoded upload and maximum JSON overhead, including escaped draft text.
    return 4 * ((max(limits["pdf_bytes"], limits["image_bytes"]) + 2) // 3) + 520_000


def failure(status, code, message):
    return PilotError(status, code, message)


def unavailable():
    return failure(404, "knowledge_unavailable", "This knowledge record is unavailable.")


def extract_pdf(raw, limits):
    script = Path(__file__).with_name("pilot_knowledge_extract.py")
    # Shared hosted CPUs need both a wall-clock allowance for throttling and
    # a bounded CPU allowance for full handbooks. Local limits stay unchanged.
    hosted = os.getenv("PILOT_HOSTED_ENABLED") == "true"
    wall_seconds = 95 if hosted else 8
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(script), str(limits["pdf_bytes"]), str(limits["pdf_pages"])]
            + (["hosted"] if hosted else []),
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=wall_seconds,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
        pages = json.loads(result.stdout)
        if not pages:
            raise ValueError()
        return pages
    except subprocess.TimeoutExpired:
        raise failure(503, "pdf_processing_timeout",
                      "The PDF took too long to process. The original was not saved. Try again in a moment.") from None
    except subprocess.CalledProcessError as exc:
        if exc.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
            raise failure(503, "pdf_processing_resource_limit",
                          "The PDF worker reached a processing limit. The original was not saved.") from None
        raise failure(400, "invalid_pdf",
                      f"Choose a readable, unencrypted PDF with up to {limits['pdf_pages']} pages.") from None
    except (ValueError, subprocess.SubprocessError, OSError):
        raise failure(400, "invalid_pdf",
                      f"Choose a readable, unencrypted PDF with up to {limits['pdf_pages']} pages.") from None


def validate_upload(kind, upload):
    limits = knowledge_limits()
    if not isinstance(upload, dict) or set(upload) != {"mime", "original"}:
        raise failure(400, "invalid_file", "Choose a supported draft file.")
    mime, encoded = upload["mime"], upload["original"]
    allowed = ("application/pdf",) if kind == "pdf" else ("image/png", "image/jpeg") if kind == "image" else ()
    if mime not in allowed or not isinstance(encoded, str):
        raise failure(400, "invalid_file", "Choose a PDF, PNG or JPEG that matches the draft type.")
    limit = limits["pdf_bytes" if kind == "pdf" else "image_bytes"]
    if len(encoded) > 4 * ((limit + 2) // 3):
        raise failure(413, "file_too_large", "The file exceeds the current upload limit.")
    try:
        raw = b64decode(encoded, validate=True)
    except ValueError:
        raise failure(400, "invalid_file", "The uploaded file could not be decoded.") from None
    if len(raw) > limit:
        raise failure(413, "file_too_large", "The file exceeds the current upload limit.")
    if not UPLOAD_SLOTS.acquire(blocking=False):
        raise failure(503, "upload_busy", "File validation is busy. Try again.")
    try:
        if kind == "pdf":
            pages = extract_pdf(raw, limits)
        else:
            original_poster(mime, encoded)
            try:
                with Image.open(BytesIO(raw), formats=["PNG" if mime == "image/png" else "JPEG"]) as image:
                    if getattr(image, "n_frames", 1) != 1:
                        raise ValueError()
                    image.load()
            except (ValueError, OSError, Image.DecompressionBombError):
                raise failure(400, "invalid_file", "Choose a complete, non-animated PNG or JPEG.") from None
            pages = []
    finally:
        UPLOAD_SLOTS.release()
    extraction = "extracted" if pages and all(page["text"] for page in pages) else "ocr_pending"
    return {**upload, "pages": pages, "extraction": extraction}


def catalog(store):
    rows = store.rpc("pilot_knowledge_catalog", store.university)
    fixtures = json.loads(BUNDLES.read_text()) if rows.get("legacy_preview") is True else {}
    fixture = fixtures.get(store.university)
    bundle = fixture_bundle(store.university) if fixture is not None else None
    registered = {}
    for row in rows["registered"]:
        digest, event = row.pop("digest"), row.pop("event_title")
        is_handbook = bundle is not None and (row["id"], row["version"], digest) == (
            bundle.document_id, bundle.version, bundle.digest
        )
        row["kind"] = "pdf" if is_handbook else "event" if event else "registered"
        row["title"] = fixture["title"] if is_handbook else event or "Registered source"
        registered[(row["id"], row["version"])] = row
    return rows, registered, bundle


def catalogue_response(store):
    rows, _, _ = catalog(store)
    workflow = store.rpc("pilot_knowledge_workflow", store.university, p_id=None)
    versions = [version_status(row) for row in workflow["versions"]]
    managed = {(row["id"], row["version"]) for row in versions}
    drafts = [row for row in rows["drafts"] if row["status"] != "published"]
    registered = [row for row in rows["registered"] if (row["id"], row["version"]) not in managed]
    return {"can_write": rows["can_write"], "limits": knowledge_limits(),
            "permissions": workflow["permissions"], "timezone": "Asia/Kuala_Lumpur",
            "sources": sorted(drafts + registered + versions,
                              key=lambda row: datetime.fromisoformat(row["updated_at"]), reverse=True)}


def version_status(row):
    now = datetime.now(timezone.utc)
    if row["withdrawn_at"]:
        status = "withdrawn"
    elif now < datetime.fromisoformat(row["effective_at"]):
        status = "scheduled"
    elif row["active"]:
        status = "published"
    elif row["expires_at"] and now >= datetime.fromisoformat(row["expires_at"]):
        status = "expired"
    else:
        status = "superseded"
    return {**row, "status": status, "managed": True}


def managed_detail(store, document_id, version):
    try:
        result = store.rpc("pilot_knowledge_version", store.university, p_document=document_id, p_version=version)
    except PilotError as exc:
        if exc.code == "knowledge_unavailable":
            return None
        raise
    return {**version_status(result), "scope": scope_info(store, document_id, version)}


def scope_info(store, item, version=None):
    return store.rpc("pilot_knowledge_audience_scope", store.university, p_audience=None, p_id=item, p_version=version,
                     p_revision=None, p_targets=None)


def warning_scopes(store, flags):
    """Resolve labels only for the compared version, using the existing KB read permission."""
    resolved = {}
    for flag in flags:
        key = flag["source_id"], flag["source_version"]
        if key not in resolved:
            try:
                resolved[key] = scope_info(store, *key)
            except PilotError as exc:
                if exc.status in (401, 403):
                    raise
                # A missing/unavailable label must not be replaced with a guessed name.
                resolved[key] = None

    result = []
    for flag in flags:
        assigned = flag.get("academic_targets")
        scope = resolved[flag["source_id"], flag["source_version"]]
        presentation = {"state": "protected", "known_scoped": bool(assigned)}
        if (isinstance(assigned, list) and all(isinstance(value, str) for value in assigned)
            and isinstance(scope, dict) and scope.get("targets") == assigned):
            if not assigned and (scope.get("confirmed") is True or scope.get("legacy") is True):
                presentation = {"state": "university_wide"}
            elif assigned and scope.get("confirmed") is True:
                labels = scope.get("labels")
                if (isinstance(labels, list) and len(labels) == len(assigned)
                    and all(isinstance(label, dict) and isinstance(label.get("id"), str)
                            and isinstance(label.get("name"), str) and label["name"].strip()
                            and label.get("kind") in ("faculty", "programme", "intake") for label in labels)
                    and {label["id"] for label in labels} == set(assigned)):
                    presentation = {"state": "named", "labels": [
                        {"kind": label["kind"], "name": label["name"]} for label in labels
                    ]}
        result.append({**flag, "academic_scope": presentation})
    return result


def registered_detail(store, document_id, version):
    managed = managed_detail(store, document_id, version)
    if managed:
        return managed
    _, rows, bundle = catalog(store)
    row = rows.get((document_id, version))
    if row is None:
        raise unavailable()
    pages = []
    body = ""
    if row["kind"] == "pdf":
        passages = {}
        for chunk in bundle.chunks:
            passages.setdefault(chunk.page, []).append(chunk.wording("en"))
        pages = [{"page": page, "text": "\n\n".join(items)} for page, items in sorted(passages.items())]
    elif row["kind"] == "event":
        events = store.rows("events", "quote", id="eq." + document_id)
        body = (events[0].get("quote") or "") if events else ""
    return {**row, "body": body, "pages": pages, "scope": scope_info(store, document_id, version)}


def send_file(handler, file, *, inline=False):
    mime = file["mime"]
    extension = FILE_TYPES.get(mime)
    if not extension:
        raise unavailable()
    raw = b64decode(file["original"].replace("\n", ""), validate=True)
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    disposition = "inline" if inline else "attachment"
    filename = "university-source" if inline else "knowledge-draft"
    handler.send_header("Content-Disposition", f'{disposition}; filename="{filename}.{extension}"')
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    if handler.command == "GET":
        handler.wfile.write(raw)


def save_draft(store, draft, body):
    required = {"kind", "title", "body"} | ({"revision"} if draft else set())
    if not required <= body.keys() <= required | {"file"}:
        raise failure(400, "invalid_input", "Provide a draft title, type and content.")
    kind, title, content = body["kind"], body["title"], body["body"]
    revision = body.get("revision")
    if (kind not in ("pdf", "image", "instruction") or not isinstance(title, str)
            or not 1 <= len(title.strip()) <= 160 or not isinstance(content, str) or len(content) > 40000
            or (kind != "instruction" and content)
            or (draft and (type(revision) is not int or not 1 <= revision <= 2147483647))
            or (not draft and kind != "instruction" and "file" not in body)):
        raise failure(400, "invalid_input", "Check the draft title, type and content.")
    try:
        for value in (title, content):
            value.encode("utf-8")
            if "\0" in value:
                raise ValueError()
    except ValueError:
        raise failure(400, "invalid_input", "The draft has invalid text encoding.") from None
    file = None
    worker = None
    if "file" in body:
        worker = os.getenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", "")
        if not 24 <= len(worker) <= 128:
            raise failure(503, "upload_unavailable", "Validated file uploads are unavailable.")
        file = validate_upload(kind, body["file"])
    return store.rpc("pilot_knowledge_save", store.university, p_id=draft, p_revision=revision,
                     p_kind=kind, p_title=title, p_body=content, p_file=file, p_worker=worker)



def knowledge_ocr(store, draft, action, body):
    if not store.rpc("pilot_knowledge_access", store.university)["can_write"]:
        raise failure(403, "forbidden", "Knowledge Base editing permission is required.")
    correction = action == "ocr-correction"
    fields = {"revision", "page"} | ({"text", "confirmed"} if correction else set())
    page = body.get("page")
    profile = body.get("profile")
    supported = (fields,) if correction else (fields, fields | {"profile"})
    if (set(body) not in supported or ("profile" in body and profile != "fast-english")
            or type(page) is not int or not 1 <= page <= 400):
        raise failure(400, "invalid_input", "Choose a valid source page.")
    expected = revision(body["revision"])
    if correction:
        content = body["text"]
        if (body["confirmed"] is not True or not isinstance(content, str) or
                not 1 <= len(content.strip()) <= MAX_OCR_TEXT or len(content) > MAX_OCR_TEXT or "\0" in content):
            raise failure(400, "invalid_input", "Review and confirm the text from the original source.")
        try:
            content.encode("utf-8")
        except UnicodeError:
            raise failure(400, "invalid_input", "The source text has invalid encoding.") from None
        return store.rpc("pilot_knowledge_correct_text", store.university, p_id=draft, p_revision=expected,
                         p_page=page, p_text=content.strip(), p_confirm=True)

    def check():
        record = store.rpc("pilot_knowledge_record", store.university, p_id=draft)
        if record["status"] != "draft" or record["revision"] != expected:
            raise failure(409, "knowledge_changed", "This draft has changed. Reopen it before reviewing text.")
        if not ((record["kind"] == "image" and page == 1) or
                (record["kind"] == "pdf" and any(item["page"] == page for item in record["pages"]))):
            raise failure(400, "invalid_input", "Choose a valid source page.")
        return record.get("mime"), record.get("title", "")

    mime, title = check()
    if profile is not None and mime not in {"image/jpeg", "image/png"}:
        raise failure(400, "invalid_input", "The English poster option requires an image.")
    if not local_ocr_available():
        raise failure(503, "ocr_unavailable", "Local OCR is unavailable. You can verify and enter source text manually.")
    document = store.rpc("pilot_knowledge_file", store.university, p_id=draft)
    if document["mime"] != mime:
        raise failure(409, "knowledge_changed", "This draft has changed. Reopen it before reviewing text.")
    try:
        raw = b64decode(document["original"].replace("\n", ""), validate=True)
    except (KeyError, ValueError, TypeError):
        raise failure(503, "ocr_failed", "The private source could not be decoded for OCR.") from None
    suggestion = recognize(raw, mime, page, profile=profile) if profile else recognize(raw, mime, page)
    if not store.rpc("pilot_knowledge_access", store.university)["can_write"]:
        raise failure(403, "forbidden", "Knowledge Base editing permission is required.")
    if check() != (mime, title):
        raise failure(409, "knowledge_changed", "This draft has changed. Reopen it before reviewing text.")
    if mime in {"image/png", "image/jpeg"}:
        grouped = directory_ocr_suggestion(title, suggestion)
        if len(grouped) <= MAX_OCR_TEXT:
            suggestion = grouped
    return {"page": page, "revision": expected, "text": suggestion, "requires_review": True}

def handle_knowledge(handler, store, path, read_body):
    store.require_admin(store.university)
    tail = path.split("/")[2:]
    if handler.command in {"GET", "HEAD"} and len(tail) == 2 and tail[-1] == "file":
        return send_file(handler, store.rpc("pilot_knowledge_file", store.university, p_id=uuid_value(tail[0])))
    if len(tail) in (3, 4) and tail[0] == "sources" and re.fullmatch(r"[1-9][0-9]{0,8}", tail[2]):
        document, version = uuid_value(tail[1]), int(tail[2])
        if handler.command == "GET" and len(tail) == 3:
            return handler.send_json(200, registered_detail(store, document, version))
        if handler.command in {"GET","HEAD"} and tail[-1] == "file":
            entry = managed_detail(store, document, version)
            if entry:
                return send_file(handler, store.rpc("pilot_knowledge_file", store.university, p_id=entry["id"]))
        if handler.command == "POST" and tail[-1] in {"clone","withdraw","download"}:
            body = read_body(handler)
            action = tail[-1]
            fields = {"clone": set(), "withdraw": {"confirm","reason"}, "download": {"allow_download"}}[action]
            if (set(body) != fields or (action == "withdraw" and body["confirm"] is not True)
                or (action == "download" and type(body["allow_download"]) is not bool)):
                raise failure(400, "invalid_input", "Confirm the requested version action.")
            return handler.send_json(200, store.rpc("pilot_knowledge_version_action", store.university,
                p_document=document,p_version=version,p_action=action,p_allow=body.get("allow_download"),
                p_reason=reason(body.get("reason"), required=action == "withdraw")))
    if handler.command == "GET":
        if not tail:
            return handler.send_json(200, catalogue_response(store))
        if len(tail) == 1:
            item = uuid_value(tail[0])
            return handler.send_json(200, {**store.rpc("pilot_knowledge_record", store.university, p_id=item),
                                         "scope": scope_info(store, item)})
        if len(tail) == 2 and tail[1] == "review":
            entry = store.rpc("pilot_knowledge_workflow", store.university, p_id=uuid_value(tail[0]))
            data = {"history": entry["review_history"]}
            try:
                plan = (hosted_review(store, entry) if os.getenv("PILOT_HOSTED_ENABLED") == "true"
                        else publication_plan(store, entry))
                if plan is None:
                    return handler.send_json(200, {**data, "state": "preparing"})
                _, fingerprint, flags, _, _ = plan
            except PilotError as exc:
                data["validation_error"] = str(exc)
            else:
                # UI-only metadata. The authoritative comparison and fingerprint stay unchanged.
                data.update(fingerprint=fingerprint, conflicts=warning_scopes(store, flags))
            return handler.send_json(200, data)
    if handler.command == "POST" and len(tail) == 2 and tail[1] in {"ocr-suggestion", "ocr-correction"}:
        return handler.send_json(200, knowledge_ocr(store, uuid_value(tail[0]), tail[1],
            read_body(handler, limit=200_000 if tail[1] == "ocr-correction" else 8192)))
    if handler.command == "POST" and len(tail) == 2 and tail[1] == "scope":
        body = read_body(handler)
        if (set(body) - {"student_audience"} != {"mode", "targets", "revision", "confirmed"} or body["confirmed"] is not True
            or body.get("student_audience", "all") not in ("all", "local", "international")
            or body["mode"] not in ("university", "specific") or not isinstance(body["targets"], list)
            or len(body["targets"]) > 20 or (body["mode"] == "university") != (not body["targets"])):
            raise failure(400, "invalid_input", "Explicitly confirm the applicable academic scope.")
        return handler.send_json(200, store.rpc("pilot_knowledge_audience_scope", store.university,
            p_audience=body.get("student_audience"), p_id=uuid_value(tail[0]), p_version=None, p_revision=revision(body["revision"]),
            p_targets=[uuid_value(value) for value in body["targets"]]))
    if handler.command == "POST" and len(tail) == 2 and tail[1] in {"transition","publish"}:
        draft = uuid_value(tail[0])
        body = read_body(handler)
        if tail[1] == "publish":
            return handler.send_json(200, publish(store, draft, body))
        if set(body) != {"action","revision","reason"} or body["action"] not in ("submit","approve","return"):
            raise failure(400, "invalid_input", "Choose a review action.")
        return handler.send_json(200, store.rpc("pilot_knowledge_transition", store.university, p_id=draft,
            p_revision=revision(body["revision"]),p_action=body["action"],p_reason=reason(body["reason"])))
    if handler.command == "POST" and (not tail or len(tail) == 2 and tail[1] in {"save", "delete"}):
        if not store.rpc("pilot_knowledge_access", store.university)["can_write"]:
            raise failure(403, "forbidden", "Knowledge Base editing permission is required.")
        draft = uuid_value(tail[0]) if tail else None
        if tail and tail[1] == "delete":
            body = read_body(handler, limit=8192)
            if (set(body) != {"confirm", "revision"} or body["confirm"] is not True
                    or type(body["revision"]) is not int or not 1 <= body["revision"] <= 2147483647):
                raise failure(400, "invalid_input", "Confirm deletion of this draft.")
            return handler.send_json(200, store.rpc(
                "pilot_knowledge_delete", store.university, p_id=draft, p_revision=body["revision"]
            ))
        return handler.send_json(200 if draft else 201, save_draft(
            store, draft, read_body(handler, limit=knowledge_body_limit())
        ))
    raise unavailable()
