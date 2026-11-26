"""Persist scoped clarification turns through the normal reservation/settlement boundary."""

from hashlib import sha256
from uuid import uuid4

from test_pilot_platform_postgres import balance, contract
from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_STUDENT, MERANTI, MERANTI_STUDENT, OPERATOR, ROOT_ROUTE,
    claims, client, db, db_cluster, literal,
)
from test_pilot_usage_postgres import dispatch, worker
from university_api.tenant_corpus import fixture_bundle


def reserve_step(db, text, conversation=None, key=None):
    return worker(db, "reserve_chat", p_key=key or str(uuid4()),
                  p_fingerprint=sha256(text.encode()).hexdigest(), p_conversation=conversation)


def settle(db, hold, expected, question, reason=None, origin=None, **updates):
    data = {
        "p_conversation": hold["conversation_id"], "p_expected": expected,
        "p_question": question, "p_language": "en", "p_status": "academic_context_required",
        "p_evidence": [], "p_citations": [], "p_review": "none", "p_final_answer": None,
        "p_reason": reason, "p_origin_turn": origin, "p_no_eligible_knowledge": False, **updates,
    }
    return worker(db, "finish_context", p_id=hold["id"], **data)


def saved_steps(db, identity, conversation):
    return db(claims(identity, "select turn,coalesce(clarification_reason,'-'),clarification_origin_turn "
                     f"from public.pilot_turns where conversation_id={literal(conversation)} order by turn"))


def test_durable_multi_step_clarification_keeps_one_conversation_and_charges_only_the_answer(client, db):
    send, _ = client
    db(f"insert into pilot_private.platform_owners values ('{OPERATOR['id']}')")
    period = contract(send, allocation=3)
    db(f"insert into pilot_private.student_usage_limits values ('{CITY}',null,"
       "'{\"questions_day\":1,\"conversations_day\":1}'::jsonb)")
    question = "Which policy applies to my course?"
    first = reserve_step(db, question)
    conversation = first["conversation_id"]
    assert settle(db, first, 0, question, "student_audience") == {"revision": 1}

    for expected, question, reason in [(1, "Unconfirmed status", "audience_confirmation"),
                                       (2, "I have two programmes", "programme_ambiguous")]:
        hold = reserve_step(db, question, conversation)
        assert settle(db, hold, expected, question, reason, 1) == {"revision": expected+1}
    # Each call creates a new native PostgreSQL connection. A reload or a new device reads the same metadata.
    assert saved_steps(db, CITY_STUDENT, conversation).splitlines() == [
        "1|student_audience|1", "2|audience_confirmation|1", "3|programme_ambiguous|1",
    ]
    assert db("select count(*) from pilot_private.inference_dispatches") == "0"
    usage_path = ROOT_ROUTE + CITY + "/usage"
    def counts():
        current = send(usage_path, "city")[1]["student_limits"]["periods"]["day"]
        return current["questions"], current["conversations"]
    assert counts() == (0, 1)
    assert balance(db, period)["available"] == 3
    assert db("select count(*) from pilot_private.inference_requests where state='completed' "
              "and not answer_credit and not question_charged") == "3"

    key = str(uuid4())
    reply = "Continue with my authorized context"
    hold = reserve_step(db, reply, conversation, key)
    source = fixture_bundle(CITY).chunks[0]
    assert dispatch(db, hold["id"], source=source.id)["state"] == "dispatched"
    assert settle(db, hold, 3, reply, origin=1, p_status="answered", p_evidence=[source.id],
                  p_citations=[source.id], p_final_answer=source.wording("en")) == {"revision": 4}
    assert reserve_step(db, reply, conversation, key)["state"] == "replay"
    assert saved_steps(db, CITY_STUDENT, conversation).splitlines()[-1] == "4|-|1"
    assert counts() == (1, 1) and balance(db, period)["available"] == 2
    assert db("select count(*) from pilot_private.inference_requests where answer_credit and question_charged") == "1"


