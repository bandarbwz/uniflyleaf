"""Academic authorization and scope-aware retrieval against local PostgreSQL."""

import pytest

from test_pilot_knowledge_postgres import grant, permissions, send_knowledge
from test_pilot_knowledge_publication_postgres import confirm_scope, plan, publish, reviewed, transition, version_path
from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_STUDENT, MERANTI, MERANTI_ADMIN, ROOT_ROUTE,
    chat, claims, client, db, db_cluster, sql_response,
)
from university_api.pilot_academic import academic_candidates


ACADEMIC = "/admin/academic"


def call(send, tail="", body=None, account="city-owner", university=CITY):
    return send(ROOT_ROUTE+university+ACADEMIC+tail,account,body)


def fields(kind, name, parent=None, **options):
    return {"kind":kind,"name":name,"parent_id":parent,"status":"active","code":None,
            "aliases":[],"starts_on":None,"ends_on":None,**options}


def create(send, kind, name, parent=None, **options):
    status,row,_ = call(send,"/entries",{"fields":fields(kind,name,parent,**options)})
    assert status == 201, row
    return row["entry"]["id"]


def confirm(send, programme, intake, additional=()):
    return call(send,"/confirmed-context",{"student":CITY_STUDENT["id"],"programme":programme,
                "intake":intake,"additional":list(additional),"confirmed":True})


@pytest.fixture
def model(send_accessor):
    send = send_accessor
    faculty = create(send,"faculty","Engineering",aliases=["Eng Faculty"])
    other_faculty = create(send,"faculty","Design")
    programme = create(send,"programme","Robotics",faculty)
    other = create(send,"programme","Industrial Design",other_faculty)
    intake = create(send,"intake","September 2027",programme,starts_on="2027-09-01")
    second_intake = create(send,"intake","January 2028",programme,starts_on="2028-01-01")
    other_intake = create(send,"intake","September 2027",other,starts_on="2027-09-01")
    return faculty,programme,intake,second_intake,other,other_intake


@pytest.fixture
def send_accessor(client):
    return client[0]


def test_catalog_relationships_permissions_rename_and_archive(client, db, model):
    send,_ = client
    faculty,programme,intake,_,_,other_intake=model
    assert call(send,account="city")[0]==403
    assert call(send,account=None)[0]==401
    assert call(send,account="city-admin")[0]==403
    grant(db,CITY_ADMIN,CITY,"academic_read")
    assert call(send,account="city-admin")[1]["can_manage"] is False
    assert call(send,"/entries",{"fields":fields("faculty","Unauthorized")},account="city-admin")[0]==403
    grant(db,CITY_ADMIN,CITY,"academic_manage")
    assert call(send,"/entries",{"fields":fields("faculty","Science")},account="city-admin")[0]==201
    assert call(send,"/entries",{"fields":fields("faculty","  ENG--FACULTY  ")})[1]["code"]=="academic_duplicate"
    assert call(send,"/entries",{"fields":fields("intake","Invalid parent",faculty)})[1]["code"]=="academic_relationship"
    assert call(send,"/entries",{"fields":fields("intake","Invalid dates",programme,
        starts_on="2027-01-01",ends_on="2026-01-01")})[0]==400
    grant(db,MERANTI_ADMIN,MERANTI,"academic_read","academic_manage")
    assert call(send,"/entries",{"fields":fields("programme","Cross tenant",faculty)},
                account="meranti-admin",university=MERANTI)[1]["code"]=="academic_relationship"
    assert call(send,account="meranti-admin",university=MERANTI)[1]["entries"]==[]
    assert confirm(send, programme, other_intake)[0] == 400
    assert confirm(send, programme, intake)[0] == 200
    changed = call(send,"/entries/"+faculty,{"revision":1,"fields":fields("faculty","Engineering and Technology")})
    assert changed[1]["entry"]["id"]==faculty
    assert call(send,"/entries",{"fields":fields("faculty","Engineering")})[0]==409
    rename_suggestion = call(send,"/entries",{"fields":fields("faculty","Engineering Technology")})[1]
    assert any(row["id"]==faculty for row in rename_suggestion["similar"])
    archived=call(send,"/entries/"+intake,{"revision":1,
        "fields":fields("intake","September 2027",programme,status="archived")})
    assert archived[0]==200
    assert not next(item for item in call(send)[1]["entries"] if item["id"]==intake)["selectable"]
    assert confirm(send,programme,intake)[0]==400
    assert db(f"select primary_intake from pilot_private.academic_profiles where user_id='{CITY_STUDENT['id']}'")==intake
    assert db(f"select detail->'before'->>'name' from pilot_private.knowledge_audit where document_id='{faculty}' "
              "and action='academic_edit'")=="Engineering"
    denied=db(claims(CITY_ADMIN,"delete from pilot_private.knowledge_audit"),check=False)
    assert denied.returncode and "permission denied" in denied.stderr


