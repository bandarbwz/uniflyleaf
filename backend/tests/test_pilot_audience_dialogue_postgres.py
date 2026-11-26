"""Conversation recovery uses only confirmed membership and current published sources."""

import json
from uuid import uuid4

import pytest

from test_pilot_admitted_knowledge_postgres import prepare
from test_pilot_knowledge_postgres import permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import publish, version_path
from test_pilot_tenant_postgres import (
    CITY, CITY_STUDENT, MERANTI_STUDENT, ROOT_ROUTE, WORKER, chat, claims, client, db, db_cluster,
)
from university_api.pilot_academic import audience_policy_topics, clarification_reply


@pytest.mark.parametrize("reply", [
    "I'm an international student.", "Actually, I’m local", "My status is international",
    "أنا طالب دولي", "أنا طالبة محلية", "انا international student", "ما أدري", "كيف أتأكد؟",
    "Where can I check my status?", "What do you mean?", "وش تقصد؟", "أنا طالبة أجنبية",
    "تم تحديث ملفي", "I’ve just updated my profile.", "متابعة",
])
def test_natural_confirmation_is_a_relation_to_pending_turn_only(reply):
    assert clarification_reply(reply, "student_audience")


@pytest.mark.parametrize("reply", [
    "Can international students borrow a laptop?", "I'm local. When is graduation?",
    "أنا طالب محلي، متى تفتح المكتبة؟", "Who is the head of my programme?",
])
def test_new_question_is_not_swallowed_by_a_pending_confirmation(reply):
    assert not clarification_reply(reply, "student_audience")


def test_metadata_questions_are_topic_specific():
    assert audience_policy_topics("Can I reserve a library printer?") == []
    assert audience_policy_topics("متى تفتح المكتبة؟") == ["library_hours"]
    assert audience_policy_topics("What are the rules for borrowing at the library?") == ["library_borrow"]


QUERY = "How many credit hours can I take as a full-time student?"
LOCAL = "The standard course load is between 13 and 19 credit hours for full-time students."
INTERNATIONAL = "The standard course load is between 10 and 16 credit hours for full-time students."


def owner_fixture(db):
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")


def hint(db, identity=CITY_STUDENT, topic="credit_load"):
    return json.loads(db(claims(identity, f"select public.pilot_audience_policy_applicable('{CITY}',"
                                f"'{WORKER}',array['{topic}'])")))


def test_topic_hint_obeys_owner_publication_tenant_and_withdrawal(client, db):
    send, _ = client
    owner_fixture(db)
    doc = prepare(send, "Academic guide", LOCAL, "local")
    assert hint(db) == {"applicable": False}
    assert publish(send, doc)[0] == 200
    assert hint(db) == {"applicable": True}
    assert hint(db, topic="library_hours") == {"applicable": False}
    assert hint(db, MERANTI_STUDENT) == {"error":"forbidden"}
    assert db(claims(CITY_STUDENT, "select * from pilot_private.audience_policy_topics"), check=False).returncode
    assert db(claims(CITY_STUDENT, f"select public.pilot_audience_policy_applicable('{CITY}','wrong',"
                                   "array['credit_load'])"), check=False).returncode
    assert send_knowledge(send, version_path(doc, 1) + "/withdraw",
                          body={"confirm":True,"reason":"Synthetic policy retired"})[0] == 200
    assert hint(db) == {"applicable": False}


