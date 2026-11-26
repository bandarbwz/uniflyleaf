"""Knowledge Base over loopback HTTP and disposable PostgreSQL."""

from base64 import b64encode
from io import BytesIO

from PIL import Image
from pypdf import PdfWriter
import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, MERANTI, MERANTI_ADMIN, ROOT_ROUTE,
    chat, claims, client, db, db_cluster, sql_response,
)
from university_api.tenant_corpus import fixture_bundle


WORKER = "local-knowledge-test-worker-no-hosted-access"
KB = "/admin/knowledge"


@pytest.fixture(autouse=True)
def permissions(db, monkeypatch):
    db(f"insert into pilot_private.dashboard_access values ('{CITY}', '{CITY_OWNER['id']}', 'owner')")
    grant(db, CITY_ADMIN, CITY, "knowledge_read")
    grant(db, MERANTI_ADMIN, MERANTI, "knowledge_read", "knowledge_write")
    db("insert into pilot_private.knowledge_upload_config (worker_digest) "
       f"values (sha256(convert_to('{WORKER}', 'UTF8')))")
    monkeypatch.setenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", WORKER)


def grant(db, identity, university, *permissions):
    for permission in permissions:
        db(f"insert into pilot_private.knowledge_permissions values ('{university}', '{identity['id']}', '{permission}')")


def send_knowledge(send, tail="", account="city-owner", university=CITY, body=None):
    return send(ROOT_ROUTE + university + KB + tail, account, body)


def original(mime, data):
    return {"mime": mime, "original": b64encode(data).decode()}


def draft(send, title, *, kind="instruction", text="", upload=None, account="city-owner", university=CITY):
    body = {"kind": kind, "title": title, "body": text}
    if upload is not None:
        body["file"] = upload
    return send_knowledge(send, account=account, university=university, body=body)


def test_separate_capabilities_lifecycle_and_tenant_isolation(client, db):
    send, _ = client
    for account, expected in ((None, 401), ("bad-session", 401), ("city", 403), ("operator", 403), ("meranti-admin", 403)):
        assert send_knowledge(send, account=account)[0] == expected
    assert send_knowledge(send, account="city-admin")[1]["can_write"] is False
    assert draft(send, "Unauthorized", account="city-admin")[0] == 403
    grant(db, CITY_ADMIN, CITY, "knowledge_write")
    status, record, _ = draft(send, "Course instructions", text="<script>synthetic</script>", account="city-admin")
    assert status == 201
    path = "/" + record["id"]
    _, detail, _ = send_knowledge(send, path)
    assert detail["status"] == "draft" and detail["revision"] == 1
    assert detail["body"] == "<script>synthetic</script>" and detail["author_recorded"] and not detail["mine"]
    assert send_knowledge(send, path, "meranti-admin", MERANTI)[0] == 404
    assert send_knowledge(send, path + "/delete", "meranti-admin", MERANTI,
                          {"confirm": True, "revision": 1})[0] == 404
    revision = {"kind": "instruction", "title": "Updated title", "body": "Updated wording", "revision": 1}
    assert send_knowledge(send, path + "/save", body=revision)[0] == 200
    assert send_knowledge(send, path + "/save", body=revision)[0] == 409
    assert db(f"select created_by,updated_by from pilot_private.knowledge_drafts where id='{record['id']}'") == (
        CITY_ADMIN["id"] + "|" + CITY_OWNER["id"]
    )
    assert send_knowledge(send, path + "/delete", body={"confirm": False, "revision": 2})[0] == 400
    assert send_knowledge(send, path + "/delete", body={"confirm": True, "revision": 1})[0] == 409
    assert send_knowledge(send, path + "/delete", body={"confirm": True, "revision": 2})[1] == {"deleted": True}
    assert send_knowledge(send, path)[0] == 404
    db(f"delete from pilot_private.knowledge_permissions where user_id='{CITY_ADMIN['id']}' and permission='knowledge_read'")
    assert send_knowledge(send, account="city-admin")[0] == 403
    assert draft(send, "Write alone is insufficient", account="city-admin")[0] == 403


