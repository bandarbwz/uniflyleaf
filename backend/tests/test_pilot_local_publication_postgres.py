"""HTTP acceptance with an isolated local database and no provider requests."""

from io import BytesIO
import os
from pathlib import Path
from uuid import uuid4
from PIL import Image

from test_pilot_knowledge_postgres import draft, permissions, original, send_knowledge
from test_pilot_application_postgres import native_app
from test_pilot_knowledge_publication_postgres import plan, transition, confirm_scope, synthetic_pdf
from test_pilot_tenant_postgres import CITY, MERANTI, ROOT_ROUTE, chat, client, db, db_cluster
from university_api.pilot_local_publication import directory_ocr_suggestion


TITLE = "City University FOIT Heads of Programme"


def publish_file(send, key, rev, *, open_original):
    return send_knowledge(send, f"/{key}/publish", body={
        "revision": rev, "fingerprint": plan(send, key)["fingerprint"], "effective": None, "expires": None,
        "override_reason": "", "confirm": True, "allow_original": open_original,
    })


def reviewed_image(send, name, png, text, *, targets=()):
    st, saved, _ = draft(send, name, kind="image", upload=original("image/png", png))
    assert st == 201, saved
    key = saved["id"]
    assert send_knowledge(send, f"/{key}/ocr-correction", body={
        "revision": 1, "page": 1, "text": text, "confirmed": True,
    })[0] == 200
    assert confirm_scope(send, key, 2, targets)[0] == 200
    assert transition(send, key, "submit", 3)[0] == 200
    assert transition(send, key, "approve", 4)[0] == 200
    return key


def make_contact_image():
    local_ocr = os.getenv("UNIFLYLEAF_LOCAL_FOIT_OCR")
    if local_ocr:
        raw = Path(local_ocr).read_text()
        image = (Path(__file__).resolve().parents[2] / "references/FOIT_HOP_contacts.png").read_bytes()
        text = directory_ocr_suggestion(TITLE, raw)
        assert text.count("| Email: ") == 5
        match = next(line for line in text.splitlines() if line.startswith("Head of Programme:") and "Izzad" in line)
        address = match.split(" | Email: ")[1].split(" | Phone: ")[0]
        phone = match.split(" | Phone: ")[1]
        reviewed = Path(os.environ["UNIFLYLEAF_LOCAL_FOIT_REVIEWED_TRANSCRIPT"]).read_text()
        expected = next(line for line in reviewed.splitlines() if line.startswith("Head of Programme:") and "Izzad" in line)
        expected_address, expected_phone = expected.split(" | Email: ")[1].split(" | Phone: ")
        assert (address, phone) == (expected_address, expected_phone)
        return image, text, address, phone
    out = BytesIO()
    Image.new("RGB", (128, 96), "white").save(out, format="PNG")
    address, phone = "alex.izzad@city.edu.my", "012-5550149"
    records = ("Head of Programme: Alex Izzad | Programme: Bachelor of Software Engineering (BSE)"
               f" | Email: {address} | Phone: {phone}\n\n"
               "Head of Programme: Calla Rowan | Programme: Information Technology"
               " | Email: calla.rowan@city.edu.my | Phone: 012-5550128")
    return out.getvalue(), records, address, phone


def test_image_contact_dialogue_original_history_and_zero_provider_dispatches(client, db):
    send, server = client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    db(f"update public.pilot_universities set display_name='City University Malaysia' where id='{CITY}'")
    from test_pilot_academic_postgres import confirm, create
    faculty = create(send, "faculty", "Faculty of Information Technology")
    programme = create(send, "programme", "Bachelor of Software Engineering", faculty)
    intake = create(send, "intake", "FOIT QA", programme)
    png, text, email, phone = make_contact_image()
    document = reviewed_image(send, TITLE, png, text, targets=(faculty,))
    status, result, _ = publish_file(send, document, 5, open_original=True)
    assert status == 200, result
    blocked_status, blocked, _ = chat(send, question="What is my HOP Izzad's email?")
    assert blocked_status == 200 and not blocked["sources"] and email not in blocked["text"]
    assert confirm(send, programme, intake)[0] == 200
    q = "i want the email of my HOP"
    st, first, _ = chat(send, question=q)
    assert st == 200 and "name" in first["text"] and first["sources"] == []
    conversation, key = first["conversation_id"], str(uuid4())
    st, answer, _ = chat(send, key=key, question="My HOP is Izzad", conversation_id=conversation)
    assert st == 200, answer
    assert answer["review"] == "published_contact" and answer["status"] == "answered"
    assert email in answer["text"] and phone not in answer["text"]
    citation = answer["sources"][0]
    assert citation["document_id"] == document and citation["kind"] == "knowledge"
    assert citation["image_url"].endswith("/image") and "pdf_url" not in citation
    status, image, response_headers = send(citation["image_url"])
    assert status == 200 and image == png and response_headers["Content-Disposition"].startswith("inline;")
    assert send(citation["image_url"], "meranti")[0] == 403
    assert send(citation["image_url"], "city-admin")[0] == 404
    assert send(citation["image_url"], None)[0] == 401
    assert chat(send, key=key, question="My HOP is Izzad", conversation_id=conversation)[1]["text"] == answer["text"]
    social_key = str(uuid4())
    st, social, _ = chat(send, question="Thank you!", key=social_key, conversation_id=conversation)
    assert st == 200 and social["text"].startswith("You’re welcome!") and social["sources"] == []
    assert chat(send, question="Thank you!", key=social_key, conversation_id=conversation)[1]["text"] == social["text"]
    st, followup, _ = chat(send, question="And the phone?", conversation_id=conversation)
    assert st == 200 and phone in followup["text"] and email not in followup["text"]
    history = send(ROOT_ROUTE + CITY + "/conversations/" + conversation)[1]["turns"]
    assert [item["answer"]["text"] for item in history][1:] == [answer["text"], social["text"], followup["text"]]
    assert db("select count(*) from pilot_private.inference_dispatches") == "0"
    assert db("select count(*) from pilot_private.inference_requests where result_review='published_contact' and question_charged and not answer_credit") == "2"
    assert send_knowledge(send, f"/sources/{document}/1/download", body={"allow_download": False})[0] == 200
    assert send(citation["image_url"])[0] == 404
    assert send(citation["source_url"])[1].get("image_url") is None


