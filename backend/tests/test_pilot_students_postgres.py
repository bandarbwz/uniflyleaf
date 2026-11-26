"""Student administration and accounting against real, disposable PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from test_pilot_academic_postgres import model, send_accessor
from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, IDENTITIES, MERANTI, ROOT_ROUTE, WORKER,
    chat, claims, client, db, db_cluster, literal,
)
from university_api.gemini_review import ProviderFailure, exact_mock

ROOT = ROOT_ROUTE + CITY
ADMIN = ROOT + "/admin/students"
REGISTER = "/api/pilot/registration"
DOMAIN = "students.city.invalid"


@pytest.fixture(autouse=True)
def owner_marker(db, monkeypatch):
    db(f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner')")
    monkeypatch.setenv("PILOT_MEMBERSHIPS_ENABLED", "true")


@pytest.fixture
def candidate(db, monkeypatch):
    def create(name, confirmed=True, domain=DOMAIN):
        identity={"id":str(uuid4()),"email":f"{name}@{domain}"}
        db(f"insert into auth.users(id,email,email_confirmed_at) values "
           f"('{identity['id']}',{literal(identity['email'])},{'now()' if confirmed else 'null'})")
        monkeypatch.setitem(IDENTITIES,name,identity)
        return identity
    return create


def admin(send, route="", body=None, account="city-owner"):
    return send(ADMIN+route,account,body)


def configure_domain(db, send, *, automatic=False):
    db(f"insert into pilot_private.student_verified_domains values ('{DOMAIN}','{CITY}',now(),false) "
       "on conflict do nothing")
    settings={"individual":True,"bulk":True,"domain":True,"automatic":automatic}
    response=admin(send,"/settings",{"settings":settings,"domains":[DOMAIN]})
    assert response[0]==200,response[1]


def grant(db, *permissions):
    db("insert into pilot_private.knowledge_permissions(university_id,user_id,permission) "
       f"select '{CITY}','{CITY_ADMIN['id']}',permission from unnest({literal(list(permissions))}) grants(permission)")


def capacities(send):
    return admin(send)[1]["capacity"]


def invite(send, email):
    status, row, _ = admin(send,"/invitations",{"email":email})
    assert status==201,row
    return row


def accept(send, identity, row):
    return send(ROOT+"/invitations/accept",identity,{"token":row["local_delivery_code"]})


def limits(send, values, student=None):
    route=f"/{student}/limits" if student else "/limits"
    status,result,_=admin(send,route,{"limits":values})
    assert status==200,result
    return result


def test_invitation_rotates_one_reservation_and_is_single_use(client, db, candidate):
    send,_=client
    person=candidate("invite")
    candidate("unconfirmed",confirmed=False)
    before=capacities(send)
    issued=invite(send,person["email"].upper())
    first=capacities(send)
    assert first["reserved"]==before["reserved"]+1 and first["occupied"]==before["occupied"]
    assert first["available"]==first["allowance"]-first["occupied"]-first["reserved"]
    resent=admin(send,f"/invitations/{issued['invitation_id']}",{"action":"resend"})[1]
    assert "token" not in resent and resent["local_delivery_code"]!=issued["local_delivery_code"]
    assert capacities(send)==first
    assert accept(send,"invite",issued)[0]==404
    assert accept(send,"unconfirmed",resent)[0]==404
    assert accept(send,"invite",resent)[0]==200
    assert accept(send,"invite",resent)[0]==404
    after=capacities(send)
    assert after["occupied"]==first["occupied"]+1 and after["reserved"]==first["reserved"]-1
    assert after["available"]==first["available"]
    assert "local_delivery_code" not in str(admin(send)[1])
    assert send(ROOT+"/invitations","city-admin",{"email":"b@domain.invalid"})[0]==403
    assert send(ROOT_ROUTE+MERANTI+"/invitations/accept","invite",{"token":resent["local_delivery_code"]})[0]==404
    revoked=invite(send,"revoke@students.city.invalid")
    assert admin(send,f"/invitations/{revoked['invitation_id']}",{"action":"revoke"})[0]==200
    expiring=candidate("expired")
    expired=invite(send,expiring["email"])
    db(f"update public.pilot_invitations set created_at=now()-interval '2 days', expires_at=now()-interval '1 day' "
       f"where id='{expired['invitation_id']}'")
    assert accept(send,"expired",expired)[0]==404
    assert capacities(send)["reserved"]==0


def test_csv_reports_rows_and_replay_never_reissues_codes(client):
    send,_=client
    text="email\nA@students.city.invalid\na@students.city.invalid\ninvalid\na,b\n"
    preview=admin(send,"/invitations/bulk",{"csv":text,"confirm":False,"batch":None})[1]
    assert [row["status"] for row in preview["rows"]]==["ready","duplicate_row","invalid_email","invalid_email"]
    assert capacities(send)["reserved"]==0
    body={"csv":text,"confirm":True,"batch":str(uuid4())}
    result=admin(send,"/invitations/bulk",body)[1]
    assert result["rows"][0]["status"]=="created" and "local_delivery_code" in result["rows"][0]
    replay=admin(send,"/invitations/bulk",body)[1]
    assert replay["replayed"] and "local_delivery_code" not in str(replay)
    assert admin(send,"/invitations/bulk",body|{"csv":"email\nb@students.city.invalid"})[0]==409
    assert capacities(send)["reserved"]==1
    assert admin(send,"/invitations/bulk",{"csv":"email\n"+"b@students.city.invalid\n"*101,"confirm":False,"batch":None})[0]==400
    content=admin(send,"/template")[1]
    assert content==b"email\r\nstudent@example.invalid\r\n"


def test_verified_domain_default_approval_and_concurrent_capacity(client, db, candidate):
    send,_=client
    one,two=candidate("one"),candidate("two")
    candidate("wrong",domain="not-city.invalid")
    candidate("unverified",confirmed=False)
    fake={"settings":{"individual":True,"bulk":True,"domain":True,"automatic":False},"domains":[DOMAIN]}
    assert admin(send,"/settings",fake)[0]==400
    configure_domain(db,send)
    assert send(REGISTER,"wrong",{})[0]==409 and send(REGISTER,"unverified",{})[0]==409
    before=capacities(send)
    for name in ("one","two"):
        status,row,_=send(REGISTER,name,{})
        assert status==200 and row["status"]=="pending"
        assert send(ROOT+"/conversations",name)[0]==403
    assert capacities(send)==before
    db(f"update public.pilot_entitlements set rollout_seat_cap={before['occupied']+1} where university_id='{CITY}'")
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows=list(pool.map(lambda person: admin(send,f"/{person['id']}/decision",{"action":"approve"}), (one,two)))
    assert sorted(row[0] for row in rows)==[200,409]
    winner,loser=(one,two) if rows[0][0]==200 else (two,one)
    assert admin(send,f"/{loser['id']}/decision",{"action":"reject"})[0]==200
    assert send(ROOT+"/conversations","one" if winner==one else "two")[0]==200
    assert capacities(send)["available"]==0
    configure_domain(db,send,automatic=True)
    candidate("waiting")
    assert send(REGISTER,"waiting",{})[1]["status"]=="pending"
    assert admin(send,f"/{winner['id']}/status",{"action":"suspend"})[0]==200
    candidate("automatic")
    assert send(REGISTER,"automatic",{})[1]["status"]=="approved"
    assert admin(send,f"/{winner['id']}/status",{"action":"reactivate"})[0]==409


def test_acl_academic_and_membership_keeps_usage(client, db, model, monkeypatch):
    send,_=client
    faculty, programme,intake,_,other,other_intake=model
    target=CITY_STUDENT["id"]
    monkeypatch.setenv("PILOT_PUBLICATIONS_ENABLED","true")
    assert admin(send,account="city-admin")[0]==403
    assert send(ROOT_ROUTE+MERANTI+"/admin/students","city-owner")[0]==403
    grant(db,"student_read","student_academic")
    assert admin(send,account="city-admin")[0]==200
    assert admin(send,f"/{target}/status",{"action":"suspend"},account="city-admin")[0]==403
    assert admin(send,f"/{target}/academic",{"programme":programme,"intake":intake,
                "additional":[{"programme":other,"intake":other_intake}]},account="city-admin")[0]==200
    row=next(r for r in admin(send)[1]["students"] if r["id"]==target)
    assert row["academic"]["faculty"]==faculty and row["academic"]["additional"][0]["programme"]==other
    limits(send,{"questions_day":1})
    answer=chat(send,question="Where is the study library?")[1]
    assert answer["status"]=="answered"
    assert admin(send,f"/{target}/status",{"action":"suspend"})[0]==200
    assert send(ROOT+"/conversations")[0]==403
    assert send(ROOT+"/announcements")[0]==403
    assert admin(send,f"/{target}/status",{"action":"reactivate"})[0]==200
    assert chat(send)[1]["code"]=="question_quota"
    assert send(ROOT+"/conversations/"+answer["conversation_id"])[0]==200
    assert send(answer["sources"][0]["source_url"])[0]==200
    assert send(ROOT+"/announcements")[0]==200
    assert admin(send,f"/{target}/status",{"action":"revoke"})[0]==200
    assert send(ROOT+"/conversations")[0]==403
    assert db(f"select count(*) from auth.users where id='{target}'")=="1"


def test_periods_inheritance_and_existing_conversation(client, db):
    send,_=client
    windows=db("""select period,starts_at at time zone 'Asia/Kuala_Lumpur',resets_at at time zone 'Asia/Kuala_Lumpur'
      from pilot_private.student_usage_windows('2026-11-23 00:00:00+08') order by period""")
    assert windows.splitlines()==["day|2026-11-23 00:00:00|2026-11-24 00:00:00",
        "month|2026-11-01 00:00:00|2026-12-01 00:00:00","week|2026-11-23 00:00:00|2026-11-30 00:00:00"]
    limits(send,{"questions_day":None,"questions_week":3,"conversations_day":1,"conversations_month":1})
    key=str(uuid4())
    first=chat(send,key=key,question="Is the moon blue?")[1]
    assert first["status"]=="missing_evidence"
    assert chat(send,key=key,question="Is the moon blue?")[1]==first
    assert chat(send,key=key,question="Different question?")[1]["code"]=="idempotency_conflict"
    assert chat(send)[1]["code"]=="conversation_quota"
    assert chat(send,conversation_id=first["conversation_id"])[0]==200
    student=CITY_STUDENT["id"]
    adjusted=limits(send,{"questions_week":0,"conversations_month":None},student)
    assert adjusted["overrides"]["questions_week"]==0 and adjusted["effective"]["conversations_month"] is None
    assert adjusted["periods"]["week"]["questions"]==2
    assert chat(send,conversation_id=first["conversation_id"])[1]["code"]=="question_quota"
    inherited=limits(send,{},student)
    assert inherited["effective"]["questions_week"]==3 and inherited["overrides"]=={}
    # Previous local day does not occupy a slot today. Its month still counts.
    db("update pilot_private.inference_requests set admitted_at=clock_timestamp()-interval '1 day' "
       "where state='completed'")
    new_period=chat(send,conversation_id=first["conversation_id"])
    assert new_period[0]==200
    assert send(ROOT+"/usage")[1]["student_limits"]["periods"]["day"]["conversations"]==1


def test_concurrent_reservation_and_technical_release(client, db):
    send,server=client
    limits(send,{"questions_day":2,"conversations_week":1})
    def reserve(_):
        sql=(f"select public.pilot_usage_reserve_chat('{CITY}','{WORKER}','{uuid4()}',"
             f"'{('a'*64)}',null)")
        import json
        return json.loads(db(claims(CITY_STUDENT,sql)))
    with ThreadPoolExecutor(max_workers=2) as workers:
        rows=list(workers.map(reserve,range(2)))
    assert sorted(row.get("error","held") for row in rows)==["conversation_quota","held"]
    db("update pilot_private.inference_requests set state='expired' where state in ('active','queued')")
    def fail(_):
        raise ProviderFailure("provider_timeout")
    server.pilot_providers=(fail,exact_mock)
    assert chat(send,question="Where is the study library?")[0]==504
    meters=send(ROOT+"/usage")[1]["student_limits"]["periods"]["week"]
    assert meters["questions"]==0 and meters["conversations"]==0
    server.pilot_providers=(exact_mock,exact_mock)
    assert chat(send,question="Where is the study library?")[1]["status"]=="answered"
