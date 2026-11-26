"""Native tenant boundary checks for the upload-only owner experience."""

import os
from uuid import uuid4

from test_pilot_academic_postgres import confirm, create
from test_pilot_knowledge_postgres import permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import publish, reviewed, version_path
from test_pilot_tenant_postgres import CITY, CITY_STUDENT, LIBRARY, MERANTI, ROOT_ROUTE, chat, client, db, db_cluster
from university_api.pilot_chat import CONTEXT_RESUME


NEW_POLICY = "For examination mark rechecking, apply to the Examination Unit using Form Green."
NEW_QUERY = "أبي أقدم تظلّم على الدَّرجة، كيف؟"


def test_same_tenant_old_rows_and_cached_answers_never_supply_owner_corpus(client, db):
    send, _ = client
    key = str(uuid4())
    status, legacy, _ = chat(send, key=key, question=LIBRARY)
    assert status == 200 and legacy["status"] == "answered"
    old_citation = legacy["sources"][0]

    # Simulate removal of the isolated fixture opt-in, proving residual V1 data
    # is still in the same database/tenant and cannot be selected or replayed.
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    assert int(db(f"select count(*) from public.pilot_source_versions where university_id='{CITY}'")) > 0
    _, missing, _ = chat(send, question=LIBRARY)
    assert missing["status"] == "missing_evidence" and missing["sources"] == []
    assert chat(send, key=key, question=LIBRARY)[0] == 409
    for path in (old_citation["source_url"], old_citation["pdf_url"]):
        assert send(path, "city")[0] == 404
    old_history = send(f"{ROOT_ROUTE}{CITY}/conversations/{legacy['conversation_id']}", "city")[1]
    assert old_history["turns"][0]["answer"]["sources"] == []
    assert old_citation["quote"] not in old_history["turns"][0]["answer"]["text"]

    document = reviewed(send, "Examination recheck form", text=NEW_POLICY)
    assert publish(send, document)[0] == 200
    status, answer, headers = chat(send, question=NEW_QUERY)
    assert status == 200 and answer["language"] == "ar" and answer["status"] == "answered"
    assert NEW_POLICY in answer["text"] and "بلغته الأصلية" in answer["text"]
    assert "retrieve;dur=" in headers["Server-Timing"]
    assert [item["document_id"] for item in answer["sources"]] == [document]
    source = answer["sources"][0]["source_url"]
    assert send(source, "city")[1]["quote"] == NEW_POLICY
    assert send(source, "meranti")[0] == 403
    assert chat(send, MERANTI, "meranti", question=NEW_QUERY)[1]["sources"] == []
    assert send_knowledge(send,version_path(document,1)+"/withdraw",
                          body={"confirm": True, "reason": "Synthetic retirement"})[0] == 200
    assert chat(send, question=NEW_QUERY)[1]["sources"] == []
    assert send(source, "city")[1]["historical"]
    assert chat(send, MERANTI, "meranti", question=LIBRARY)[1]["status"] == "answered"


def test_context_recovery_counts_one_conversation_one_question_and_replays_once(client, db):
    send, _ = client
    db(f"insert into pilot_private.student_usage_limits values ('{CITY}',null,"
       "'{\"questions_day\":1,\"conversations_day\":1}'::jsonb)")
    use = lambda: send(f"{ROOT_ROUTE}{CITY}/usage", "city")[1]["student_limits"]["periods"]["day"]
    original = "Where is the study library in my programme?"
    status, clarification, _ = chat(send, question=original)
    assert status == 200 and clarification["status"] == "academic_context_required"
    conversation = clarification["conversation_id"]
    assert (use()["questions"], use()["conversations"]) == (0, 1)
    assert chat(send, question=LIBRARY)[1]["code"] == "conversation_quota"
    assert chat(send, question="arbitrary replacement", conversation_id=conversation, resume_context=True)[0] == 400
    assert chat(send, question=CONTEXT_RESUME, conversation_id=conversation, resume_context=True)[0] == 409
    assert (use()["questions"], use()["conversations"]) == (0, 1)

    faculty = create(send,"faculty","Engineering")
    programme = create(send,"programme","Robotics",faculty)
    intake = create(send,"intake","September 2027",programme,starts_on="2027-09-01")
    assert confirm(send,programme,intake)[0] == 200
    key = str(uuid4())
    status, answer, _ = chat(send, key=key, question=CONTEXT_RESUME, conversation_id=conversation, resume_context=True)
    assert status == 200 and answer["status"] == "answered" and answer["sources"]
    assert (use()["questions"], use()["conversations"]) == (1, 1)
    assert chat(send, key=key, question=CONTEXT_RESUME, conversation_id=conversation, resume_context=True)[1] == answer
    assert chat(send, key=key, question=CONTEXT_RESUME, conversation_id=conversation)[1]["code"] == "idempotency_conflict"
    assert (use()["questions"], use()["conversations"]) == (1, 1)
    assert db(f"select count(*) from pilot_private.inference_requests where "
              f"university_id='{CITY}' and owner_id='{CITY_STUDENT['id']}' and answer_credit") == "1"


