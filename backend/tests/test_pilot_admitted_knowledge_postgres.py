"""Admission, applicability and exact statement replacement on native PostgreSQL."""

import json

from test_pilot_knowledge_postgres import permissions, draft, send_knowledge
from test_pilot_knowledge_publication_postgres import plan, publish, transition, version_path
from test_pilot_tenant_postgres import (
    CITY, CITY_STUDENT, MERANTI_STUDENT, ROOT_ROUTE, chat, claims, client, db, db_cluster, literal,
)


def prepare(send, title, text, audience):
    status, result, _ = draft(send,title,text=text)
    assert status == 201, result
    key=result["id"]
    assert send_knowledge(send, "/"+key+"/scope", body={"mode":"university","targets":[],
        "revision":1,"confirmed":True,"student_audience":audience})[0] == 200
    assert transition(send,key,"submit",2)[0] == 200
    assert transition(send,key,"approve",3)[0] == 200
    return key


def corpus(db, identity):
    value=db(claims(identity, f"select public.pilot_knowledge_material('{CITY}')"))
    return json.loads(value)


def test_audience_recheck_and_legacy_isolation(client, db):
    send,_=client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    assert not db(claims(CITY_STUDENT,f"select id from public.pilot_source_chunks where university_id='{CITY}'"))
    student=ROOT_ROUTE+CITY+"/admin/students/"+CITY_STUDENT["id"]+"/eligibility"
    assert send(student,"city",{"audience":"international"})[0]==403
    assert send(student,"city-admin",{"audience":"local"})[0]==403
    assert send(student,"city-owner",{"audience":"local"})[0]==200
    first=prepare(send,"Local ceremony","The ceremony fee is 1000 ringgit.","local")
    assert corpus(db,CITY_STUDENT)["versions"]==[]
    assert publish(send,first)[0]==200
    second=prepare(send,"International ceremony","The ceremony fee is 100 ringgit.","international")
    check=plan(send,second)
    assert check["conflicts"]==[]
    assert publish(send,second,check=check)[0]==200
    assert [row["id"] for row in corpus(db,CITY_STUDENT)["versions"]]==[first]
    assert send(student,"city-owner",{"audience":"international"})[0]==200
    assert [row["id"] for row in corpus(db,CITY_STUDENT)["versions"]]==[second]
    assert corpus(db,MERANTI_STUDENT)["error"]=="forbidden"
    assert send(student,"city-owner",{"audience":"unknown"})[0]==200
    assert corpus(db,CITY_STUDENT)["versions"]==[]


def test_superseding_one_statement_keeps_unaffected_evidence(client, db):
    send,_=client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    old=prepare(send,"Workshop guide","The robotics permit fee is 20 ringgit. The lab opens on Wednesday.","all")
    query = "What is the robotics permit fee?"
    status, hidden, _ = chat(send, question=query)
    assert status == 200 and hidden["status"] == "missing_evidence"
    assert hidden["sources"] == [] and "20 ringgit" not in hidden["text"]
    assert publish(send,old)[0]==200
    status, original, _ = chat(send, question=query)
    assert status == 200 and "20 ringgit" in original["text"]
    assert any(ref["document_id"] == old for ref in original["sources"])
    new=prepare(send,"Reviewed permit revision","The robotics permit fee is 30 ringgit.","all")
    check=plan(send,new)
    flag=next(flag for flag in check["conflicts"] if "20 ringgit" in flag["source_text"])
    assert flag["can_supersede"]
    body={"revision":4,"fingerprint":check["fingerprint"],"effective":None,"expires":None,"confirm":True,
          "override_reason":"Controlled fixture revision, same workshop and audience.",
          "replacements":[{"previous":flag["source_claim"],"replacement":flag["proposed_claim"]}]}
    assert send_knowledge(send,"/"+new+"/publish",account="city",body=body)[0]==403
    result=send_knowledge(send,"/"+new+"/publish",body=body)
    assert result[0]==200,result[1]
    versions=corpus(db,CITY_STUDENT)["versions"]
    previous=next(row for row in versions if row["id"]==old)
    assert previous["original_digest"]!=previous["projected_digest"]
    text=" ".join(chunk["text"] for row in versions for chunk in json.loads(row["manifest"])["chunks"])
    assert "20 ringgit" not in text and "30 ringgit" in text and "Wednesday" in text
    assert "20 ringgit" in db(f"select manifest from pilot_private.knowledge_versions where document_id='{old}'")
    assert db(claims(CITY_STUDENT,f"select count(*) from public.pilot_source_chunks where id='{flag['source_claim']}'"))=="0"
    assert db(f"select count(*) from pilot_private.claim_replacements where previous_claim={literal(flag['source_claim'])}")== "1"
    status, current, _ = chat(send, question=query)
    assert status == 200 and current["status"] == "answered"
    assert "30 ringgit" in current["text"] and "20 ringgit" not in current["text"]
    assert all("20 ringgit" not in ref["quote"] for ref in current["sources"])
    historical = send(original["sources"][0]["source_url"], "city")[1]
    assert "20 ringgit" in historical["quote"] and historical["version"] == 1
    assert send_knowledge(send,version_path(new,1)+"/withdraw",body={"confirm":True,"reason":"Synthetic withdrawal"})[0]==200
    after=corpus(db,CITY_STUDENT)["versions"]
    assert all("20 ringgit" not in row["manifest"] and "30 ringgit" not in row["manifest"] for row in after)