def test_root_must_be_in_latest_owned_pending_chain_and_pre_dispatch(db):
    first = reserve_step(db, "Original question")
    conversation = first["conversation_id"]
    assert settle(db, first, 0, "Original question", "programme") == {"revision": 1}
    assert saved_steps(db, MERANTI_STUDENT, conversation) == ""
    assert saved_steps(db, CITY_ADMIN, conversation) == ""
    raw = db(claims(CITY_STUDENT,
                    f"update public.pilot_turns set clarification_reason='programme' where conversation_id='{conversation}'"),
             check=False)
    assert raw.returncode and "permission denied" in raw.stderr
    other = reserve_step(db, "Other conversation")
    assert settle(db, other, 0, "Other conversation", "student_audience", 1)["error"] == "invalid_input"
    assert settle(db, other, 0, "Other conversation", "programme") == {"revision": 1}
    next_step = reserve_step(db, "Refresh", conversation)
    for overrides in ({"p_reason": "free form"}, {"p_review": "reviewed"}, {"p_evidence": [str(uuid4())]},
                      {"p_final_answer": "Unverified"}, {"p_no_eligible_knowledge": True}):
        assert settle(db, next_step, 1, "Refresh", "student_audience", 1, **overrides)["error"] == "invalid_input"
    assert settle(db, next_step, 1, "Refresh", "student_audience", 1) == {"revision": 2}
    final = reserve_step(db, "Waiting", conversation)
    assert settle(db, final, 2, "Waiting", "programme", 2)["error"] == "conversation_changed"
    assert settle(db, final, 2, "Waiting", origin=1, p_status="unverified") == {"revision": 3}
    stale = reserve_step(db, "Another reply", conversation)
    assert settle(db, stale, 3, "Another reply", "programme", 1)["error"] == "conversation_changed"
    assert dispatch(db, stale["id"])["state"] == "dispatched"
    assert settle(db, stale, 3, "Another reply", "programme")["error"] == "invalid_input"
    assert db("select count(*) from public.pilot_turns") == "4"


def test_historical_pending_turn_can_resume_and_a_foreign_reservation_cannot_attach(db):
    first = reserve_step(db, "Before migration")
    conversation = first["conversation_id"]
    assert worker(db, "finish", p_id=first["id"], p_conversation=conversation, p_expected=0,
                  p_question="Before migration", p_language="en", p_status="academic_context_required",
                  p_evidence=[], p_citations=[], p_review="none") == {"revision": 1}
    assert saved_steps(db, CITY_STUDENT, conversation) == "1|-|"

    follow = reserve_step(db, "Confirmed by the university", conversation)
    arguments = (f"'{CITY}','wrong-worker','{follow['id']}','{conversation}',1,'Reply','en',"
                 "'academic_context_required','{}','{}','none',null,'student_audience',1,false")
    denied = db(claims(CITY_STUDENT, "select public.pilot_usage_finish_context("+arguments+")"), check=False)
    assert denied.returncode and "Server authorization required" in denied.stderr
    foreign = worker(db, "reserve_chat", MERANTI_STUDENT, MERANTI, p_key=str(uuid4()),
                     p_fingerprint="b"*64, p_conversation=None)
    assert settle(db, {**follow, "id": foreign["id"]}, 1, "Reply", "student_audience", 1) == {
        "error": "reservation_expired"}
    assert saved_steps(db, CITY_STUDENT, conversation) == "1|-|"

    assert settle(db, follow, 1, "Confirmed by the university", origin=1, p_status="missing_evidence",
                  p_no_eligible_knowledge=True) == {"revision": 2}
    assert saved_steps(db, CITY_STUDENT, conversation).splitlines() == ["1|-|", "2|-|1"]
    assert db(f"select answer_credit,no_eligible_knowledge from pilot_private.inference_requests "
              f"where id='{follow['id']}'") == "f|f"  # The fixture does have published sources.