def test_owned_conversation_recovers_once_and_rechecks_authority(client, db):
    send, server = client
    owner_fixture(db)
    db(f"insert into pilot_private.student_usage_limits values ('{CITY}',null,"
       "'{\"questions_day\":5,\"conversations_day\":4}'::jsonb)")
    for title, text, audience in (("Domestic load", LOCAL, "local"), ("Overseas load", INTERNATIONAL, "international")):
        doc = prepare(send, title, text, audience)
        assert publish(send, doc)[0] == 200
    profile_url = f"{ROOT_ROUTE}{CITY}/admin/students/{CITY_STUDENT['id']}/eligibility"
    base = f"{ROOT_ROUTE}{CITY}"
    def use():
        return send(base + "/usage", "city")[1]["student_limits"]["periods"]["day"]
    def no_inference(_):
        pytest.fail("Clarification dispatched a provider")
    providers = getattr(server, "pilot_providers", None)
    server.pilot_providers = no_inference, no_inference
    status, prompt, _ = chat(send, question=QUERY)
    assert status == 200 and prompt["academic_context"]["clarification_reason"] == "student_audience", prompt
    conversation = prompt["conversation_id"]
    assert prompt["sources"] == [] and prompt["text"].endswith("?")
    _, reply, _ = chat(send, conversation_id=conversation, question="أنا طالب دولي")
    assert reply["academic_context"]["clarification_reason"] == "audience_confirmation"
    assert reply["language"] == "ar" and reply["sources"] == []
    assert use()["questions"] == 0 and use()["conversations"] == 1
    assert send(profile_url, "city", {"audience":"international"})[0] == 403
    assert send(profile_url, "city-owner", {"audience":"local"})[0] == 200
    server.pilot_providers = providers
    history_url = base + "/conversations/" + conversation
    assert [row["answer"]["text"] for row in send(history_url,"city")[1]["turns"]] == [prompt["text"],reply["text"]]
    resume = dict(key=str(uuid4()), conversation_id=conversation, question="I've updated my profile.")
    status, answer, _ = chat(send, **resume)
    assert status == 200 and answer["status"] == "answered", answer
    assert LOCAL in answer["text"] and INTERNATIONAL not in answer["text"]
    assert [(x["title"],x["version"]) for x in answer["sources"]] == [("Domestic load",1)]
    assert chat(send, **resume)[1] == answer
    duplicate = {**resume, "key": str(uuid4())}
    assert chat(send, **duplicate)[1]["code"] == "conversation_changed"
    assert (use()["questions"],use()["conversations"]) == (1,1)
    assert int(db(f"select count(*) from pilot_private.inference_requests where owner_id='{CITY_STUDENT['id']}'"
                  " and answer_credit")) == 1
    assert send(answer["sources"][0]["source_url"], "meranti")[0] == 403
    assert send(profile_url, "city-owner", {"audience":"international"})[0] == 200
    switched = chat(send, question=QUERY)[1]
    assert switched["status"] == "answered" and INTERNATIONAL in switched["text"] and LOCAL not in switched["text"]
    assert send(answer["sources"][0]["source_url"], "city")[0] == 404


def test_general_answer_and_new_question_do_not_inherit_clarification(client, db):
    send, _ = client
    owner_fixture(db)
    local = prepare(send, "Local load", LOCAL, "local")
    assert publish(send, local)[0] == 200
    library = prepare(send, "Campus library", "The university library opens at noon on Sunday.", "all")
    assert publish(send, library)[0] == 200
    _, clarification, _ = chat(send, question=QUERY)
    assert clarification["status"] == "academic_context_required"
    _, general, _ = chat(send, question="When does the university library open?", conversation_id=clarification["conversation_id"])
    assert general["status"] == "answered" and {s["document_id"] for s in general["sources"]} == {library}
    # The relevant shared policy also wins when a restricted version covers the same subject.
    shared = prepare(send, "Shared credit load", LOCAL, "all")
    assert publish(send, shared, note="Same academic rule available to all students")[0] == 200
    result = chat(send, question=QUERY)[1]
    assert result["status"] == "answered" and {s["document_id"] for s in result["sources"]} == {shared}


@pytest.mark.parametrize(("mode","proof"), [(1,None),(2,object())])
def test_natural_followup_cannot_repurpose_a_restricted_provider_admission(mode, proof):
    from types import SimpleNamespace
    from university_api.pilot_access import PilotError
    from university_api.pilot_chat import ask
    store = SimpleNamespace(
        owner_publications_only=lambda: True, conversation=lambda _id: {"revision":2},
        turns=lambda *_a, **_k: [{"turn":2, "status":"academic_context_required", "clarification_origin_turn":1,
                                  "clarification_reason":"student_audience"}],
    )
    with pytest.raises(PilotError) as rejected:
        ask(store, None, "I'm a local student", conversation="isolated", live_run=SimpleNamespace(
            manifest_format=mode, proof=proof))
    assert rejected.value.code == "provider_question_unapproved"


def test_bound_five_scenario_followup_checks_owned_original_before_access():
    from types import SimpleNamespace
    from university_api.pilot_access import PilotError
    from university_api.pilot_chat import ask

    calls = []
    def reject(university, student, conversation, question, origin):
        calls.append((university, student, conversation, question, origin))
        raise PilotError(403, "provider_question_unapproved", "Different original question.")

    store = SimpleNamespace(
        store=SimpleNamespace(user_id="synthetic"), university="tenant",
        owner_publications_only=lambda: True, conversation=lambda _id: {"revision": 2},
        turns=lambda *_a, **_k: [{"turn": 2, "status": "academic_context_required",
            "clarification_origin_turn": 1, "clarification_reason": "audience_confirmation"}],
        rows=lambda *_a, **_k: [{"turn": 1, "question": "Another original?", "status": "academic_context_required"}],
    )
    run = SimpleNamespace(manifest_format=2, proof=object(), five_scenario_round=True, check_continuation=reject)
    with pytest.raises(PilotError) as rejected:
        ask(store, None, "I've updated my profile.", conversation="owned", live_run=run)
    assert rejected.value.code == "provider_question_unapproved"
    assert calls == [("tenant", "synthetic", "owned", "Another original?", 1)]