def test_flattened_pdf_tables_keep_page_words_and_cannot_supersede():
    from university_api.pilot_knowledge_review import MAX_PASSAGE, publication_units
    from university_api.pilot_claims import statement_units
    table = " ".join(f"entry-{index}" for index in range(740))
    source = {"id": CITY, "revision": 1, "kind": "pdf", "file": {"extraction": "extracted",
              "pages": [{"page": 9, "text": table}, {"page": 10, "text": "A full statement."}]}}
    chunks = statement_units(publication_units(source), source)
    fragments = [item for item in chunks if item["page"] == 9]
    assert len(fragments) > 1
    assert " ".join(item["text"] for item in fragments) == table
    assert all(len(item["text"]) <= MAX_PASSAGE and not item["statement"] for item in fragments)
    assert chunks[-1]["page"] == 10 and chunks[-1]["statement"]


def test_review_fails_closed_before_accessing_a_demo_bundle(monkeypatch):
    import pytest
    from university_api import pilot_knowledge_review
    from university_api.pilot_access import PilotError

    def legacy_read(*args):
        pytest.fail("A strict owner review opened a legacy content file")
    monkeypatch.setattr(pilot_knowledge_review, "fixture_bundle", legacy_read)
    with pytest.raises(PilotError, match="no verified publication manifest"):
        list(pilot_knowledge_review.existing_units(CITY, [{"manifest": None}]))


def test_owner_embeddings_require_same_tenant_id_and_exact_source_wording(monkeypatch):
    from university_api import onnx_retrieval
    import numpy as np

    calls = []
    def encode(texts):
        calls.append(list(texts))
        return np.ones((len(texts), 384), dtype=np.float32)
    onnx_retrieval._owner_batch.cache_clear()
    monkeypatch.setattr(onnx_retrieval, "query_vectors", encode)
    original = [("doc-v1-claim", "Monday")]
    for tenant, rows in [(CITY, original), (CITY, original), ("other", original),
                         (CITY, [("doc-v2-claim", "Monday")]), (CITY, [("doc-v1-claim", "Tuesday")])]:
        assert onnx_retrieval.owner_source_vectors(tenant, rows).shape == (1, 384)
    assert calls == [["Monday"], ["Monday"], ["Monday"], ["Tuesday"]]
    onnx_retrieval._owner_batch.cache_clear()


def test_paraphrased_threshold_needs_semantic_overlap_and_same_passage():
    from university_api.pilot_claims import amount_anchored_paraphrase
    original = "Fines are RM 1 per day\uf020 Borrowing privileges are suspended for charges of RM10.00 or more."
    assert amount_anchored_paraphrase("Library borrowing is blocked when unpaid charges reach RM10.", original, .606)
    assert not amount_anchored_paraphrase("Library borrowing is blocked when unpaid charges reach RM1.", original, .606)
    assert not amount_anchored_paraphrase("The graduation ceremony costs RM10.", original, .70)


