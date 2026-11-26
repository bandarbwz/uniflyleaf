"""Overview authorization and accounting over real disposable PostgreSQL."""

from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from test_pilot_knowledge_postgres import WORKER, draft
from test_pilot_knowledge_publication_postgres import publish, reviewed
from university_api.gemini_review import ProviderFailure, exact_mock
from test_pilot_tenant_postgres import (
    CITY, MERANTI, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, GUEST, LIBRARY, ROOT_ROUTE,
    chat, claims, client, db, db_cluster, literal,
)


def grant(db, identity, kind):
    db(f"insert into pilot_private.dashboard_access values ({literal(CITY)}, {literal(identity['id'])}, {literal(kind)})")


def overview(send, account="city-owner", tenant=CITY):
    return send(f"{ROOT_ROUTE}{tenant}/admin/overview", account)


def test_overview_identity_permission_and_tenant_checks(client, db):
    send, _ = client
    grant(db, CITY_OWNER, "owner")
    path = f"{ROOT_ROUTE}{CITY}/admin/overview"
    assert overview(send, None)[0] == 401
    assert overview(send, "invalid-session")[0] == 401
    for denied in ("city", "city-admin", "meranti-admin", "operator", "guest"):
        assert overview(send, denied)[0] == 403
    assert overview(send, tenant=MERANTI)[0] == 403
    status, owner, headers = overview(send)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    grant(db, CITY_ADMIN, "overview_read")
    limited = overview(send, "city-admin")[1]
    assert {key: value for key, value in owner.items() if key not in {"knowledge_status", "recent_activity"}} == limited
    assert owner["recent_activity"] == []
    assert send(path, "city", {"role": "owner"})[0] == 400
    assert send(path + "?role=owner", "city")[0] == 404

    rpc = f"select public.pilot_admin_overview('{CITY}') ->> 'error'"
    assert db(claims(CITY_STUDENT, rpc)) == "forbidden"
    for role in ("anon", "service_role"):
        result = db(f"set role {role}; {rpc}", check=False)
        assert result.returncode != 0 and "permission denied" in result.stderr
    result = db(claims(CITY_ADMIN, "update pilot_private.dashboard_access set access_kind='owner'"), check=False)
    assert result.returncode != 0 and "permission denied" in result.stderr
    db(f"delete from pilot_private.dashboard_access where user_id='{CITY_ADMIN['id']}'")
    assert overview(send, "city-admin")[0] == 403
    db(f"update public.pilot_memberships set status='revoked',revoked_at=now() where user_id='{CITY_OWNER['id']}'")
    assert overview(send)[0] == 403
    assert db(claims(CITY_OWNER, rpc)) == "forbidden"


def test_overview_counts_real_outcomes_with_zero_days_and_excludes_technical_failures(client, db):
    send, server = client
    grant(db, CITY_OWNER, "owner")
    db(f"delete from public.pilot_memberships where user_id='{GUEST['id']}'")
    status, empty, _ = overview(send)
    assert status == 200
    assert empty["credit_balance"] is None and empty["active_students"] == 1
    assert empty["answered"] == empty["unanswered"] == 0
    assert len(empty["activity"]) == 7
    assert all(day["answered"] == day["unanswered"] == 0 for day in empty["activity"])

    key = str(uuid4())
    assert chat(send, key=key, question=LIBRARY)[1]["status"] == "answered"
    assert chat(send, key=key, question=LIBRARY)[1]["status"] == "answered"
    assert chat(send, question="How many moons does Neptune have?")[1]["status"] == "missing_evidence"
    assert chat(send, MERANTI, "meranti", question=LIBRARY)[1]["status"] == "answered"
    server.pilot_providers = lambda _: {"source_ids": []}, exact_mock
    assert chat(send, question=LIBRARY)[1]["status"] == "unverified"

    def offline(_):
        raise ProviderFailure("provider_timeout")

    server.pilot_providers = offline, exact_mock
    assert chat(send, question=LIBRARY)[0] == 504
    status, populated, _ = overview(send)
    assert status == 200 and populated["active_students"] == 1
    assert populated["answered"] == populated["unanswered"] == 1
    today = db("select pilot_private.usage_day(statement_timestamp())")
    assert populated["activity"][-1] == {"day": today, "answered": 1, "unanswered": 1}
    assert populated["outcomes"] == {"answered": 1, "insufficient_evidence": 1,
                                     "verification_failed": 1, "technical_failure": 1}
    assert sum(populated["outcomes"].values()) == populated["received"]
    assert populated["commercial_seats"]["student"]["occupied"] == populated["active_students"]
    assert populated["commercial_seats"]["student"]["contracted"] is None
    assert sum(populated["knowledge_status"].values()) == 0  # fixture corpus is not a governed upload

    db(f"update public.pilot_memberships set expires_at=now() where user_id='{CITY_STUDENT['id']}'")
    db(f"update pilot_private.inference_requests set usage_day=usage_day-7 where university_id='{CITY}' and answer_credit")
    _, aged, _ = overview(send)
    assert aged["active_students"] == aged["answered"] == 0 and aged["unanswered"] == 1


