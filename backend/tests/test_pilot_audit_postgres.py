"""Tenant access, audit privacy and transaction semantics against PostgreSQL 17."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from time import monotonic, sleep
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, MERANTI, MERANTI_ADMIN, ROOT_ROUTE,
    chat, claims, client, db, db_cluster, literal,
)


def grant_owners(db):
    db(f"""insert into pilot_private.dashboard_access values
        ('{CITY}','{CITY_OWNER['id']}','owner'),('{MERANTI}','{MERANTI_ADMIN['id']}','owner')""")


def audit(send, account="city-owner", tenant=CITY, item=None, **filters):
    suffix = ("/" + item) if item else ""
    query = "?" + urlencode(filters) if filters else ""
    return send(ROOT_ROUTE + tenant + "/admin/audit" + suffix + query, account)


def edit(send, **values):
    return send(ROOT_ROUTE + CITY + "/admin/knowledge", "city-owner", {
        "kind": "instruction", "title": "Private synthetic title", "body": "Private synthetic body", **values,
    })


def log(db, tenant=CITY, *, action="submit", moment="2026-11-22T00:00:00+00:00", resource=None, extra="{}"):
    return db(f"""insert into pilot_private.knowledge_audit
        (university_id,document_id,actor_id,action,occurred_at,detail)
        values ('{tenant}','{resource or uuid4()}','{CITY_ADMIN['id']}',{literal(action)},{literal(moment)},{literal(extra)})
        returning 'knowledge-'||id""")


def test_backend_and_database_authorization_and_revocation(client, db):
    send, _ = client
    grant_owners(db)
    record = log(db)
    meranti_record = log(db, MERANTI)
    for identity in ("city-admin", "city", "guest", "operator", "meranti-admin"):
        assert audit(send, identity)[0] == 403 and audit(send, identity, item=record)[0] == 403
    assert audit(send, None)[0] == 401
    assert audit(send, "city-owner", item=record)[0] == 200
    assert audit(send, "city-owner", item=meranti_record)[0] == 404
    assert audit(send, "meranti-admin", MERANTI, record)[0] == 404
    assert audit(send, "meranti-admin", MERANTI, meranti_record)[0] == 200
    sql = f"select public.pilot_audit_list('{CITY}','{{}}',10,null)"
    detail_sql = f"select public.pilot_audit_record('{CITY}','knowledge',{record.split('-')[1]})"
    for role in ("anon", "service_role"):
        for call in (sql, detail_sql):
            assert "permission denied" in db(f"set role {role}; " + call, check=False).stderr
    for call in (sql, detail_sql):
        assert json.loads(db(claims(CITY_ADMIN, call))) == {"error": "forbidden"}
    db(f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','audit_read')")
    assert audit(send, "city-admin")[0] == 200
    assert audit(send, "city-admin", item=record)[0] == 200
    db("delete from pilot_private.knowledge_permissions where permission='audit_read'")
    assert audit(send, "city-admin")[0] == 403
    assert audit(send, "city-admin", item=record)[0] == 403


def test_history_filters_original_ids_and_private_values(client, db):
    send, _ = client
    grant_owners(db)
    resource = str(uuid4())
    db(f"""insert into public.pilot_events(university_id,id,title,venue,description,starts_at)
        values ('{CITY}','{resource}','Synthetic event','Hall','private event body',now());
        insert into public.pilot_event_audit(university_id,event_id,actor_id,action,occurred_at)
        values ('{CITY}','{resource}','{CITY_OWNER['id']}','created','2026-11-21 16:00+00');""")
    event_id = db("select id from public.pilot_event_audit")
    # An overlapping legacy identity, with unavailable historical role metadata.
    db(f"""alter table pilot_private.knowledge_audit disable trigger capture_audit_actor;
        insert into pilot_private.knowledge_audit(id,university_id,document_id,actor_id,action,occurred_at,detail)
        overriding system value values ({event_id},'{CITY}','{resource}','{CITY_ADMIN['id']}','return',
        '2026-11-21 16:00+00','{{"reason":"password-private","conflicts":["student@example.invalid"],"token":"secret"}}');
        alter table pilot_private.knowledge_audit enable trigger capture_audit_actor;""")
    db(f"select setval('pilot_private.knowledge_audit_id_seq', greatest(last_value,{event_id}), true) "
       "from pilot_private.knowledge_audit_id_seq")
    log(db, action="branding_save", moment="2026-11-21T15:59:59+00:00")
    log(db, action="student_invitation_accepted", extra='{"student":"ignored","token":"not-visible"}')
    db(f"update public.pilot_memberships set status='suspended' where user_id='{CITY_ADMIN['id']}'")
    status, result, headers = audit(send, q=resource, **{"from": "2026-11-22", "to": "2026-11-22"})
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert [row["id"] for row in result["items"]] == ["knowledge-" + event_id, "event-" + event_id]
    assert result["timezone"] == "Asia/Kuala_Lumpur"
    legacy = audit(send, item="knowledge-" + event_id)[1]
    assert legacy["original_id"] == event_id and legacy["resource_id"] == resource
    assert legacy["actor_id"] == CITY_ADMIN["id"] and legacy["actor_role"] is None
    assert legacy["details"] == {"reason": "Reason recorded"}
    assert legacy["occurred_at"] == "2026-11-21T16:00:00+00:00"
    event = audit(send, item="event-" + event_id)[1]
    assert event["actor_id"] == CITY_OWNER["id"] and event["actor_role"] == "university_owner"
    assert event["details"] == {}
    assert audit(send, actor=CITY_ADMIN["id"], action="return", category="Knowledge Base")[1]["items"][0]["id"] == legacy["id"]
    assert audit(send, action="student_invitation_accepted")[1]["items"][0]["actor_id"] is None
    for secret in ("password-private", "student@example.invalid", "private event body", "secret"):
        assert audit(send, q=secret)[1]["items"] == []
        assert secret not in json.dumps(legacy)
    for filters in ({"limit": 51}, {"to": "2026-02-30"}, {"actor": "nope"}, {"from": "2026-11-23", "to": "2026-11-22"}):
        assert audit(send, **filters)[0] == 400


def test_legacy_event_retains_recorded_actor_when_auth_foreign_key_is_cleared(client, db):
    send, _ = client
    grant_owners(db)
    actor, event = str(uuid4()), str(uuid4())
    db(f"""insert into auth.users(id,email) values ('{actor}','departed@city.invalid');
        insert into public.pilot_events(university_id,id,title,venue,description,starts_at)
        values ('{CITY}','{event}','Synthetic event','Hall','',now());
        alter table public.pilot_event_audit disable trigger capture_audit_actor;
        insert into public.pilot_event_audit(university_id,event_id,actor_id,action)
        values ('{CITY}','{event}','{actor}','created');
        alter table public.pilot_event_audit enable trigger capture_audit_actor;
        delete from auth.users where id='{actor}';""")
    item = audit(send)[1]["items"][0]
    assert audit(send, item=item["id"])[1]["actor_id"] == actor
    assert audit(send, item=item["id"])[1]["actor_role"] is None
    assert db("select actor_id is null from public.pilot_event_audit") == "t"


def test_pagination_excludes_appends_and_records_uncommitted_at_first_page(client, db):
    send, _ = client
    grant_owners(db)
    older = log(db, moment="2026-11-21T00:00:00+00:00")
    latest = log(db, moment="2026-11-23T00:00:00+00:00")
    marker = str(uuid4())
    with ThreadPoolExecutor(max_workers=1) as worker:
        waiting = worker.submit(db, f"""begin; insert into pilot_private.knowledge_audit
            (university_id,document_id,actor_id,action,occurred_at)
            values ('{CITY}','{marker}','{CITY_OWNER['id']}','return','2026-11-22T00:00:00+00:00')
            returning 'knowledge-'||id; select pg_sleep(4) /* audit_next_transaction */; commit""")
        deadline = monotonic() + 3
        while db("select count(*) from pg_stat_activity where pid<>pg_backend_pid() "
                 "and query like '%audit_next_transaction%' and wait_event='PgSleep'") == "0":
            assert monotonic() < deadline
            sleep(.03)
        status, first, _ = audit(send, limit=1)
        assert status == 200 and [row["id"] for row in first["items"]] == [latest]
        uncommitted = waiting.result()
    appended = log(db, moment="2026-11-21T12:00:00+00:00")
    status, second, _ = audit(send, limit=1, cursor=first["next_cursor"])
    assert status == 200 and [row["id"] for row in second["items"]] == [older]
    assert second["next_cursor"] is None
    assert audit(send, limit=1, cursor=first["page_cursor"])[1]["items"] == first["items"]
    assert len(audit(send)[1]["items"]) == 4 and uncommitted != appended
    token = first["next_cursor"]
    bad = ("B" if token[0] == "A" else "A") + token[1:]
    assert audit(send, cursor=bad)[0] == 400
    assert audit(send, cursor=token, q="review")[0] == 400
    assert audit(send, "meranti-admin", MERANTI, cursor=token)[0] == 400
    cursor = json.loads(db(claims(CITY_OWNER, f"select public.pilot_audit_list('{CITY}','{{}}',1,null)")))["next_cursor"]
    rejected = db(claims(MERANTI_ADMIN, f"""select public.pilot_audit_list(
        '{MERANTI}','{{}}',1,{literal(json.dumps(cursor))}::jsonb)"""))
    assert json.loads(rejected) == {"error": "audit_cursor_invalid"}



def test_commercial_audit_cursor_ignores_late_inserts_and_hides_private_fields(client, db):
    send,_=client
    grant_owners(db)
    marker=str(uuid4())
    older=log(db,moment="2026-11-21T00:00:00+00:00")
    def commercial(moment, tenant=CITY):
        return db(f"""insert into pilot_private.platform_audit(university_id,actor_id,action,reason,after_state,occurred_at)
        values ('{tenant}','{CITY_OWNER['id']}','subscription_created','Private commercial explanation',
        '{{"period_id":"{marker}","student_seats":3,"notes":"Private notes"}}','{moment}')
        returning 'platform-'||id""")
    latest=commercial("2026-11-23T00:00:00+00:00")
    first=audit(send,limit=1)[1]
    assert [row["id"] for row in first["items"]]==[latest]
    late=commercial("2026-11-22T00:00:00+00:00")
    foreign=commercial("2026-11-20T00:00:00+00:00",MERANTI)
    second=audit(send,limit=1,cursor=first["next_cursor"])[1]
    assert [row["id"] for row in second["items"]]==[older]
    assert second["next_cursor"] is None
    assert [row["id"] for row in audit(send,q=marker)[1]["items"]]==[latest,late]
    item=audit(send,item=latest)[1]
    assert item["actor_id"] is None and item["actor_role"]=="platform_owner"
    assert item["details"]=={"after":{"period_id":marker,"student_seats":3}}
    assert not audit(send,q="Private commercial")[1]["items"]
    assert audit(send,item=foreign)[0]==404
    assert audit(send,"meranti-admin",MERANTI,item=latest)[0]==404


def test_draft_mutations_and_missing_knowledge_action_record_once(client, db):
    send, _ = client
    grant_owners(db)
    path = ROOT_ROUTE + CITY + "/admin/knowledge"
    response = edit(send)
    assert response[0] == 201, response
    draft = response[1]["id"]
    assert send(path + "/" + draft + "/save", "city-owner", {
        "kind": "instruction", "revision": 1, "title": "Private revision", "body": "Private new body",
    })[0] == 200
    assert send(path + "/" + draft + "/delete", "city-owner", {"revision": 2, "confirm": True})[0] == 200
    rows = audit(send, category="Knowledge Base")[1]["items"]
    assert [row["action"] for row in rows] == ["knowledge_draft_deleted", "knowledge_draft_modified", "knowledge_draft_created"]
    assert all(row["draft_id"] == row["resource_id"] == draft for row in rows)
    details = audit(send, item=rows[1]["id"])[1]["details"]
    assert details["before"] == {"kind": "instruction", "revision": 1, "status": "draft"}
    assert details["after"]["revision"] == 2 and details["title_changed"] and details["body_changed"]
    assert "Private" not in json.dumps(details)
    assert chat(send, question="My private synthetic passport alpha zzqq")[1]["status"] == "missing_evidence"
    analytics = ROOT_ROUTE + CITY + "/admin/questions-analytics"
    request = send(analytics, "city-owner")[1]["attention"][0]["id"]
    with ThreadPoolExecutor(max_workers=2) as workers:
        first, replay = workers.map(
            lambda _: send(analytics + "/drafts", "city-owner", {"request_id": request}), range(2))
    assert first[0] == replay[0] == 200 and first[1] == replay[1]
    rows = audit(send, category="Questions Analytics")[1]["items"]
    assert len(rows) == 1 and rows[0]["draft_id"] == first[1]["id"]
    gap = audit(send, item=rows[0]["id"])[1]
    assert gap["details"]["reason"] == "Insufficient evidence" and request not in json.dumps(gap)


def test_csv_batch_summary_counts_and_hides_source_rows(client, db):
    send, _ = client
    grant_owners(db)
    students = ROOT_ROUTE + CITY + "/admin/students"
    settings = {"individual": True, "bulk": True, "domain": False, "automatic": False}
    assert send(students + "/settings", "city-owner", {"settings": settings, "domains": []})[0] == 200
    csv = "email\nunique@example.invalid\nunique@example.invalid\nbad-address"
    batch = str(uuid4())
    bulk = students + "/invitations/bulk"
    assert send(bulk, "city-owner", {"csv": csv, "confirm": False, "batch": None})[0] == 200
    assert audit(send, action="student_invitation_batch_imported")[1]["items"] == []
    for _ in range(2):
        assert send(bulk, "city-owner", {"csv": csv, "confirm": True, "batch": batch})[0] == 200
    rows = audit(send, action="student_invitation_batch_imported")[1]["items"]
    assert len(rows) == 1 and rows[0]["resource_id"] == batch
    result = audit(send, item=rows[0]["id"])[1]
    assert result["details"] == {"total_rows": 3, "successful_invitations": 1,
                                 "skipped_duplicates": 1, "rejected_rows": 1}
    assert len(audit(send, action="student_invitation_issued")[1]["items"]) == 1
    assert "example.invalid" not in json.dumps(result) and "bad-address" not in json.dumps(result)


def test_publication_timing_preserves_effective_dates(client, db):
    send, _ = client
    grant_owners(db)
    doc = str(uuid4())
    db(f"""insert into public.pilot_source_versions
        (university_id,document_id,version,bundle_sha256,published_at,effective_at)
        values ('{CITY}','{doc}',1,repeat('a',64),'2026-11-21T00:00:00+00:00','2026-11-24T00:00:00+00:00')""")
    originals = {}
    for action, timestamp in (("publish", "2026-11-24T00:00:00+00:00"), ("replace", "2026-11-21T00:00:00+00:00")):
        version = 1 if action == "publish" else 2
        if version == 2:
            db(f"""insert into public.pilot_source_versions
                (university_id,document_id,version,bundle_sha256,published_at,effective_at)
                values ('{CITY}','{doc}',2,repeat('a',64),'{timestamp}','{timestamp}')""")
        originals[action] = db(f"""insert into pilot_private.knowledge_audit
            (university_id,document_id,version,action,actor_id,detail)
            values ('{CITY}','{doc}',{version},'{action}','{CITY_OWNER['id']}',
                jsonb_build_object('effective_at','{timestamp}'::timestamptz))
            returning 'knowledge-'||id""")
    scheduled = audit(send, item=originals["publish"])[1]
    immediate = audit(send, item=originals["replace"])[1]
    assert scheduled["action"] == "publish_scheduled"
    assert datetime.fromisoformat(scheduled["details"]["effective_at"]) == datetime.fromisoformat(
        "2026-11-24T00:00:00+00:00")
    assert immediate["action"] == "replace" and immediate["version"] == 2
    assert audit(send, action="publish_scheduled")[1]["items"][0]["id"] == scheduled["id"]


@pytest.mark.parametrize("statement", [
    "delete from pilot_private.knowledge_audit",
    "truncate public.pilot_event_audit",
    "delete from pilot_private.platform_audit",
    "update pilot_private.commercial_credit_events set units=1",
    "update public.pilot_event_audit set action='cancelled'",
    "alter table public.pilot_event_audit disable trigger capture_audit_actor",
    "select pilot_private.pilot_knowledge_delete(null,null,null)",
])
def test_owner_cannot_mutate_or_bypass_audit_at_database(db, statement):
    grant_owners(db)
    result = db(claims(CITY_OWNER, statement), check=False)
    assert result.returncode and ("permission denied" in result.stderr or "must be owner" in result.stderr)


def test_failed_audit_insert_rolls_back_draft_and_bulk_invitation(db):
    grant_owners(db)
    db(f"""insert into pilot_private.student_registration_settings(university_id,bulk) values ('{CITY}',true);
        alter table pilot_private.knowledge_audit add constraint synthetic_audit_fault
            check(action not in ('knowledge_draft_created','student_invitation_batch_imported')) not valid""")
    try:
        save = f"select public.pilot_knowledge_save('{CITY}',null,null,'instruction','Temporary','Body',null,null)"
        invite = f"""select public.pilot_student_invite_batch('{CITY}','["tmp@example.invalid"]','{uuid4()}',true)"""
        for statement in (save, invite):
            failure = db(claims(CITY_OWNER, statement), check=False)
            assert failure.returncode and "synthetic_audit_fault" in failure.stderr
        for table in ("pilot_private.knowledge_drafts", "public.pilot_invitations",
                      "pilot_private.student_invite_batches", "pilot_private.knowledge_audit"):
            assert db(f"select count(*) from {table}") == "0"
    finally:
        db("alter table pilot_private.knowledge_audit drop constraint synthetic_audit_fault")