def test_deterministic_suggestion_provenance_edit_approval_and_rejection(client, db):
    send,_=client
    source=reviewed(send,"Synthetic academic guide",text=(
          "Faculty: Applied Science.\n\nProgramme: Synthetic Robotics.\n\nIntake: September 2027."))
    assert publish(send,source)[0]==200
    assert call(send,"/extract",{"document_id":source,"version":1})[1]=={"candidates":3}
    assert call(send,"/extract",{"document_id":source,"version":1})[0]==200
    record=call(send)[1]
    assert record["entries"]==[] and len(record["suggestions"])==3
    by_kind={row["kind"]:row for row in record["suggestions"]}
    programme=by_kind["programme"]
    assert (programme["proposed_parent"],programme["source_id"],programme["source_version"])==("Applied Science",source,1)
    assert programme["supporting_text"]=="Programme: Synthetic Robotics"
    faculty=call(send,"/suggestions/"+by_kind["faculty"]["id"],
        {"action":"approve","fields":fields("faculty","Approved Applied Science")})[1]["entity_id"]
    edit=call(send,"/suggestions/"+programme["id"],
        {"action":"edit","fields":fields("programme","Applied Robotics revised",faculty)})
    assert edit[0]==200
    revised=next(row for row in call(send)[1]["suggestions"] if row["id"]==programme["id"])
    assert revised["status"]=="pending" and revised["proposed_edit"]["name"]=="Applied Robotics revised"
    assert revised["supporting_text"]==programme["supporting_text"]
    approved=call(send,"/suggestions/"+programme["id"],
        {"action":"approve","fields":fields("programme","Approved Robotics",faculty)})
    assert approved[0]==200
    assert call(send,"/suggestions/"+by_kind["intake"]["id"],{"action":"reject"})[0]==200
    assert call(send,"/suggestions/"+by_kind["intake"]["id"],{"action":"reject"})[0]==409
    assert len(call(send)[1]["entries"])==2
    assert db("select count(*) from pilot_private.knowledge_audit where action='academic_suggestion_approve'")=="2"
    sample=academic_candidates({"pages":[{"page":7,"text":"Intake: January 2028."}],"body":""})
    assert sample[0]["page"]==7



def test_ambiguous_named_programme_lookup_never_selects_or_discloses(client, db, model):
    from uuid import uuid4
    from university_api.pilot_chat import CONTEXT_RESUME

    send, server = client
    db(f"insert into pilot_private.inference_university_limits values ('{CITY}',50,300)")
    faculty, programme, intake, _, other, other_intake = model
    document = reviewed(send,"Engineering office instructions", text=(
        "The Robotics Head of Programme office is the Cedar Desk inside the Engineering building."), targets=(faculty,))
    assert publish(send, document)[0] == 200
    assert confirm(send, programme, intake, [{"programme":other,"intake":other_intake}])[0] == 200
    forbidden = lambda payload: pytest.fail("Unresolved programme question must not make inference dispatch")
    server.pilot_providers = forbidden, forbidden
    for question, expected_lang in (("Which Head of Programme listing is for Robotics?", "en"),
                                    ("مين رئيس التخصص؟", "ar")):
        key = str(uuid4())
        status, answer, _ = chat(send, key=key, question=question)
        assert status == 200 and answer["status"] == "academic_context_required" and answer["language"] == expected_lang
        assert answer["academic_context"]["state"] == "ambiguous" and answer["sources"] == []
        assert "Cedar Desk" not in answer["text"]
        conversation = answer["conversation_id"]
        stored = send(f"{ROOT_ROUTE}{CITY}/conversations/{conversation}", "city")[1]["turns"][0]["answer"]
        assert stored["text"] == answer["text"] and stored["academic_context"] == answer["academic_context"]
        assert chat(send, key=key, question=question)[1] == answer
        assert chat(send, question=CONTEXT_RESUME, conversation_id=conversation, resume_context=True)[0] == 409
    assert db(f"select count(*) from pilot_private.academic_profile_additional where user_id='{CITY_STUDENT['id']}'") == "1"
    assert db(f"select count(*) from pilot_private.inference_requests where owner_id='{CITY_STUDENT['id']}' and question_charged") == "0"
    assert db(f"select count(*) from pilot_private.inference_dispatches d join pilot_private.inference_requests r on r.id=d.reservation_id where r.university_id='{CITY}'") == "0"