def test_overview_topics_require_analytics_permission_and_casual_messages_are_not_gaps(client, db):
    send, _ = client
    grant(db, CITY_OWNER, "owner")
    grant(db, CITY_ADMIN, "overview_read")
    assert chat(send, question=LIBRARY)[1]["status"] == "answered"
    assert chat(send, question="Tell me a joke")[0] == 200
    owner = overview(send)[1]
    assert owner["received"] == 2 and owner["unanswered"] == 0
    assert owner["topics"] == [{"id": "Campus services", "label": "Campus services", "count": 1}]
    assert overview(send,"city-admin")[1]["topics"] == []
    db(f"insert into pilot_private.analytics_permissions values ('{CITY}', '{CITY_ADMIN['id']}', 'analytics_read')")
    assert overview(send,"city-admin")[1]["topics"] == owner["topics"]


def test_governed_knowledge_and_recent_admin_activity_enforce_distinct_permissions(client, db, monkeypatch):
    send, _ = client
    grant(db, CITY_OWNER, "owner")
    grant(db, CITY_ADMIN, "overview_read")
    db("insert into pilot_private.knowledge_upload_config (worker_digest) "
       f"values (sha256(convert_to('{WORKER}', 'UTF8')))")
    monkeypatch.setenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", WORKER)
    secret_title = "Restricted synthetic permit manual"
    other_title = "Other university synthetic secret"
    db(f"insert into pilot_private.knowledge_drafts(university_id,kind,title) "
       f"values ('{MERANTI}','instruction',{literal(other_title)})")
    assert draft(send, secret_title, text="Private synthetic text.")[0] == 201
    active = reviewed(send, "Synthetic bicycle rule", text="Bicycle storage is on level three.")
    status, result, _ = publish(send, active)
    assert status == 200 and result["status"] == "published", result
    scheduled = reviewed(send, "Synthetic locker reminder", text="Badge collection is outside the main gate.")
    future = (datetime.now(ZoneInfo("Asia/Kuala_Lumpur")) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    status, result, _ = publish(send, scheduled, effective=future)
    assert status == 200 and result["status"] == "published", result

    owner = overview(send)[1]
    assert owner["knowledge_status"] == {"drafts": 1, "in_review": 0, "approved": 0, "published": 1,
                                         "scheduled": 1, "withdrawn": 0, "expired": 0, "superseded": 0}
    assert len(owner["recent_activity"]) == 5
    assert owner["recent_activity"][0]["label"] == "Publication scheduled"
    assert all(set(row) == {"category", "label", "at"} for row in owner["recent_activity"])
    assert secret_title not in str(owner) and other_title not in str(owner)
    assert "Private synthetic text" not in str(owner)
    limited = overview(send, "city-admin")[1]
    assert "knowledge_status" not in limited and "recent_activity" not in limited
    db(f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','knowledge_read')")
    reader = overview(send, "city-admin")[1]
    assert reader["knowledge_status"] == owner["knowledge_status"] and "recent_activity" not in reader
    db(f"delete from pilot_private.knowledge_permissions where university_id='{CITY}' and user_id='{CITY_ADMIN['id']}'")
    db(f"insert into pilot_private.knowledge_permissions values ('{CITY}','{CITY_ADMIN['id']}','audit_read')")
    auditor = overview(send, "city-admin")[1]
    assert "knowledge_status" not in auditor and auditor["recent_activity"] == owner["recent_activity"]
    assert overview(send, "meranti-admin")[0] == 403