def test_pdf_validation_provenance_ocr_and_private_download(client, db, monkeypatch):
    send, _ = client
    pdf = fixture_bundle(CITY).pdf
    status, saved, _ = draft(send, "Two pages", kind="pdf", upload=original("application/pdf", pdf))
    assert status == 201, saved
    path = "/" + saved["id"]
    _, detail, _ = send_knowledge(send, path)
    assert detail["extraction"] == "extracted"
    assert [page["page"] for page in detail["pages"]] == [1, 2]
    assert "North Hall" in detail["pages"][1]["text"]
    assert "North Hall" not in detail["pages"][0]["text"]
    assert "original" not in detail
    status, data, headers = send_knowledge(send, path + "/file")
    assert (status, data) == (200, pdf)
    assert headers["Cache-Control"] == "private, no-store" and headers["Content-Disposition"].startswith("attachment;")
    assert headers["X-Content-Type-Options"] == "nosniff" and "sandbox" in headers["Content-Security-Policy"]
    assert send_knowledge(send, path + "/file", "city-admin")[0] == 200
    assert send_knowledge(send, path + "/file", None)[0] == 401
    assert send_knowledge(send, path + "/file", "city")[0] == 403
    assert send_knowledge(send, path + "/file", "meranti-admin", MERANTI)[0] == 404
    assert db(claims(CITY_ADMIN, "select original from pilot_private.knowledge_draft_files"), check=False).returncode

    writer = PdfWriter()
    writer.append(BytesIO(pdf))
    writer.add_blank_page(width=612, height=792)
    mixed = BytesIO()
    writer.write(mixed)
    replaced = {"kind": "pdf", "title": "Mixed text and scan", "body": "", "revision": 1,
                "file": original("application/pdf", mixed.getvalue())}
    assert send_knowledge(send, path + "/save", body=replaced)[0] == 200
    detail = send_knowledge(send, path)[1]
    assert detail["extraction"] == "ocr_pending"
    assert detail["pages"][-1] == {"page": 3, "text": ""}
    assert send_knowledge(send, path + "/file")[1] == mixed.getvalue()

    assert draft(send, "Malformed", kind="pdf", upload=original("application/pdf", b"%PDF-1.4\ninvalid"))[0] == 400
    writer.encrypt("local-synthetic-pdf-password")
    encrypted = BytesIO()
    writer.write(encrypted)
    assert draft(send, "Encrypted", kind="pdf", upload=original("application/pdf", encrypted.getvalue()))[0] == 400
    monkeypatch.setenv("PILOT_KNOWLEDGE_PDF_PAGES", "1")
    assert draft(send, "Too many pages", kind="pdf", upload=original("application/pdf", pdf))[0] == 400
    monkeypatch.setenv("PILOT_KNOWLEDGE_PDF_BYTES", "128")
    assert draft(send, "Oversized", kind="pdf", upload=original("application/pdf", pdf))[0] == 413
    assert send_knowledge(send, path + "/delete", body={"confirm": True, "revision": 2})[0] == 200
    assert send_knowledge(send, path + "/file")[0] == 404
    assert db("select count(*) from pilot_private.knowledge_draft_files") == "0"


def test_image_validation_and_protected_upload_rpc(client, db, monkeypatch):
    send, _ = client
    target = BytesIO()
    Image.new("RGB", (8, 8), "navy").save(target, format="PNG")
    data = target.getvalue()
    status, saved, _ = draft(send, "Workshop poster", kind="image", upload=original("image/png", data))
    assert status == 201
    path = "/" + saved["id"]
    detail = send_knowledge(send, path)[1]
    assert (detail["extraction"], detail["pages"]) == ("ocr_pending", [])
    assert send_knowledge(send, path + "/file")[1] == data
    jpeg = BytesIO()
    Image.new("RGB", (8, 8), "navy").save(jpeg, format="JPEG")
    assert draft(send, "JPEG draft", kind="image", upload=original("image/jpeg", jpeg.getvalue()))[0] == 201
    assert draft(send, "Truncated JPEG", kind="image", upload=original("image/jpeg", jpeg.getvalue()[:-18]))[0] == 400
    for mime, content in (("image/svg+xml", b"<svg></svg>"), ("image/png", b"<svg></svg>"),
                          ("image/jpeg", data)):
        assert draft(send, "Bad image", kind="image", upload=original(mime, content))[0] == 400
    monkeypatch.setenv("PILOT_KNOWLEDGE_IMAGE_BYTES", "12")
    assert draft(send, "Oversized image", kind="image", upload=original("image/png", data))[0] == 413
    forged = sql_response(db, CITY_OWNER, "POST", "/rest/v1/rpc/pilot_knowledge_save", {"json": {
        "p_university": CITY, "p_id": None, "p_revision": None, "p_kind": "image", "p_title": "Bypass",
        "p_body": "", "p_file": {**original("image/png", b"<script>evil</script>"), "pages": [],
                                 "extraction": "ocr_pending"}, "p_worker": "x"*40,
    }})
    assert forged == {"error": "forbidden"}


def test_existing_analytics_draft_and_registered_sources(client, db):
    send, _ = client
    registry = send_knowledge(send)[1]["sources"]
    assert len(registry) == 1 and registry[0]["status"] == "published"
    entry = registry[0]
    source = f"/sources/{entry['id']}/{entry['version']}"
    assert "withdraw" in send_knowledge(send, source)[1]["pages"][0]["text"]
    assert send_knowledge(send, source, "meranti-admin", MERANTI)[0] == 404
    assert send_knowledge(send, "/" + entry["id"] + "/delete", body={"confirm": True, "revision": 1})[0] == 404

    assert chat(send, question="How many moons does Neptune have?")[1]["status"] == "missing_evidence"
    root = ROOT_ROUTE + CITY + "/admin/questions-analytics"
    gap = send(root, "city-owner")[1]["attention"][0]["id"]
    status, suggested, _ = send(root + "/drafts", "city-owner", {"request_id": gap})
    assert status == 200
    id = suggested["id"]
    assert send(root + "/drafts", "city-owner", {"request_id": gap})[1]["id"] == id
    detail = send_knowledge(send, "/" + id)[1]
    assert (detail["status"], detail["kind"], detail["origin_reason"], detail["body"]) == (
        "draft", "instruction", "insufficient_evidence", ""
    )
    assert send_knowledge(send, "/" + id + "/save", body={"kind": "instruction", "revision": 1,
                          "title": "Missing topic", "body": "Add policy evidence here."})[1]["id"] == id
    assert db("select count(*) from pilot_private.knowledge_drafts") == "1"
    db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
    assert send_knowledge(send, source)[1]["status"] == "withdrawn"
    assert send_knowledge(send, "/" + id + "/publish", body={})[0] == 400
    assert db("select count(*) from pilot_private.knowledge_versions") == "0"