def test_hosted_cache_checks_role_worker_current_scope_and_visibility(client, db):
    from test_pilot_tenant_postgres import CITY_OWNER, WORKER

    send, _ = client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    student_endpoint = ROOT_ROUTE + CITY + "/admin/students/" + CITY_STUDENT["id"] + "/eligibility"
    assert send(student_endpoint, "city-owner", {"audience": "international"})[0] == 200
    src = prepare(send, "Academic registration", "Students may register during the second week.", "international")
    assert publish(send, src)[0] == 200

    def snapshot(user):
        return json.loads(db(claims(user, f"select public.pilot_hosted_source_snapshot('{CITY}')")))
    snap = snapshot(CITY_STUDENT)
    assert {v["document_id"] for v in snap["versions"]} == {src}
    assert {v["document_id"] for v in snap["chunks"]} == {src}
    assert snapshot(CITY_OWNER)["error"] == "forbidden"
    assert snapshot(MERANTI_STUDENT)["error"] == "forbidden"

    def cache(user, worker=WORKER, scope=snap["guard"], payload=None):
        return json.loads(db(claims(user, "select public.pilot_hosted_source_cache("
                                    f"'{CITY}',{literal(worker)},'{scope}','{'d'*64}',{literal(payload)})")))
    assert cache(CITY_STUDENT) == {"payload": None}
    assert cache(CITY_STUDENT, worker="wrong") == {"error": "forbidden"}
    assert cache(MERANTI_STUDENT) == {"error": "forbidden"}
    assert cache(CITY_STUDENT, scope="c"*64) == {"error": "source_changed"}
    assert cache(CITY_STUDENT, payload="A"*100) == {"stored": True}
    assert cache(CITY_STUDENT) == {"payload": "A"*100}
    assert send(student_endpoint, "city-owner", {"audience": "local"})[0] == 200
    assert snapshot(CITY_STUDENT)["guard"] != snap["guard"]
    assert cache(CITY_STUDENT) == {"error": "source_changed"}
    assert db(claims(CITY_STUDENT,
               "select has_table_privilege(current_user,'pilot_private.hosted_source_vectors','SELECT')")) == "f"


def test_new_instruction_is_answerable_after_publish_with_unseen_phrasing(client, db):
    from test_pilot_published_instruction_flow import EXCEPTION, RULE, TITLE, VARIANT

    send, _ = client
    db(f"delete from pilot_private.legacy_preview_tenants where university_id='{CITY}'")
    key = prepare(send, TITLE, RULE + " " + EXCEPTION, "international")
    target = ROOT_ROUTE + CITY + "/admin/students/" + CITY_STUDENT["id"] + "/eligibility"
    assert send(target, "city-owner", {"audience": "international"})[0] == 200
    assert corpus(db, CITY_STUDENT)["versions"] == []
    before, unavailable, _ = chat(send, question=VARIANT)
    assert before == 200 and unavailable["status"] == "missing_evidence" and unavailable["sources"] == []
    assert publish(send, key)[0] == 200
    status, after, _ = chat(send, question=VARIANT + " Please cite the source and explain any exception.")
    assert status == 200 and after["status"] == "answered"
    assert after["sources"] and all(
        ref["document_id"] == key and ref["version"] == 1 and ref["pdf_page"] is None
        and "/citations/" in ref["source_url"] and "pdf_url" not in ref
        for ref in after["sources"]
    )
    assert RULE in " ".join(ref["quote"] for ref in after["sources"])
    assert EXCEPTION in " ".join(ref["quote"] for ref in after["sources"])
    assert send(target, "city-owner", {"audience": "local"})[0] == 200
    hidden, after_switch, _ = chat(send, question=VARIANT)
    assert hidden == 200 and after_switch["status"] == "missing_evidence" and after_switch["sources"] == []