def test_scope_visibility_context_and_historical_access(client,db,model):
    send,_=client
    db(f"insert into pilot_private.inference_university_limits values ('{CITY}',50,300)")
    faculty,programme,intake,_,other,other_intake=model
    missing = chat(send,question="When is the solar practical for my intake?")[1]
    assert missing["status"]=="academic_context_required" and missing["academic_context"]["state"]=="missing"
    guidance = [
        ("Technology bursary", "The technology bursary form is available at Coral Desk.", "Where is the technology bursary form?", ()),
        ("Equipment voucher", "The equipment checkout voucher is available at Iris Desk.", "Where is the equipment checkout voucher?", (faculty,)),
        ("Robotics badge", "The robotics lab badge is collected at Cedar Desk.", "Where is the robotics lab badge?", (programme,)),
        ("Solar schedule", "The solar practical schedule is issued on Wednesday.", "When is the solar practical schedule?", (intake,)),
    ]
    documents=[]
    for title,text,_,scopes in guidance:
        document=reviewed(send,title,text=text,targets=scopes)
        assert publish(send,document)[0]==200
        documents.append(document)
    material=sql_response(db,CITY_STUDENT,"POST","/rest/v1/rpc/pilot_knowledge_material",{"json":{"p_university":CITY}})
    assert {row["id"] for row in material["versions"]}=={documents[0]}
    for index,(_,text,q,_) in enumerate(guidance):
        answer=chat(send,question=q)[1]
        assert answer["status"] == ("answered" if index==0 else "missing_evidence")
        assert (text in answer["text"]) == (index==0)
    assert confirm(send,programme,intake,[{"programme":other,"intake":other_intake}])[0]==200
    assert chat(send,question="When is the solar practical for my intake?")[1]["academic_context"]["state"]=="ambiguous"
    assert chat(send,question=guidance[0][2])[1]["status"]=="answered"
    assert chat(send,question=guidance[-1][2])[1]["status"]=="missing_evidence"
    assert confirm(send,programme,intake)[0]==200
    answers=[chat(send,question=q)[1] for _,_,q,_ in guidance]
    for answer,(_,text,_,_) in zip(answers,guidance):
        assert answer.get("status")=="answered" and text in answer["text"], answer
    saved_url=answers[2]["sources"][0]["source_url"]
    assert send(saved_url,"city")[0]==200
    replacement=send_knowledge(send,version_path(documents[2],1)+"/clone",body={})[1]["id"]
    assert confirm_scope(send,replacement,1,[other])[0]==200
    assert transition(send,replacement,"submit",2)[0]==200
    assert transition(send,replacement,"approve",3)[0]==200
    assert publish(send,replacement)[0]==200
    assert chat(send,question=guidance[2][2])[1]["status"]=="missing_evidence"
    past=send(saved_url,"city")[1]
    assert past["historical"] and past["version"]==1
    assert confirm(send,other,other_intake)[0]==200
    assert send(saved_url,"city")[0]==404
    assert chat(send,question=guidance[2][2])[1]["sources"][0]["version"]==2
    assert db(f"select count(*) from public.pilot_turn_citations where source_id='{past['id']}'")=="1"


def test_explicit_scope_gate_and_nonoverlapping_intake_conflicts(client,db,model):
    send,_=client
    faculty,programme,intake,later,other,other_intake=model
    from test_pilot_knowledge_postgres import draft
    unconfirmed=draft(send,"Unconfirmed policy",text="An unconfirmed policy.")[1]["id"]
    assert transition(send,unconfirmed,"submit",1)[0]==200
    assert transition(send,unconfirmed,"approve",2)[0]==200
    assert send_knowledge(send,"/"+unconfirmed+"/review")[1].get("fingerprint") is None
    assert publish(send,unconfirmed,3,check={"fingerprint":"forged"})[0]==409
    first=reviewed(send,"Robotics fee September",text="The robotics permit fee is 20 ringgit.",targets=[intake])
    assert publish(send,first)[0]==200
    later_fee=reviewed(send,"Robotics fee January",text="The robotics permit fee is 30 ringgit.",targets=[later])
    assert plan(send,later_fee)["conflicts"]==[]
    assert publish(send,later_fee)[0]==200
    other_fee=reviewed(send,"Design fees",text="The robotics permit fee is 40 ringgit.",targets=[other_intake])
    assert plan(send,other_fee)["conflicts"]==[]
    wide=reviewed(send,"University-wide fee",text="The robotics permit fee is 50 ringgit.")
    assert len(plan(send,wide)["conflicts"])==2
    multi=reviewed(send,"Multi-scope schedule",text="The piano booking schedule is released on Tuesday.",targets=[faculty,other])
    assert publish(send,multi)[0]==200
    assert len(send_knowledge(send,version_path(multi,1))[1]["scope"]["targets"])==2
