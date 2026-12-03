"""Onboarding with a disposable database and synthetic trusted boundaries."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from test_pilot_academic_postgres import fields as academic_fields
from test_pilot_branding_postgres import CITY_BRAND, logo
from test_pilot_knowledge_postgres import original
from test_pilot_knowledge_publication_postgres import synthetic_pdf
from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, IDENTITIES, MERANTI, OPERATOR, ROOT_ROUTE,
    chat, claims, client, db, db_cluster, literal,
)

API = "/api/pilot/"
PLATFORM = API+"local/platform"
DELIVERY = API+"local/delivery"
INBOX = API+"local/inbox"
APPLICATION = API+"applications"
DNS = API+"local/dns"
WORKER = "a"*64
TITLE = "Where is the robotics permit form?"
GUIDANCE = "The robotics permit form is available at Maple Desk."


@pytest.fixture
def pilot(client, db, monkeypatch):
    send, server = client
    monkeypatch.setenv("PILOT_PUBLICATIONS_ENABLED", "true")
    key = uuid4().hex+uuid4().hex
    db(f"insert into pilot_private.platform_owners values ('{OPERATOR['id']}'); "
       f"insert into pilot_private.onboarding_mock_config values (true,decode('{sha256(WORKER.encode()).hexdigest()}','hex'),'{key}'); "
       f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner')")
    upload = "synthetic-onboarding-upload-validation-secret"
    monkeypatch.setenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", upload)
    db(f"insert into pilot_private.knowledge_upload_config values(true,sha256(convert_to('{upload}','UTF8')))")
    for role, email in (("app-owner","lead@northstar.invalid"),("app-student","pupil@northstar.invalid"),
                        ("alt-student","pupil2@northstar.invalid"),("app-admin","delegate@northstar.invalid")):
        identity = {"id":str(uuid4()),"email":email}
        db(f"insert into auth.users(id,email,email_confirmed_at) values ('{identity['id']}','{email}',now())")
        monkeypatch.setitem(IDENTITIES,role,identity)

    def submit(fields, bucket):
        return json.loads(db("select pilot_private.submit_university_application("
                             f"{literal(json.dumps(fields))}::jsonb,{literal(bucket)})"))

    server.pilot_onboarding_local=SimpleNamespace(worker=WORKER,submit=submit,dns={})
    return send,server


def application(**values):
    return {"kind":"application","university":"Northstar University","country":"Malaysia",
            "website":"https://northstar.invalid","representative":"University Representative",
            "position":"Registrar","email":IDENTITIES["app-owner"]["email"],"contact":"Registrar office","notes":"",**values}


def action(send, app, verb, slug=None, account="operator"):
    return send(PLATFORM,account,{"application":app,"action":verb,"slug":slug})


def start(send, **details):
    assert send(APPLICATION,None,application(**details))[0]==202
    return next(row["id"] for row in send(PLATFORM,"operator")[1]["applications"]
                if row["details"]["website"]==details.get("website","https://northstar.invalid"))


def provision(send):
    app = start(send)
    for verb,slug in (("review",None),("approve",None),("provision","northstar-university")):
        result=action(send,app,verb,slug)
        assert result[0]==200,result
    return app,result[1]["university_id"]


def accept_owner(send, tenant, token, account="app-owner"):
    return send(ROOT_ROUTE+tenant+"/owner-invitations/accept",account,{"token":token})


def setup_owner(send):
    app,tenant=provision(send)
    assert action(send,app,"invite_owner")[0]==200
    assert send(DELIVERY,"operator",{"fail":False})[0]==200
    token=send(INBOX,"app-owner")[1]["invitations"][0]["token"]
    result=accept_owner(send,tenant,token)
    assert result[0]==200,result
    return app,tenant,ROOT_ROUTE+tenant


def publish_source(send, prefix, *, upload=None, expires=None, effective=None, faculty=None):
    path=prefix+"/admin/knowledge"
    payload={"kind":"pdf" if upload else "instruction","title":"Northstar robotics permit",
             "body":"" if upload else GUIDANCE}
    if upload:
        payload["file"]=upload
    result=send(path,"app-owner",payload)
    assert result[0]==201,result
    doc=result[1]["id"]
    source=path+"/"+doc
    assert send(source+"/scope","app-owner",{"mode":"specific" if faculty else "university",
        "targets":[faculty] if faculty else [],"revision":1,"confirmed":True})[0]==200
    for step,revision in (("submit",2),("approve",3)):
        result=send(source+"/transition","app-owner",{"action":step,"revision":revision,"reason":None})
        assert result[0]==200,result
    review=send(source+"/review","app-owner")[1]["fingerprint"]
    visible=send(source+"/publish","app-owner",{"revision":4,"fingerprint":review,"effective":effective,
                                              "expires":expires,"override_reason":"","confirm":True})
    assert visible[0]==200,visible
    return doc


def brand_and_limits(send,prefix):
    branding=prefix+"/admin/branding"
    assert send(branding,"app-owner",{"action":"save","revision":0,"config":CITY_BRAND,
                                        "file":logo()[0],"logo_action":"replace"})[0]==200
    result=send(branding,"app-owner",{"action":"publish","revision":1})
    assert result[0]==200,result
    settings={"individual":True,"bulk":True,"domain":False,"automatic":False}
    assert send(prefix+"/admin/students/settings","app-owner",{"settings":settings,"domains":[]})[0]==200
    assert send(prefix+"/admin/students/limits","app-owner",{"limits":{"questions_day":1,"conversations_day":1}})[0]==200


def set_domain(send,prefix,domain="northstar.invalid"):
    challenge=send(prefix+"/onboarding/domains","app-owner",{"action":"start","domain":domain})
    assert challenge[0]==200,challenge
    assert send(DNS,"app-owner",{"domain":domain,"value":challenge[1]["value"]})[0]==403
    assert send(prefix+"/onboarding/domains","app-owner",{"action":"verify","domain":domain})[0]==409
    assert send(DNS,"operator",{"domain":domain,"value":challenge[1]["value"]})[0]==200
    return send(prefix+"/onboarding/domains","app-owner",{"action":"verify","domain":domain})


def test_applications_are_validated_rate_limited_and_safe_to_retry(pilot,db):
    send,server=pilot
    for fields in (application(website="https://user:pass@northstar.invalid"),application(email="bad"),
                   application(contact=""),application(notes="x"*1501),application(kind="admin")):
        assert send(APPLICATION,None,fields)[0]==400
    first=send(APPLICATION,None,application())
    replay=send(APPLICATION,None,application(representative="Another name"))
    assert first[:2]==replay[:2]==(202,{"status":"received"})
    assert send(APPLICATION,None,application(kind="demo"))[0]==202
    assert db("select count(*) from pilot_private.university_applications")=="2"
    assert db("select count(*) from pilot_private.platform_onboarding_audit where action='submitted' and actor_id is null")=="2"
    assert db("select count(*) from public.pilot_universities")=="2"
    for _ in range(7):
        assert send(APPLICATION,None,application())[0]==202
    assert send(APPLICATION,None,application())[0]==429
    assert send(PLATFORM,"city-owner")[0]==403
    local=server.pilot_onboarding_local
    del server.pilot_onboarding_local
    assert send(PLATFORM,"operator")[0]==404
    assert send(APPLICATION,None,application())[0]==404
    server.pilot_onboarding_local=local


def test_platform_and_verified_first_owner_invitation_is_tenant_and_role_bound(pilot,db):
    send,_=pilot
    app=start(send)
    assert action(send,app,"review",account="city-owner")[0]==403
    assert action(send,app,"approve")[0]==409
    assert action(send,app,"review")[0]==200
    assert action(send,app,"approve")[0]==200
    response=action(send,app,"provision","northstar")
    assert response[0]==200,response
    tenant=response[1]["university_id"]
    assert action(send,app,"activate")[0]==409
    assert action(send,app,"invite_owner")[0]==200
    assert action(send,app,"invite_owner")[0]==409
    assert send(DELIVERY,"operator",{"fail":True})[1]["retries"]==1
    assert send(INBOX,"app-owner")[1]["invitations"]==[]
    assert send(DELIVERY,"operator",{"fail":False})[1]["delivered"]==1
    token=send(INBOX,"app-owner")[1]["invitations"][0]["token"]
    assert send(INBOX,"app-student")[1]["invitations"]==[]
    assert db(f"select position(convert_to('{token}','UTF8') in encrypted_token)=0 "
              "from pilot_private.invitation_delivery")=="t"
    assert action(send,app,"resend_owner")[0]==200
    assert accept_owner(send,tenant,token)[0]==404
    assert send(INBOX,"app-owner")[1]["invitations"]==[]
    assert db(f"select active||'|'||reserved from pilot_private.seats('{tenant}','university_admin',now())")=="0|1"
    assert send(DELIVERY,"operator",{"fail":False})[1]["delivered"]==1
    current=send(INBOX,"app-owner")[1]["invitations"][0]["token"]
    assert current!=token
    assert accept_owner(send,CITY,current)[0]==404
    assert accept_owner(send,tenant,current,"app-student")[0]==404
    assert send(ROOT_ROUTE+tenant+"/admin-invitations/accept","app-owner",{"token":current})[0]==404
    db(f"update auth.users set email_confirmed_at=null where id='{IDENTITIES['app-owner']['id']}'")
    assert accept_owner(send,tenant,current)[0]==404
    db(f"update auth.users set email_confirmed_at=now() where id='{IDENTITIES['app-owner']['id']}'")
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _:accept_owner(send,tenant,current)[0],range(2)))==[200,404]
    assert action(send,app,"invite_owner")[0]==409
    assert db(f"select active||'|'||reserved from pilot_private.seats('{tenant}','university_admin',now())")=="1|0"
    assert send(ROOT_ROUTE+tenant+"/admin/access","app-owner")[1]["owner"] is True


def test_resumable_setup_preview_pdf_activation_and_pending_student(pilot,db):
    send,_=pilot
    app,tenant,prefix=setup_owner(send)
    initial=send(prefix+"/onboarding","app-owner")[1]
    assert initial["status"]=="setup_in_progress" and initial["access_status"]=="setup_only"
    assert set(initial["requirements"].values())=={False}
    assert send(prefix+"/onboarding","app-owner",{"stage":3,"submit":False})[1]["current_stage"]==3
    assert send(prefix+"/onboarding","app-owner")[1]["current_stage"]==3
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":True})[0]==409
    for route in ("/chat","/branding","/announcements","/conversations"):
        assert send(prefix+route,"app-student")[0]==403
    assert chat(send,tenant,"app-owner",question=TITLE)[0]==403
    assert send(prefix+"/onboarding/preview","app-student",{"question":TITLE})[0]==403
    brand_and_limits(send,prefix)
    doc=publish_source(send,prefix,upload=original("application/pdf",synthetic_pdf()))
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":False})[1]["requirements"]=={
        "branding":True,"knowledge":True,"students":True}
    ask=prefix+"/onboarding/preview"
    answer=send(ask,"app-owner",{"question":TITLE})
    assert answer[0]==200,answer
    assert GUIDANCE in answer[1]["text"] and answer[1]["sources"][0]["pdf_page"]==2
    assert answer[1]["sources"][0]["pdf_url"] is None
    pdf_route=ask+f"/{doc}/1/pdf"
    assert send(pdf_route,"app-owner")[0]==404
    assert send(prefix+f"/admin/knowledge/sources/{doc}/1/download","app-owner",{"allow_download":True})[0]==200
    assert send(pdf_route,"app-owner")[1].startswith(b"%PDF")
    assert send(pdf_route,"city-owner")[0]==403
    for expected in (3,2,1,0):
        assert send(ask,"app-owner",{"question":TITLE})[1]["remaining"]==expected
    assert send(ask,"app-owner",{"question":TITLE})[0]==429
    assert db(f"select count(*) from pilot_private.inference_requests where university_id='{tenant}'")=="0"
    assert db("select count(*) from pilot_private.inference_dispatches")=="0"
    assert db(f"select count(*) from public.pilot_conversations where university_id='{tenant}'")=="0"
    assert set_domain(send,prefix)[0]==200
    assert send(prefix+"/onboarding/domains","app-owner",{"action":"verify","domain":"northstar.invalid"})[0]==409
    policy={"individual":True,"bulk":True,"domain":True,"automatic":False}
    assert send(prefix+"/admin/students/settings","app-owner",{"settings":policy,"domains":["northstar.invalid"]})[0]==200
    invite=send(prefix+"/admin/students/invitations","app-owner",{"email":IDENTITIES["app-student"]["email"]})
    assert invite[0]==201,invite
    direct=claims(IDENTITIES["app-student"],f"select public.pilot_accept_invitation('{tenant}','{invite[1]['local_delivery_code']}')")
    assert json.loads(db(direct))=={"error":"invitation_unavailable"}
    assert send(API+"registration","alt-student",{})[0]==409
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":True})[1]["status"]=="awaiting_final_activation"
    assert action(send,app,"activate",account="app-owner")[0]==403
    assert action(send,app,"activate")[1]["code"]=="subscription_ineligible"
    today=datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()
    commercial={"period_id":None,"renewed_from":None,"revision":0,"reference":"Northstar pilot contract",
        "value":"0.00","currency":"MYR","starts_on":str(today),"ends_on":str(today+timedelta(days=7)),
        "student_seats":5,"admin_seats":2,"allocation":100,"state":"confirmed","notes":"",
        "reason":"Onboarding verification","confirm":True}
    result=send(API+"platform/actions","operator",{"action":"contract_save","target":tenant,
        "request_id":str(uuid4()),"fields":commercial})
    assert result[0]==200,result
    assert action(send,app,"activate")[0]==200
    assert send(ask,"app-owner",{"question":TITLE})[0]==403
    assert json.loads(db(direct))["role"]=="student"
    assert send(API+"context","app-student",{"context":tenant})[1]["role"]=="student"
    status,pending,_=send(API+"registration","alt-student",{})
    assert status==200 and pending["status"]=="pending"
    assert send(API+"contexts","alt-student")[1]["restrictions"]==[{"name":"Northstar University","status":"pending"}]
    assert chat(send,tenant,"alt-student",question=TITLE)[0]==403
    assert send(prefix+f"/admin/students/{IDENTITIES['alt-student']['id']}/decision","app-owner",{"action":"approve"})[0]==200
    assert chat(send,tenant,"app-student",question=TITLE)[1]["status"]=="answered"
    assert send(prefix+"/admin/audit","app-owner")[1]["items"]
    assert send(PLATFORM,"app-owner")[0]==403



def test_integrated_authoritative_university_lifecycle(pilot,db):
    send,_=pilot

    def expect(status, route, role, body=None, **kwargs):
        result=send(route,role,body,**kwargs)
        assert result[0]==status,(route,result[0],result[1])
        return result[1]

    def operator(verb,target,role="operator",key=None,**fields):
        return send(API+"platform/actions",role,{"action":verb,"target":target,"request_id":key or str(uuid4()),
            "fields":{"confirm":True,"reason":"Private synthetic commercial reason",**fields}})

    expect(202,APPLICATION,None,application())
    applications=expect(200,API+"platform/applications","operator")
    app=applications["items"][0]["id"]
    for verb,fields in (("review",{}),("approve",{}),("provision",{"slug":"northstar-university"})):
        result=operator(verb,app,**fields)
        assert result[0]==200,result
    tenant=result[1]["university_id"]
    prefix=ROOT_ROUTE+tenant
    assert expect(200,API+"contexts","operator")["contexts"][0]["role"]=="platform_owner"
    assert operator("invite_owner",app)[0]==200
    expect(200,DELIVERY,"operator",{"fail":False})
    token=expect(200,INBOX,"app-owner")["invitations"][0]["token"]
    assert accept_owner(send,tenant,token)[0]==200
    assert expect(200,API+"context","app-owner",{"context":tenant})["role"]=="university_owner"
    assert expect(200,prefix+"/onboarding","app-owner")["access_status"]=="setup_only"
    brand_and_limits(send,prefix)

    def entity(kind,name,parent=None,**options):
        payload={"fields":academic_fields(kind,name,parent,**options)}
        return expect(201,prefix+"/admin/academic/entries","app-owner",payload)["entry"]["id"]

    faculty=entity("faculty","Northstar Engineering")
    doc=publish_source(send,prefix,upload=original("application/pdf",synthetic_pdf()),faculty=faculty)
    assert expect(200,prefix+"/onboarding","app-owner")["requirements"]["knowledge"] is False
    expect(409,prefix+"/onboarding","app-owner",{"stage":4,"submit":True})
    programme=entity("programme","Northstar Robotics",faculty)
    intake=entity("intake","September 2027",programme,starts_on="2027-09-01")
    assert expect(200,prefix+"/onboarding","app-owner")["requirements"]["knowledge"] is True
    expect(200,prefix+f"/admin/knowledge/sources/{doc}/1/download","app-owner",{"allow_download":True})
    student=expect(201,prefix+"/admin/students/invitations","app-owner",{"email":IDENTITIES["app-student"]["email"]})
    expect(403,prefix+"/announcements","app-student")
    assert expect(200,prefix+"/onboarding","app-owner",{"stage":4,"submit":True})["status"]=="awaiting_final_activation"
    assert operator("activate",app)[1]["code"]=="subscription_ineligible"
    assert operator("activate",app,role="app-owner")[0]==403

    today=datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()
    terms={"period_id":None,"renewed_from":None,"revision":0,"reference":"Synthetic Northstar contract",
        "plan_name":"Northstar MVP pilot","value":"0.00","currency":"MYR","starts_on":str(today),
        "ends_on":str(today+timedelta(days=7)),"student_seats":5,"admin_seats":2,"allocation":3,
        "state":"confirmed","notes":"Private operator-only contract note"}
    key=str(uuid4())
    setup=operator("contract_save",tenant,key=key,**terms)
    assert setup[0]==200,setup
    assert operator("contract_save",tenant,key=key,**terms)[1]==setup[1]
    period=setup[1]["period_id"]
    assert operator("credit_adjust",tenant,period_id=period,units=1)[0]==200
    assert operator("activate",app)[0]==200
    accept=claims(IDENTITIES["app-student"],f"select public.pilot_accept_invitation('{tenant}',"
                                             f"'{student['local_delivery_code']}')")
    assert json.loads(db(accept))["role"]=="student"
    assert expect(200,API+"context","app-student",{"context":tenant})["role"]=="student"
    profile={"student":IDENTITIES["app-student"]["id"],"programme":programme,
             "intake":intake,"additional":[],"confirmed":True}
    expect(200,prefix+"/admin/academic/confirmed-context","app-owner",profile)

    delegate=expect(201,prefix+"/admin/settings/invitations","app-owner",{"email":IDENTITIES["app-admin"]["email"]})
    expect(200,prefix+"/admin-invitations/accept","app-admin",{"token":delegate["local_delivery_code"]})
    member=IDENTITIES["app-admin"]["id"]
    expect(200,prefix+f"/admin/settings/members/{member}/permissions","app-owner",
           {"revision":0,"permissions":["knowledge_read"]})
    assert expect(200,prefix+"/admin/access","app-admin")=={"owner":False,"permissions":["knowledge_read"]}
    expect(200,prefix+"/admin/knowledge","app-admin")
    for suffix in ("/admin/audit","/admin/settings","/admin/usage"):
        expect(403,prefix+suffix,"app-admin")
    expect(403,API+"platform/subscriptions","app-owner")
    expect(403,prefix+"/admin/knowledge","meranti-admin")

    key=str(uuid4())
    status,answer,_=chat(send,tenant,"app-student",key=key,question=TITLE)
    assert status==200 and answer["status"]=="answered",answer
    assert GUIDANCE in answer["text"]
    source=answer["sources"][0]
    assert (source["document_id"],source["version"],source["pdf_page"])==(doc,1,2)
    assert source["pdf_url"]==source["source_url"]+"/pdf"
    assert expect(200,source["pdf_url"],"app-student").startswith(b"%PDF")
    expect(403,source["pdf_url"],"meranti")
    assert chat(send,tenant,"app-student",key=key,question=TITLE)[1]==answer
    saved=expect(200,prefix+"/conversations/"+answer["conversation_id"],"app-student")
    assert saved["turns"][0]["answer"]["text"]==answer["text"]

    for suffix in ("/admin/overview","/admin/questions-analytics","/admin/knowledge","/admin/academic",
                   "/admin/announcements","/admin/students","/admin/branding","/admin/audit","/admin/settings"):
        expect(200,prefix+suffix,"app-owner")
    assert expect(200,prefix+"/branding","app-student")["display_name"]==CITY_BRAND["display_name"]
    overview=expect(200,prefix+"/admin/overview","app-owner")
    credits={"allocated":3,"adjusted":1,"consumed":1,"reserved":0,"expired":0,"available":3}
    assert overview["subscription"]["credits"]==credits
    assert overview["subscription"]["plan_name"]=="Northstar MVP pilot"
    assert overview["commercial_seats"]["student"]["contracted"]==5
    assert overview["commercial_seats"]["administrator"]["contracted"]==2
    assert overview["recent_activity"] and overview["knowledge_status"]["published"]==1
    assert json.loads(db(f"select pilot_private.credit_balance('{period}',clock_timestamp())"))==credits

    assert operator("suspend",tenant)[0]==200
    expect(403,source["pdf_url"],"app-student")
    expect(403,prefix+"/announcements","app-student")
    expect(200,ROOT_ROUTE+MERANTI+"/announcements","meranti")
    assert operator("reactivate",tenant)[0]==200
    expect(200,source["pdf_url"],"app-student")

    audit_rows=expect(200,prefix+"/admin/audit?limit=50","app-owner")["items"]
    for action in ("subscription_created","credit_adjusted","credit_consumed","university_suspend","university_reactivate"):
        found=next(row for row in audit_rows if row["action"]==action)
        assert found["actor_id"] is None and found["id"].startswith("credit-" if action=="credit_consumed" else "platform-")
        details=expect(200,prefix+"/admin/audit/"+found["id"],"app-owner")
        assert "Private" not in json.dumps(details)
        expect(403,prefix+"/admin/audit/"+found["id"],"app-admin")
        if action=="credit_consumed":
            assert details["details"]=={"units":1}
            assert answer["conversation_id"] not in json.dumps(details)
    platform_audit=expect(200,API+"platform/audit?university_id="+tenant,"operator")["items"]
    assert any(row["action"]=="subscription_created" for row in platform_audit)


def test_future_withdrawn_and_expired_sources_do_not_unlock_final_activation(pilot,db):
    send,_=pilot
    app,tenant,prefix=setup_owner(send)
    brand_and_limits(send,prefix)
    when=datetime.now(ZoneInfo("Asia/Kuala_Lumpur"))
    future=(when+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    doc=publish_source(send,prefix,effective=future)
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":True})[0]==409
    assert send(prefix+f"/admin/knowledge/sources/{doc}/1/withdraw","app-owner",
                {"confirm":True,"reason":"Synthetic future policy removed"})[0]==200
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":True})[0]==409
    expired_draft=str(uuid4())
    db(f"""insert into pilot_private.knowledge_drafts(university_id,id,title,status,source_id)
        values ('{tenant}','{expired_draft}','Expired synthetic policy','published','{doc}');
        insert into public.pilot_source_versions
        (university_id,document_id,version,bundle_sha256,published_at,effective_at,expires_at)
        values ('{tenant}','{doc}',2,repeat('a',64),now()-interval '4 days',now()-interval '3 days',now()-interval '1 day');
        insert into pilot_private.knowledge_versions(university_id,document_id,version,draft_id,manifest)
        select university_id,document_id,2,'{expired_draft}',manifest from pilot_private.knowledge_versions
        where (university_id,document_id,version)=('{tenant}','{doc}',1)""")
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":True})[0]==409
    expires=(when+timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    live=publish_source(send,prefix,expires=expires)
    assert send(prefix+"/onboarding","app-owner",{"stage":4,"submit":True})[0]==200
    assert send(prefix+f"/admin/knowledge/sources/{live}/1/withdraw","app-owner",
                {"confirm":True,"reason":"Synthetic policy removed before rollout"})[0]==200
    assert action(send,app,"activate")[1]["code"]=="onboarding_incomplete"
    assert db(f"select status from public.pilot_universities where id='{tenant}'")=="setup_only"


def test_context_resolution_independent_memberships_and_expired_session(pilot,db):
    send,_=pilot
    assert send(API+"contexts","invalid-session")[0]==401
    assert send(API+"context","city",{"context":"platform"})[0]==403
    assert send(API+"context","city",{"context":MERANTI})[0]==403
    db(f"insert into public.pilot_memberships(university_id,user_id,role) values ('{MERANTI}','{CITY_STUDENT['id']}','student')")
    contexts=send(API+"contexts","city")[1]["contexts"]
    assert {c["id"] for c in contexts}=={CITY,MERANTI}
    assert send(API+"context","city",{"context":MERANTI})[1]["role"]=="student"
    assert "South" in chat(send,MERANTI,"city",question="Where is the study library?")[1]["text"]
    assert "North" in chat(send,CITY,"city",question="Where is the study library?")[1]["text"]
    db(f"update public.pilot_memberships set status='suspended' where (university_id,user_id)=('{MERANTI}','{CITY_STUDENT['id']}')")
    assert send(API+"context","city",{"context":MERANTI})[0]==403
    assert send(API+"context","city",{"context":CITY})[0]==200


def test_delivery_shared_with_admin_and_student_and_discards_expired_retries(pilot,db):
    send,_=pilot
    created=send(ROOT_ROUTE+CITY+"/admin/settings/invitations","city-owner",{"email":IDENTITIES["app-owner"]["email"]})
    assert created[0]==409  # Fixture already occupies both default administrator seats.
    db(f"update public.pilot_entitlements set admin_seat_cap=3 where university_id='{CITY}'")
    created=send(ROOT_ROUTE+CITY+"/admin/settings/invitations","city-owner",{"email":IDENTITIES["app-owner"]["email"]})
    assert created[0]==201
    assert send(ROOT_ROUTE+CITY+"/admin/students/invitations","city-owner",{"email":IDENTITIES["app-student"]["email"]})[0]==201
    assert send(DELIVERY,"operator",{"fail":True})[1]["retries"]==2
    db(f"update public.pilot_invitations set created_at=now()-interval '8 days',expires_at=now()-interval '1 day' "
       f"where id='{created[1]['invitation_id']}'")
    assert send(DELIVERY,"operator",{"fail":False})[1]=={"delivered":1,"retries":0,"obsolete":1}
    assert send(INBOX,"app-owner")[1]["invitations"]==[]
    assert send(INBOX,"app-student")[1]["invitations"][0]["role"]=="student"
    assert send(DELIVERY,"operator",{"fail":False})[1]["delivered"]==0
    assert db("select count(*) from pilot_private.mock_invitation_receipts")=="1"


def test_domain_conflicts_revocation_and_platform_audit_rollback(pilot,db):
    send,_=pilot
    app,tenant,prefix=setup_owner(send)
    assert set_domain(send,prefix)[0]==200
    assert send(ROOT_ROUTE+CITY+"/onboarding/domains","city-owner",{"action":"start","domain":"northstar.invalid"})[0]==409
    policy={"individual":True,"bulk":True,"domain":True,"automatic":True}
    assert send(prefix+"/admin/students/settings","app-owner",{"settings":policy,"domains":["northstar.invalid"]})[0]==200
    assert send(prefix+"/onboarding/domains","app-owner",{"action":"revoke","domain":"northstar.invalid"})[0]==200
    assert db(f"select domain||'|'||automatic from pilot_private.student_registration_settings where university_id='{tenant}'")=="false|false"
    assert db("select count(*) from pilot_private.student_verified_domains where domain='northstar.invalid'")=="0"
    assert db(claims(CITY_OWNER,"select * from pilot_private.platform_onboarding_audit"),check=False).returncode
    assert db(claims(CITY_OWNER,"select * from pilot_private.invitation_delivery"),check=False).returncode
    second=start(send,website="https://second.invalid")
    db("alter table pilot_private.platform_onboarding_audit add constraint test_audit_fault check (action<>'review') not valid")
    try:
        failure=db(claims(OPERATOR,f"select public.pilot_platform_onboarding('{second}','review',null,'{WORKER}')"),check=False)
        assert failure.returncode and "test_audit_fault" in failure.stderr
        assert db(f"select status from pilot_private.university_applications where id='{second}'")=="submitted"
    finally:
        db("alter table pilot_private.platform_onboarding_audit drop constraint test_audit_fault")