def test_grounded_arabic_generation_atomically_settles_only_independently_verified_answer(client, db, monkeypatch):
    import json
    from hashlib import sha256

    from test_pilot_platform_postgres import balance, contract
    from test_pilot_tenant_postgres import OPERATOR
    from university_api.gemini_review import provider_evidence_digest
    from university_api.tenant_corpus import managed_units

    send, server = client
    db(f"insert into pilot_private.platform_owners values ('{OPERATOR['id']}')")
    period = contract(send, allocation=3)
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    policy = "For examination mark rechecking, international students must submit Form C within 3 working days."
    rendered = "لمراجعة الدرجات، يجب على الطلاب الدوليين تقديم النموذج C خلال ٣ أيام عمل."
    document = reviewed(send, "Exam recheck form", text=policy)
    assert publish(send, document)[0] == 200
    manifest = db(f"select manifest from pilot_private.knowledge_versions where document_id='{document}'")
    row = {"document_id":document, "version":1, "bundle_sha256":sha256(manifest.encode()).hexdigest()}
    chunk = managed_units(CITY, row, manifest)[0]
    monkeypatch.setenv("PILOT_PROVIDER_MODE","live")
    monkeypatch.setenv("PILOT_ALLOW_LIVE_PROVIDERS","true")
    monkeypatch.setenv("PILOT_GROQ_MODEL","test/model")
    monkeypatch.setenv("PILOT_GEMINI_MODEL","gemini-test")
    monkeypatch.setenv("PILOT_APPROVED_PROVIDER_EVIDENCE",json.dumps({"university_id":CITY,
        "models":{"groq":"test/model","gemini":"gemini-test"},
        "digests":[provider_evidence_digest(CITY,chunk,"ar")]}))
    observed = []
    private = "student-private@example.invalid"
    result = rendered
    grounded = True

    def draft(payload):
        observed.append(("groq", payload))
        assert private not in str(payload) and NEW_QUERY not in str(payload)
        assert payload["question"] == "How can a student request an examination mark recheck?"
        return {"claims":[{"source_id":chunk.id,"quote":policy,"text":result}]}

    def verify(payload):
        observed.append(("gemini", payload))
        assert private not in str(payload) and "question" not in payload
        assert payload["candidate_claims"] == ({"source_id":chunk.id,"text":rendered},)
        return {"verdicts":[{"source_id":chunk.id,"supported":grounded,"complete":True,"correct_language":True}]}

    server.pilot_providers = draft, verify
    allowed = os.environ["PILOT_APPROVED_PROVIDER_EVIDENCE"]
    with monkeypatch.context() as guard:
        guard.setenv("PILOT_APPROVED_PROVIDER_EVIDENCE", json.dumps({**json.loads(allowed), "digests":[]}))
        key = str(uuid4())
        status, held, _ = chat(send, key=key, question=NEW_QUERY)
        assert status == 200 and held["status"] == "unverified" and held["review"] == "none"
        assert held["sources"] == [] and observed == []
        assert chat(send, key=key, question=NEW_QUERY)[1] == held
        assert balance(db,period)["consumed"] == 0 and balance(db,period)["reserved"] == 0

    result = rendered.replace("٣","٤")
    status, rejected, _ = chat(send, question=NEW_QUERY + " " + private)
    assert status == 200 and rejected["status"] == "unverified" and rejected["sources"] == []
    assert [row[0] for row in observed] == ["groq"] and balance(db,period)["consumed"] == 0

    result = rendered
    grounded = False
    status, rejected, _ = chat(send, question=NEW_QUERY)
    assert status == 200 and rejected["status"] == "unverified" and balance(db,period)["consumed"] == 0
    assert [row[0] for row in observed] == ["groq","groq","gemini"]
    grounded = True
    key = str(uuid4())
    status, answer, headers = chat(send, key=key, question=NEW_QUERY)
    assert status == 200 and answer["status"] == "answered" and answer["text"] == rendered
    assert answer["sources"][0]["quote"] == policy and "grounding_validation;dur=" in headers["Server-Timing"]
    assert chat(send, key=key, question=NEW_QUERY)[1] == answer
    assert [row[0] for row in observed] == ["groq","groq","gemini","groq","gemini"]
    assert balance(db,period)["consumed"] == 1 and balance(db,period)["reserved"] == 0