def test_allowed_pdf_opens_original_at_the_cited_page(client, db):
    send, _ = client
    pdf = synthetic_pdf()
    status, saved, _ = draft(send, "Robotics handbook", kind="pdf", upload=original("application/pdf", pdf))
    assert status == 201
    doc = saved["id"]
    assert confirm_scope(send, doc, 1)[0] == 200
    assert transition(send, doc, "submit", 2)[0] == 200
    assert transition(send, doc, "approve", 3)[0] == 200
    status, result, _ = publish_file(send, doc, 4, open_original=True)
    assert status == 200, result
    st, reply, _ = chat(send, question="Where is the robotics permit form?")
    assert st == 200
    ref = next(row for row in reply["sources"] if row["document_id"] == doc)
    assert ref["pdf_page"] == 2
    code, data, headers = send(ref["pdf_url"])
    assert code == 200 and data == pdf and headers["Content-Type"] == "application/pdf"
    assert headers["Content-Disposition"].startswith("inline;")


def test_unapproved_for_model_image_can_still_supply_an_exact_student_answer(native_app, db):
    from test_pilot_application_postgres import attest, wire_runtime
    from test_pilot_platform_postgres import balance
    send, server, period = native_app
    out = BytesIO()
    Image.new("RGB", (128, 96), "white").save(out, format="PNG")
    rule = "Photography workshop submissions will be processed within 3 working days."
    name = "Photography Workshop Notice"
    document = reviewed_image(send, name, out.getvalue(), rule)
    assert publish_file(send, document, 5, open_original=True)[0] == 200
    runtime, observed = wire_runtime(server, rule)
    attest(db, runtime)
    code, response, _ = chat(send, question="What is the processing time for photography workshop submissions?")
    assert code == 200, response
    assert response["status"] == "answered" and response["review"] == "published_image", response
    assert rule in response["text"] and response["sources"][0]["document_id"] == document
    assert response["sources"][0]["image_url"].endswith("/image")
    assert not observed and db("select count(*) from pilot_private.inference_dispatches") == "0"
    assert balance(db, period)["consumed"] == 0


def test_mixed_image_and_instruction_answer_has_both_current_citations(native_app, db, monkeypatch):
    from test_pilot_application_postgres import attest, wire_runtime
    from test_pilot_exact_evidence import ASK, NOTICE, RULE
    from test_pilot_knowledge_publication_postgres import publish, reviewed
    send, server, _ = native_app
    monkeypatch.setenv("PILOT_EXACT_SOURCE_REPLIES", "true")
    out = BytesIO()
    Image.new("RGB", (128, 96), "white").save(out, format="PNG")
    first = reviewed_image(send, NOTICE.title, out.getvalue(), NOTICE.wording("en"))
    assert publish_file(send, first, 5, open_original=True)[0] == 200
    second = reviewed(send, RULE.title, text=RULE.wording("en"))
    assert publish(send, second)[0] == 200
    runtime, wire = wire_runtime(server, RULE.wording("en"))
    attest(db, runtime)
    code, answer, _ = chat(send, question=ASK)
    assert code == 200, answer
    assert answer["status"] == "answered" and answer["review"] == "published_evidence", answer
    assert "media desk" in answer["text"] and "3 working days" in answer["text"]
    assert {source["document_id"] for source in answer["sources"]} == {first,second}
    image = next(s for s in answer["sources"] if s["document_id"] == first)
    assert send(image["image_url"])[1] == out.getvalue()
    assert send(image["image_url"],"meranti")[0] == 403
    code, followup, _ = chat(send, question="And the processing time?", conversation_id=answer["conversation_id"])
    assert code == 200 and followup["status"] == "answered", followup
    assert "3 working days" in followup["text"] and followup["sources"][0]["document_id"] == second
    assert not wire and db("select count(*) from pilot_private.inference_dispatches") == "0"
