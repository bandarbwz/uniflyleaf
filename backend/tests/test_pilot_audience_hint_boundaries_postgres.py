"""The public yes/no policy hint follows the same academic, temporal and claim boundaries as retrieval."""

from datetime import datetime, timedelta

from test_pilot_academic_postgres import confirm, model, send_accessor
from test_pilot_admitted_knowledge_postgres import prepare
from test_pilot_audience_dialogue_postgres import LOCAL, QUERY, hint, owner_fixture
from test_pilot_knowledge_postgres import draft, permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import MYT, plan, publish, transition, version_path
from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, MERANTI_STUDENT, ROOT_ROUTE,
    chat, client, db, db_cluster,
)


def review_local(send, draft_id, revision, targets=()):
    assert send_knowledge(send, "/" + draft_id + "/scope", body={
        "mode": "specific" if targets else "university", "targets": list(targets), "revision": revision,
        "confirmed": True, "student_audience": "local",
    })[0] == 200
    assert transition(send, draft_id, "submit", revision+1)[0] == 200
    assert transition(send, draft_id, "approve", revision+2)[0] == 200


def test_unknown_audience_cannot_discover_other_programme_policies_or_elevate_from_chat(client, db, model):
    send, _ = client
    owner_fixture(db)
    _, allowed, intake, _, other, other_intake = model
    status, doc, _ = draft(send, "Engineering teaching policy", text=LOCAL)
    assert status == 201
    review_local(send, doc["id"], 1, [allowed])
    assert publish(send, doc["id"])[0] == 200
    for identity in (CITY_ADMIN, CITY_OWNER, MERANTI_STUDENT):
        assert hint(db, identity) == {"error": "forbidden"}
    assert confirm(send, other, other_intake)[0] == 200
    assert hint(db) == {"applicable": False}
    _, hidden, _ = chat(send, question=QUERY)
    assert hidden["status"] == "missing_evidence" and hidden["sources"] == [] and LOCAL not in hidden["text"]
    assert confirm(send, allowed, intake, [{"programme":other,"intake":other_intake}])[0] == 200
    assert hint(db) == {"applicable": False}
    assert confirm(send, allowed, intake)[0] == 200
    assert hint(db) == {"applicable": True}
    _, pending, _ = chat(send, question=QUERY)
    assert pending["status"] == "academic_context_required" and pending["sources"] == []
    assert LOCAL not in pending["text"]
    _, typed, _ = chat(send, question="I am a local student", conversation_id=pending["conversation_id"])
    assert typed["status"] == "academic_context_required" and typed["sources"] == [] and LOCAL not in typed["text"]
    assert db("select count(*) from pilot_private.inference_dispatches") == "0"
    path = f"{ROOT_ROUTE}{CITY}/admin/students/{CITY_STUDENT['id']}/eligibility"
    assert send(path, "city-owner", {"audience": "local"})[0] == 200
    assert hint(db) == {"applicable": False}
    _, verified, _ = chat(send, question="I've updated my profile.", conversation_id=pending["conversation_id"])
    assert verified["status"] == "answered" and LOCAL in verified["text"]
    assert [(s["document_id"], s["version"]) for s in verified["sources"]] == [(doc["id"],1)]


def next_version(send, document, version, content, effective=None):
    status, row, _ = send_knowledge(send, version_path(document,version)+"/clone", body={})
    assert status in (200,201), row
    draft_id = row["id"]
    assert send_knowledge(send, "/"+draft_id+"/save", body={"kind":"instruction", "title":"University guide",
                          "body":content, "revision":1})[0] == 200
    review_local(send, draft_id, 2)
    result = publish(send, draft_id, 5, effective=effective)
    assert result[0] == 200, result[1]


def test_only_the_current_published_version_can_raise_a_policy_hint(client, db):
    send, _ = client
    owner_fixture(db)
    doc = prepare(send,"University guide","The library opens at noon every Monday.","local")
    assert publish(send,doc)[0] == 200
    assert hint(db,topic="library_hours") == {"applicable": True}
    next_version(send,doc,1,LOCAL)
    assert send_knowledge(send,version_path(doc,1))[1]["status"] == "superseded"
    assert hint(db,topic="library_hours") == {"applicable": False}
    assert hint(db) == {"applicable": True}
    future = (datetime.now(MYT)+timedelta(days=2)).replace(tzinfo=None,microsecond=0).isoformat()
    next_version(send,doc,2,"A student visa must be renewed at least 9 days before expiry.",future)
    assert send_knowledge(send,version_path(doc,3))[1]["status"] == "scheduled"
    assert hint(db,topic="visa") == {"applicable": False}
    assert hint(db) == {"applicable": True}


def test_superseded_claim_stays_excluded_when_replacement_withdrawn_but_other_claims_survive(client, db):
    send, _ = client
    owner_fixture(db)
    old = prepare(send,"Previous teaching policy","The robotics course load is 13 credit hours. "
                "The library opens at noon every Monday.","local")
    assert publish(send,old)[0] == 200
    assert hint(db) == hint(db,topic="library_hours") == {"applicable": True}
    new = prepare(send,"Revised teaching policy","The robotics course load is 19 credit hours.","local")
    check = plan(send,new)
    conflict = next(f for f in check["conflicts"] if f["source_id"] == old and f["can_supersede"])
    status, result, _ = send_knowledge(send, "/"+new+"/publish", body={
        "revision":4,"fingerprint":check["fingerprint"],"effective":None,"expires":None,"confirm":True,
        "override_reason":"Same course and scope. This approved revision replaces only the credit load.",
        "replacements":[{"previous":conflict["source_claim"], "replacement":conflict["proposed_claim"]}],
    })
    assert status == 200, result
    assert hint(db) == {"applicable": True}
    assert send_knowledge(send,version_path(new,1)+"/withdraw",body={"confirm":True,"reason":"Retired notice"})[0] == 200
    assert hint(db) == {"applicable": False}
    assert hint(db,topic="library_hours") == {"applicable": True}


def test_directory_page_pointer_does_not_establish_an_audience_specific_rule(client, db):
    send, _ = client
    owner_fixture(db)
    doc = prepare(send,"Guide contents","Section 4: Library opening hours (see page 17).","local")
    assert publish(send,doc)[0] == 200
    assert hint(db,topic="library_hours") == {"applicable": False}
