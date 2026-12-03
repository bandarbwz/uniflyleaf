"""University team HTTP contracts and database safeguards on synthetic PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, IDENTITIES, MERANTI, MERANTI_ADMIN, ROOT_ROUTE,
    claims, client, db, db_cluster, literal,
)

ROOT = ROOT_ROUTE + CITY
SETTINGS = ROOT + "/admin/settings"
TEAM = SETTINGS + "/members/"
INVITATIONS = SETTINGS + "/invitations"
ACCEPT = ROOT + "/admin-invitations/accept"


@pytest.fixture
def team(db):
    db(f"""insert into pilot_private.dashboard_access values
        ('{CITY}','{CITY_OWNER['id']}','owner'),('{MERANTI}','{MERANTI_ADMIN['id']}','owner');
        update public.pilot_entitlements set admin_seat_cap=3 where university_id='{CITY}'""")
    return db


@pytest.fixture
def invitee(team, monkeypatch):
    def create(*, confirmed=True):
        uid = str(uuid4())
        email = f"{uid}@city.invalid"
        team(f"insert into auth.users(id,email,email_confirmed_at) values ('{uid}','{email}',"
             + ("now()" if confirmed else "null") + ")")
        monkeypatch.setitem(IDENTITIES, uid, {"id":uid, "email":email})
        return uid, email
    return create


def send_invite(send, email, account="city-owner"):
    return send(INVITATIONS, account, {"email":email})


def accept(send, identity, token, tenant=CITY):
    return send(ROOT_ROUTE + tenant + "/admin-invitations/accept", identity, {"token":token})


def grant(send, permissions, rev=0, member=CITY_ADMIN["id"], account="city-owner"):
    return send(TEAM + member + "/permissions", account, {"revision":rev,"permissions":permissions})


def status(send, action, rev=0, member=CITY_ADMIN["id"], account="city-owner"):
    return send(TEAM + member + "/status", account, {"revision":rev,"action":action,"confirm":True})


def test_owner_only_roster_capacity_and_read_only_subscription(client, team):
    send, _ = client
    for who in ("city-admin", "city", "meranti-admin", "guest", "operator"):
        assert send(SETTINGS, who)[0] == 403
        assert send_invite(send, "team@city.invalid", who)[0] == 403
    assert send(SETTINGS, None)[0] == 401
    response, result, headers = send(SETTINGS, "city-owner")
    assert response == 200 and headers["Cache-Control"] == "no-store"
    assert result["university"]["timezone"] == "Asia/Kuala_Lumpur"
    assert result["registration"]["automatic"] is False
    assert result["capacity"]["active_admins"] == 2 and result["capacity"]["admin_seat_cap"] == 3
    assert result["capacity"]["reserved_admin_invites"] == result["capacity"]["reserved_student_invites"] == 0
    assert all(value is None for value in result["subscription"].values())
    by_id = {row["id"]:row for row in result["members"]}
    assert set(by_id) == {CITY_OWNER["id"],CITY_ADMIN["id"]}
    assert by_id[CITY_OWNER["id"]]["role"] == "owner"
    assert by_id[CITY_ADMIN["id"]]["permissions"] == []
    assert "team_revision" not in by_id[CITY_ADMIN["id"]]
    assert send(SETTINGS, "city-owner", {"admin_seat_cap":100})[0] == 404
    assert send(ROOT + "/admin/usage", "city-admin")[0] == 403
    assert send(ROOT + "/admin/usage", "city-owner")[0] == 200
    assert json.loads(team(claims(CITY_ADMIN,f"select public.pilot_seat_capacity('{CITY}')"))) == {"error":"forbidden"}
    for role in ("anon","service_role"):
        denied = team(f"set role {role}; select public.pilot_team_settings('{CITY}')",check=False)
        assert denied.returncode and "permission denied" in denied.stderr
    assert team(claims(CITY_OWNER,"update public.pilot_entitlements set admin_seat_cap=50"),check=False).returncode


def test_secure_invitation_resend_expiry_and_single_use(client, team, invitee):
    send, _ = client
    uid, email = invitee()
    wrong_uid, _ = invitee()
    baseline = send(SETTINGS,"city-owner")[1]["capacity"]
    result = send_invite(send,email,account="city-owner")
    assert result[0] == 201, result
    invite = result[1]
    old_code = invite["local_delivery_code"]
    assert len(old_code) == 64 and len(invite["invitation_id"]) == 36
    pending = send(SETTINGS,"city-owner")[1]["invitations"][0]
    assert pending["status"]=="invited" and old_code not in json.dumps(pending)
    assert team(f"select token_hash=sha256(convert_to('{old_code}','UTF8')) from public.pilot_invitations") == "t"
    assert accept(send,wrong_uid,old_code)[0] == 404
    assert accept(send,uid,old_code,MERANTI)[0] == 404
    assert accept(send,uid,old_code[:-1]+("0" if old_code[-1]!="0" else "1"))[0] == 404
    student_rpc = team(claims(IDENTITIES[uid],f"select public.pilot_accept_invitation('{CITY}','{old_code}')"))
    assert json.loads(student_rpc) == {"error":"invitation_unavailable"}
    path = INVITATIONS+"/"+invite["invitation_id"]
    resent = send(path,"city-owner",{"action":"resend","confirm":True})
    assert resent[0] == 200 and resent[1]["invitation_id"] == invite["invitation_id"]
    code = resent[1]["local_delivery_code"]
    assert code != old_code and accept(send,uid,old_code)[0] == 404
    assert send(SETTINGS,"city-owner")[1]["capacity"]["reserved_admin_invites"] == 1
    assert accept(send,uid,code)[1] == {"role":"university_admin","status":"active","university_id":CITY}
    assert accept(send,uid,code)[0] == 404
    assert send(ROOT+"/admin/access",uid)[1] == {"owner":False,"permissions":[]}
    counts = send(SETTINGS,"city-owner")[1]["capacity"]
    assert counts["active_admins"]==3 and counts["reserved_admin_invites"]==0
    for key in ("active_students","reserved_student_invites","available_student_seats"):
        assert counts[key]==baseline[key]
    audit = send(ROOT+"/admin/audit?category=Settings","city-owner")[1]
    assert [row["action"] for row in audit["items"]] == ["team_member_activated","team_invitation_resent","team_invitation_issued"]
    for item in audit["items"]:
        detail = json.dumps(send(ROOT+"/admin/audit/"+item["id"],"city-owner")[1])
        assert old_code not in detail and code not in detail and email not in detail


def test_unverified_expired_and_revoked_invitations_release_reservations(client, team, invitee):
    send, _ = client
    uid,email = invitee(confirmed=False)
    candidate = send_invite(send,email)[1]
    assert accept(send,uid,candidate["local_delivery_code"])[0] == 404
    assert send(INVITATIONS+"/"+candidate["invitation_id"],"city-owner",{"action":"revoke","confirm":True})[0] == 200
    assert accept(send,uid,candidate["local_delivery_code"])[0] == 404
    assert send(SETTINGS,"city-owner")[1]["capacity"]["reserved_admin_invites"] == 0
    team(f"update auth.users set email_confirmed_at=now() where id='{uid}'")
    entry = send_invite(send,email)[1]
    team(f"update public.pilot_invitations set created_at=now()-interval '8 days',expires_at=now()-interval '1 day' "
         f"where id='{entry['invitation_id']}'")
    assert accept(send,uid,entry["local_delivery_code"])[0] == 404
    assert send(SETTINGS,"city-owner")[1]["capacity"]["reserved_admin_invites"] == 0
    assert send_invite(send,email)[0] == 201


def test_student_cannot_use_admin_invitation_and_admin_cannot_use_student_token(client, team, invitee):
    send, _ = client
    assert send_invite(send,CITY_STUDENT["email"])[0] == 409
    # A verified recipient acquires a student membership after the admin invitation.
    uid,email = invitee()
    code = send_invite(send,email)[1]["local_delivery_code"]
    team(f"insert into public.pilot_memberships(university_id,user_id,role) values ('{CITY}','{uid}','student')")
    assert accept(send,uid,code)[0] == 409
    assert send(ROOT+"/admin/access",uid)[0] == 403
    other, other_email = invitee()
    token = json.loads(team(claims(CITY_OWNER,f"select public.pilot_invite_student('{CITY}','{other_email}')")))["token"]
    assert accept(send,other,token)[0]==404
    assert team(f"select role from public.pilot_memberships where user_id='{uid}'")=="student"


def test_preexisting_admin_invite_from_non_owner_cannot_be_accepted(client, team, invitee):
    send, _ = client
    uid,email = invitee()
    issued = json.loads(team(f"set request.jwt.claim.sub='{CITY_ADMIN['id']}'; "
                             f"select pilot_private.issue_invitation('{CITY}','{email}','university_admin',false)"))
    assert accept(send,uid,issued["token"])[0]==404
    assert send(SETTINGS,"city-owner")[1]["capacity"]["active_admins"]==2
    assert send(INVITATIONS+"/"+issued["invitation_id"],"city-owner",{"action":"revoke","confirm":True})[0]==200


def test_owner_protection_dependencies_and_immediate_permission_changes(client, team):
    send, _ = client
    owner_id = CITY_OWNER["id"]
    assert grant(send,["overview_read"],member=owner_id)[0] == 403
    assert status(send,"revoke",member=owner_id)[0] == 403
    assert status(send,"suspend",member=MERANTI_ADMIN["id"])[0] == 404
    assert status(send,"suspend",account="city-admin")[0] == 403
    assert grant(send,["owner"])[0] == 400
    assert grant(send,["knowledge_write"])[1]["code"] == "permission_dependency"
    assert grant(send,["audit_read"],account="city-admin")[0] == 403
    assert send(ROOT+"/admin/knowledge","city-admin")[0]==403
    first = grant(send,["knowledge_read","knowledge_write","audit_read"])
    assert first[0] == 200 and first[1]["revision"] == 1
    assert send(ROOT+"/admin/access","city-admin")[1]["permissions"] == ["audit_read","knowledge_read","knowledge_write"]
    assert send(ROOT+"/admin/knowledge","city-admin")[0]==200
    assert send(ROOT+"/admin/students","city-admin")[0]==403
    assert send(ROOT+"/admin/knowledge","city-admin",{"kind":"instruction","title":"Historical test","body":"Synthetic"})[0]==201
    assert grant(send,["knowledge_read"],rev=1)[0] == 200
    assert send(ROOT+"/admin/knowledge","city-admin",{"kind":"instruction","title":"Denied","body":"Synthetic"})[0]==403
    assert send(ROOT+"/admin/audit","city-admin")[0]==403
    assert grant(send,[],rev=2)[0] == 200
    assert send(ROOT+"/admin/knowledge","city-admin")[0]==403
    assert send(ROOT+"/admin/access","city-admin")[1] == {"permissions":[],"owner":False}
    audit = send(ROOT+"/admin/audit?"+urlencode({"actor":CITY_ADMIN["id"]}),"city-owner")[1]
    assert audit["items"][0]["actor_role"] == "university_admin" and audit["items"][0]["action"] == "knowledge_draft_created"
    row = send(ROOT+"/admin/audit?"+urlencode({"action":"team_permissions_changed"}),"city-owner")[1]["items"][0]
    detail = send(ROOT+"/admin/audit/"+row["id"],"city-owner")[1]["details"]
    assert detail == {"before":{"permissions":["knowledge_read"]},"after":{"permissions":[]}}


def test_atomic_capacity_and_concurrent_permission_revision(client, team, invitee):
    send, _ = client
    first, second = invitee(), invitee()
    barrier = Barrier(2)
    def invite(candidate):
        barrier.wait(timeout=5)
        return send_invite(send,candidate[1])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(invite,[first,second]))
    assert sorted(result[0] for result in results) == [201,409]
    assert [result[1]["code"] for result in results if result[0]==409] == ["seat_limit"]
    pos = 0 if results[0][0]==201 else 1
    uid = (first,second)[pos][0]
    code = results[pos][1]["local_delivery_code"]
    barrier = Barrier(2)
    def race_accept(_):
        barrier.wait(timeout=5)
        return accept(send,uid,code)[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(race_accept, range(2))) == [200,404]
    assert team(f"select active::text||'|'||reserved from pilot_private.seats('{CITY}','university_admin',now())") == "3|0"
    barrier = Barrier(2)
    def concurrent(permission):
        barrier.wait(timeout=5)
        return grant(send,[permission])
    with ThreadPoolExecutor(max_workers=2) as pool:
        updates=list(pool.map(concurrent,["overview_read","student_read"]))
    assert sorted(item[0] for item in updates)==[200,409]
    chosen=[item[1]["permissions"] for item in updates if item[0]==200][0]
    assert send(ROOT+"/admin/access","city-admin")[1]["permissions"]==chosen


def test_suspension_reactivation_capacity_and_revoked_membership_keeps_other_tenant(client, team, invitee):
    send, _ = client
    uid = CITY_ADMIN["id"]
    team(f"insert into public.pilot_memberships(university_id,user_id,role) values ('{MERANTI}','{uid}','university_admin'); "
         f"insert into pilot_private.knowledge_permissions values ('{MERANTI}','{uid}','audit_read')")
    assert grant(send,["student_read"])[0]==200
    assert status(send,"suspend",1)[1]=={"status":"suspended","revision":2}
    assert send(ROOT+"/admin/access","city-admin")[0]==403
    assert send(ROOT_ROUTE+MERANTI+"/admin/access","city-admin")[1]["permissions"]==["audit_read"]
    first, second = invitee(), invitee()
    results = [send_invite(send,email)[1] for _,email in (first,second)]
    assert status(send,"reactivate",2)[1]["code"]=="seat_limit"
    assert send(INVITATIONS+"/"+results[0]["invitation_id"],"city-owner",{"action":"revoke","confirm":True})[0]==200
    assert status(send,"reactivate",2)[1]=={"status":"active","revision":3}
    assert send(ROOT+"/admin/access","city-admin")[1]["permissions"]==["student_read"]
    assert status(send,"revoke",3)[1]=={"status":"revoked","revision":4}
    assert send(ROOT+"/admin/students","city-admin")[0]==403
    assert team(f"select count(*) from auth.users where id='{uid}'")=="1"
    assert send(ROOT_ROUTE+MERANTI+"/admin/access","city-admin")[0]==200
    # Simulate a revoked membership left with grants from before this migration.
    team(f"insert into pilot_private.knowledge_permissions values ('{CITY}','{uid}','student_read')")
    reinvite=send_invite(send,CITY_ADMIN["email"])[1]
    assert accept(send,"city-admin",reinvite["local_delivery_code"])[0]==200
    assert send(ROOT+"/admin/access","city-admin")[1]["permissions"]==[]


def test_mandatory_team_audit_rolls_back_on_failure_and_cannot_be_edited(client, team, invitee):
    send, _ = client
    _,email = invitee()
    assert team(claims(CITY_OWNER,"delete from pilot_private.knowledge_audit"),check=False).returncode
    assert team(claims(CITY_OWNER,f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','audit_read')"),
                check=False).returncode
    team("""alter table pilot_private.knowledge_audit add constraint forced_team_audit_failure
            check(action not in ('team_invitation_issued','team_permissions_changed','team_member_suspended')) not valid""")
    try:
        commands = [
            f"select public.pilot_team_invite('{CITY}','{email}')",
            f"select public.pilot_team_permissions('{CITY}','{CITY_ADMIN['id']}',0,array['audit_read'])",
            f"select public.pilot_team_member_action('{CITY}','{CITY_ADMIN['id']}',0,'suspend')",
        ]
        for sql in commands:
            rejected = team(claims(CITY_OWNER,sql),check=False)
            assert rejected.returncode and "forced_team_audit_failure" in rejected.stderr
        assert team("select count(*) from public.pilot_invitations")=="0"
        assert send(ROOT+"/admin/access","city-admin")[1]["permissions"]==[]
        assert team(f"select status||'|'||team_revision from public.pilot_memberships "
                    f"where (university_id,user_id)=('{CITY}','{CITY_ADMIN['id']}')")=="active|0"
    finally:
        team("alter table pilot_private.knowledge_audit drop constraint forced_team_audit_failure")
