"""Phase 3 through real PostgreSQL and loopback HTTP with synthetic identities."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier, Event
import time
from uuid import uuid4

import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_OWNER, CITY_STUDENT, LIBRARY, MERANTI, MERANTI_STUDENT, QUESTION, ROOT_ROUTE, WORKER,
    chat, claims, client, db, db_cluster, sql_response,
)
from university_api.gemini_review import ProviderFailure, exact_mock
from university_api.pilot_usage import PilotUsage, UsageError
from university_api.tenant_corpus import fixture_bundle

OPERATOR_PATH = "/api/pilot/operator/usage"


@pytest.fixture(autouse=True)
def configured(db):
    db("update pilot_private.inference_control set student_daily=1,platform_daily=10,platform_rolling=300,"
       "active_limit=1,waiting_limit=1,starts_per_minute=2,queue_seconds=8,lease_seconds=90;"
       "update pilot_private.inference_provider_limits set daily_requests=10,daily_tokens=163840")


def get_usage(send, tenant=CITY, account="city", admin=False):
    return send(ROOT_ROUTE + tenant + ("/admin/usage" if admin else "/usage"), account)


def worker(db, action, identity=CITY_STUDENT, university=CITY, **values):
    return sql_response(db, identity, "POST", "/rest/v1/rpc/pilot_usage_" + action,
                        {"json": {"p_university": university, "p_worker": WORKER, **values}})


def reserve(db, identity=CITY_STUDENT, university=CITY, key=None, content=None):
    return worker(db, "reserve", identity, university,
                  p_key=key or str(uuid4()), p_fingerprint=content or "a"*64)


def dispatch(db, reservation, provider="groq", *, source=None, tokens=2000):
    return worker(db, "dispatch", p_id=reservation, p_provider=provider,
                  p_evidence=[source or fixture_bundle(CITY).chunks[0].id], p_tokens=tokens)


def test_demo_quota_idempotency_shared_limits_admin_and_operator(client, db):
    send, _ = client
    db(f"insert into pilot_private.inference_university_limits values ('{CITY}',1,300); "
       f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner')")
    initial = get_usage(send)[1]
    assert initial["remaining"] == initial["daily_allowance"] == 1
    key = str(uuid4())
    status, answer, _ = chat(send, key=key, question=LIBRARY)
    assert status == 200 and answer["status"] == "answered" and "North Hall" in answer["text"]
    assert get_usage(send)[1]["remaining"] == 0
    assert chat(send, key=key, question=LIBRARY)[1] == answer
    assert chat(send, key=key, question=QUESTION)[0] == 409
    status, denial, headers = chat(send, question=LIBRARY)
    assert (status, denial["code"]) == (429, "student_quota") and int(headers["Retry-After"]) > 0
    assert get_usage(send, CITY, "city-admin")[1]["remaining"] == 1
    assert chat(send, CITY, "city-admin", question=LIBRARY)[1]["code"] == "university_quota"
    assert get_usage(send, MERANTI, "meranti")[1]["remaining"] == 1
    assert chat(send, MERANTI, "meranti", question=LIBRARY)[0] == 200
    assert get_usage(send, CITY, "city-owner", admin=True)[1]["daily_attempts"] == 1
    assert get_usage(send, CITY, "city-admin", admin=True)[0] == 403
    assert get_usage(send, MERANTI, "city-admin", admin=True)[0] == 403
    status, global_usage, _ = send(OPERATOR_PATH, "operator")
    assert status == 200 and global_usage["daily_attempts"] == 2
    assert global_usage["providers"]["groq"]["requests"] == 2
    assert send(OPERATOR_PATH, "operator", {"enabled": False})[1]["enabled"] is False
    assert chat(send, key=key, question=LIBRARY)[1] == answer
    print("City: one grounded answer, zero remaining; second request rejected; replay free.")
    print("Meranti: independent allowance. City admin sees City only. Operator paused generation.")


def test_actual_postgres_concurrent_reservation_cannot_overbook_student(db):
    barrier = Barrier(2)

    def compete(_):
        barrier.wait(timeout=5)
        return reserve(db)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(compete, range(2)))
    assert sorted(result.get("error", result.get("state")) for result in results) == ["active", "student_quota"]
    assert db("select count(*) from pilot_private.inference_requests") == "1"
    print("PostgreSQL concurrent admissions: one reservation, one 429 student quota.")


def test_two_identical_http_requests_in_flight_start_one_provider(client, db):
    send, server = client
    entered, release = Event(), Event()
    key = str(uuid4())

    def hold(payload):
        entered.set()
        assert release.wait(timeout=10)
        return exact_mock(payload)

    server.pilot_providers = hold, exact_mock
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(chat, send, key=key, question=LIBRARY)
        try:
            assert entered.wait(timeout=15)
            assert chat(send, key=key, question=LIBRARY)[1]["code"] == "in_progress"
            assert chat(send, key=key, question=QUESTION)[1]["code"] == "idempotency_conflict"
            assert chat(send, question=LIBRARY)[1]["code"] == "student_quota"
        finally:
            release.set()
        answer = first.result(timeout=15)[1]
    assert chat(send, key=key, question=LIBRARY)[1] == answer
    assert db("select count(*) from pilot_private.inference_dispatches") == "1"
    assert db("select count(*) from pilot_private.inference_requests where answer_credit") == "1"
    assert db("select count(*) from public.pilot_turns") == "1"


def test_kuala_lumpur_daily_boundary_resets_student_credit(client, db):
    send, _ = client
    assert db("select pilot_private.usage_day(timestamptz '2026-11-22 15:59:59+00')") == "2026-11-22"
    assert db("select pilot_private.usage_day(timestamptz '2026-11-22 16:00:00+00')") == "2026-11-23"
    assert db("select extract(epoch from pilot_private.usage_reset(date '2026-11-22'))::bigint") == str(
        int(datetime.fromisoformat("2026-11-22T16:00:00+00:00").timestamp())
    )
    assert chat(send, question=LIBRARY)[0] == 200
    db("update pilot_private.inference_requests set usage_day=usage_day-1,admitted_at=admitted_at-interval '24 hours';"
       "update pilot_private.inference_dispatches set started_at=started_at-interval '24 hours'")
    next_day = get_usage(send)[1]
    assert next_day["remaining"] == 1
    reset = datetime.fromisoformat(next_day["next_reset"])
    assert timedelta(0) < reset - datetime.now(reset.tzinfo) <= timedelta(days=1)
    assert chat(send, question=LIBRARY)[0] == 200


@pytest.mark.parametrize("scope,window", [("university","daily"),("university","rolling"),
                                          ("platform","daily"),("platform","rolling")])
def test_admitted_attempt_windows_block_even_abstentions(client, db, scope, window):
    send, _ = client
    if scope == "university":
        caps = "1,300" if window == "daily" else "10,1"
        db(f"insert into pilot_private.inference_university_limits values ('{CITY}',{caps})")
    else:
        column = "platform_daily" if window == "daily" else "platform_rolling"
        db(f"update pilot_private.inference_control set {column}=1")
    assert chat(send, question="What scholarship can I claim?")[1]["status"] == "missing_evidence"
    assert get_usage(send)[1]["remaining"] == 1
    if window == "rolling":
        db("update pilot_private.inference_requests set usage_day=usage_day-1,admitted_at=admitted_at-interval '24 hours'")
    code = scope + ("_quota" if window == "daily" else "_rolling_quota")
    status, result, headers = chat(send, question=LIBRARY)
    assert status == 429 and result["code"] == code and headers["Retry-After"].isdigit()
    if scope == "university":
        assert chat(send, MERANTI, "meranti", question=LIBRARY)[0] == 200
    if window == "rolling":
        db("update pilot_private.inference_requests set usage_day=usage_day-40,admitted_at=admitted_at-interval '35 days'")
        assert chat(send, question=LIBRARY)[0] == 200


@pytest.mark.parametrize("provider", ["groq","gemini"])
@pytest.mark.parametrize("budget_type", ["tokens","requests"])
def test_provider_budget_exhaustion_blocks_before_any_inference(client, db, provider, budget_type):
    send, server = client
    calls = []
    server.pilot_providers = calls.append, calls.append
    limit = "daily_tokens=16383" if budget_type == "tokens" else "daily_requests=0"
    db(f"update pilot_private.inference_provider_limits set {limit} where provider='{provider}'")
    result, denied, headers = chat(send)
    assert result == 429 and denied["code"] == provider+"_budget" and headers["Retry-After"].isdigit()
    assert not calls
    assert db("select count(*) from pilot_private.inference_requests") == "0"


def test_provider_capacity_reserved_and_measured_separately(client, db):
    send, server = client
    reservations = []

    class Provider:
        def __init__(self, used):
            self.last_usage = used

        def __call__(self, payload):
            reservations.append(send(OPERATOR_PATH, "operator")[1]["providers"])
            return exact_mock(payload)

    server.pilot_providers = Provider(321), Provider(177)
    assert chat(send)[0] == 200
    assert reservations[0]["groq"]["tokens"] >= 2048
    assert reservations[0]["gemini"]["tokens"] == 16384
    assert reservations[1]["groq"]["tokens"] == 321
    assert reservations[1]["gemini"]["tokens"] >= 2048
    providers = send(OPERATOR_PATH, "operator")[1]["providers"]
    assert providers["groq"]["tokens"] == 321 and providers["gemini"]["tokens"] == 177
    assert db("select count(*) from pilot_private.inference_requests where answer_credit") == "1"


@pytest.mark.parametrize("stage", ["groq","gemini"])
def test_ambiguous_timeout_keeps_provider_estimate_and_refunds_student(client, db, stage):
    send, server = client
    key = str(uuid4())

    def timeout(_):
        raise ProviderFailure("provider_timeout")

    server.pilot_providers = (timeout, exact_mock) if stage == "groq" else (exact_mock, timeout)
    status, result, _ = chat(send, key=key)
    assert (status, result["code"]) == ((504, "provider_timeout") if stage == "groq"
                                      else (503, "required_review_unavailable"))
    assert get_usage(send)[1]["remaining"] == 1
    assert chat(send, key=key)[1] == result
    assert db("select count(*) from pilot_private.inference_requests") == "1"
    assert db("select count(*) from public.pilot_turns") == "0"
    assert db(f"select coalesce(measured_tokens,reserved_tokens)>0 and measured_tokens is null "
              f"from pilot_private.inference_dispatches where provider='{stage}'") == "t"
    operator = send(OPERATOR_PATH, "operator")[1]
    assert operator["daily_attempts"] == 1 and operator["providers"][stage]["requests"] == 1


def test_crash_before_dispatch_and_expiry_refund_credit_only(client, db):
    send, _ = client
    key = str(uuid4())
    abandoned = reserve(db, key=key)["id"]
    assert get_usage(send)[1]["remaining"] == 0
    db(f"update pilot_private.inference_requests set expires_at=clock_timestamp()-interval '1 second' where id='{abandoned}'")
    assert get_usage(send)[1]["remaining"] == 1
    assert dispatch(db, abandoned) == {"error": "reservation_expired"}
    assert reserve(db, key=key) == {"error": "reservation_expired"}
    assert chat(send, question=LIBRARY)[0] == 200
    assert db("select count(*) from pilot_private.inference_requests") == "2"


def test_crash_after_dispatch_retains_estimate_and_rejects_duplicate_dispatch(db):
    abandoned = reserve(db)["id"]
    assert dispatch(db, abandoned)["state"] == "dispatched"
    assert dispatch(db, abandoned) == {"error": "dispatch_conflict"}
    db(f"update pilot_private.inference_requests set expires_at=clock_timestamp()-interval '1 second' where id='{abandoned}'")
    assert reserve(db)["state"] == "active"
    assert db("select coalesce(measured_tokens,reserved_tokens) from pilot_private.inference_dispatches") == "2000"


def test_verified_measured_usage_and_settlement_each_record_once(db):
    reservation = reserve(db)["id"]
    source = fixture_bundle(CITY).chunks[0].id
    assert dispatch(db, reservation)["state"] == "dispatched"
    assert worker(db, "provider_result", p_id=reservation, p_provider="groq", p_actual=320) == {"recorded": True}
    assert worker(db, "provider_result", p_id=reservation, p_provider="groq", p_actual=1) == {"recorded": False}
    finish = {"p_id": reservation, "p_conversation": str(uuid4()), "p_expected": 0, "p_question": QUESTION,
              "p_language": "en", "p_status": "answered", "p_evidence": [source], "p_citations": [source], "p_review": "none"}
    assert worker(db, "finish", **{**finish, "p_expected": 1}) == {"error": "conversation_changed"}
    assert db("select count(*) from pilot_private.inference_requests where answer_credit") == "0"
    assert db("select count(*) from public.pilot_turns") == "0"
    assert worker(db, "finish", **finish) == {"revision": 1}
    assert worker(db, "finish", **finish) == {"error": "reservation_expired"}
    assert worker(db, "fail", p_id=reservation, p_code="provider_timeout") == {"released": False}
    assert db("select measured_tokens from pilot_private.inference_dispatches") == "320"
    assert db("select count(*) from public.pilot_turns") == "1"
    assert db("select count(*) from pilot_private.inference_requests where answer_credit") == "1"


def test_generation_kill_switch_stops_in_flight_settlement(client, db):
    send, server = client

    def kill(payload):
        assert send(OPERATOR_PATH, "operator", {"enabled": False})[1]["enabled"] is False
        return exact_mock(payload)

    key = str(uuid4())
    server.pilot_providers = kill, exact_mock
    assert chat(send, key=key, question=LIBRARY)[1]["code"] == "inference_disabled"
    assert chat(send, question=LIBRARY)[1]["code"] == "inference_disabled"
    assert get_usage(send)[1]["remaining"] == 1
    assert db("select count(*) from public.pilot_turns") == "0"
    assert db("select count(*) from pilot_private.inference_dispatches") == "1"


def test_one_active_one_bounded_waiter_and_third_rejected(client, db):
    send, server = client
    entered, release = Event(), Event()
    sent = []

    def hold_first(payload):
        sent.append(payload["evidence"][0]["source_id"])
        if len(sent) == 1:
            entered.set()
            assert release.wait(10)
        return exact_mock(payload)

    server.pilot_providers = hold_first, exact_mock
    with ThreadPoolExecutor(2) as pool:
        active = pool.submit(chat, send, question=LIBRARY)
        try:
            assert entered.wait(15)
            queued = pool.submit(chat, send, MERANTI, "meranti", question=LIBRARY)
            timeout = time.monotonic() + 5
            while time.monotonic() < timeout:
                if db("select count(*) from pilot_private.inference_requests where state='queued'") == "1":
                    break
                time.sleep(0.04)
            else:
                pytest.fail("Second native PostgreSQL transaction did not occupy the waiting slot")
            assert len(sent) == 1
            status, result, headers = chat(send, CITY, "city-admin", question=LIBRARY)
            assert status == 503 and result["code"] == "capacity_busy" and headers["Retry-After"] == "1"
        finally:
            release.set()
        assert active.result(timeout=15)[0] == queued.result(timeout=15)[0] == 200
    assert len(sent) == 2 and sent[0] != sent[1]


def test_expired_waiter_cannot_enter_inference(db):
    reservation = reserve(db)["id"]
    waiting = reserve(db, MERANTI_STUDENT, MERANTI)
    assert waiting["state"] == "queued"
    db(f"update pilot_private.inference_requests set expires_at=clock_timestamp()-interval '1 second' where id='{waiting['id']}'")
    assert worker(db, "fail", p_id=reservation, p_code="provider_timeout") == {"released": True}
    assert worker(db, "dispatch", MERANTI_STUDENT, MERANTI, p_id=waiting["id"], p_provider=None,
                  p_evidence=[], p_tokens=None) == {"error": "reservation_expired"}


def test_provider_dispatch_starts_share_rolling_minute_limit(client, db):
    send, _ = client
    assert chat(send)[0] == 200
    assert db("select count(*) from pilot_private.inference_dispatches") == "2"
    status, limited, headers = chat(send, MERANTI, "meranti", question=LIBRARY)
    assert status == 429 and limited["code"] == "dispatch_rate" and 1 <= int(headers["Retry-After"]) <= 60
    db("update pilot_private.inference_dispatches set started_at=clock_timestamp()-interval '61 seconds'")
    assert chat(send, MERANTI, "meranti", question=LIBRARY)[0] == 200


@pytest.mark.parametrize("revocation",["membership","source"])
def test_replayed_answer_rejects_lost_authorization(client, db, revocation):
    send, _ = client
    key = str(uuid4())
    assert chat(send, key=key)[0] == 200
    if revocation == "membership":
        db(f"update public.pilot_memberships set status='revoked',revoked_at=clock_timestamp() "
           f"where university_id='{CITY}' and user_id='{CITY_STUDENT['id']}'")
    else:
        db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
    status, result, _ = chat(send, key=key)
    assert status == (403 if revocation == "membership" else 409)
    assert result["sources"] == [] and "text" not in result
    assert db("select count(*) from pilot_private.inference_requests where answer_credit") == "1"


@pytest.mark.parametrize("revocation",["membership","source"])
def test_revocation_during_inference_releases_student_credit(client, db, revocation):
    send, server = client

    def revoke(payload):
        if revocation == "membership":
            db(f"update public.pilot_memberships set status='revoked',revoked_at=clock_timestamp() "
               f"where university_id='{CITY}' and user_id='{CITY_STUDENT['id']}'")
        else:
            db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
        return exact_mock(payload)

    server.pilot_providers = revoke, exact_mock
    status, result, _ = chat(send)
    assert status == (403 if revocation == "membership" else 409)
    assert result["sources"] == []
    assert db("select count(*) from public.pilot_turns") == "0"
    assert db("select count(*) from pilot_private.inference_requests where state='failed' and not answer_credit") == "1"
    assert db("select count(*) from pilot_private.inference_dispatches") == "1"


def test_worker_secret_and_source_fence_are_database_enforced(db):
    args = f"'{CITY}','{'x'*40}','{uuid4()}','{'e'*64}'"
    forged = db(claims(CITY_STUDENT, f"select public.pilot_usage_reserve({args})"), check=False)
    assert forged.returncode and "Server authorization required" in forged.stderr
    for role in ("anon","authenticated","service_role"):
        assert db(f"set role {role}; select * from pilot_private.inference_control", check=False).returncode
    reservation = reserve(db)["id"]
    assert dispatch(db, reservation, source=fixture_bundle(MERANTI).chunks[0].id) == {"error": "source_changed"}
    assert db("select count(*) from pilot_private.inference_dispatches") == "0"


def test_usage_api_role_scope_and_owner_request_does_not_raise_quota(client, db):
    send, _ = client
    db(f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner')")
    assert get_usage(send, CITY, None)[0] == 401
    assert get_usage(send, CITY, "guest")[0] == 403
    assert get_usage(send, CITY, "meranti")[0] == 403
    assert get_usage(send, CITY, "city", True)[0] == 403
    assert send(OPERATOR_PATH, "city-admin")[0] == 403
    assert send(OPERATOR_PATH, "city-admin", {"enabled": False})[0] == 403
    path = ROOT_ROUTE + CITY + "/admin/usage-limit-request"
    body = {"daily": 25, "rolling": 750}
    assert send(path, "city", body)[0] == 403
    assert send(path, "city-admin", body)[0] == 403
    assert send(path, "city-owner", body)[0] == 201
    assert send(path, "city-owner", body)[1]["code"] == "limit_request_pending"
    admin = get_usage(send, CITY, "city-owner", True)[1]
    assert admin["daily_limit"] == 10 and admin["limit_request_pending"] is True and "providers" not in admin
    operator = send(OPERATOR_PATH, "operator")[1]
    assert operator["enabled"] is True and operator["pending_limit_requests"][0]["daily"] == 25
    assert send(ROOT_ROUTE + CITY + "/chat", "city", {"question": QUESTION})[0] == 400


def test_rejected_request_still_binds_idempotency_key(client, db):
    send, _ = client
    key = str(uuid4())
    db("update pilot_private.inference_control set platform_daily=0")
    assert chat(send, key=key, question=LIBRARY)[1]["code"] == "platform_quota"
    assert chat(send, key=key, question=QUESTION)[1]["code"] == "idempotency_conflict"
    assert db("select count(*) from pilot_private.inference_requests") == "0"
    db("update pilot_private.inference_control set platform_daily=10")
    assert chat(send, key=key, question=LIBRARY)[0] == 200


def test_student_cannot_reuse_daily_credit_in_another_membership(client, db):
    send, _ = client
    db(f"insert into public.pilot_memberships(university_id,user_id,role) "
       f"values('{MERANTI}','{CITY_STUDENT['id']}','student')")
    assert chat(send, question=LIBRARY)[0] == 200
    assert get_usage(send, MERANTI, "city")[1]["remaining"] == 0
    assert chat(send, MERANTI, "city", question=LIBRARY)[1]["code"] == "student_quota"


def test_optional_review_exhaustion_keeps_independently_verified_answer(client, monkeypatch):
    send, _ = client
    assert chat(send, question=LIBRARY)[0] == 200
    monkeypatch.setenv("PILOT_REVIEW_SAMPLE_PERCENT", "100")
    status, reply, _ = chat(send, MERANTI, "meranti", question=LIBRARY)
    assert status == 200 and reply["status"] == "answered"
    assert reply["review"] == "optional_review_unavailable" and "South Hall" in reply["text"]


def test_settlement_response_lost_after_commit_can_be_replayed_once(client, db, monkeypatch):
    send, _ = client
    original = PilotUsage.call

    def lose_acknowledgement(self, action, **fields):
        result = original(self, action, **fields)
        if action == "finish":
            raise UsageError("inference_failed")
        return result

    monkeypatch.setattr(PilotUsage, "call", lose_acknowledgement)
    key = str(uuid4())
    assert chat(send, key=key, question=LIBRARY)[0] == 503
    assert get_usage(send)[1]["remaining"] == 0
    status, replay, _ = chat(send, key=key, question=LIBRARY)
    assert status == 200 and replay["status"] == "answered"
    assert db("select count(*) from public.pilot_turns") == "1"
    assert db("select count(*) from pilot_private.inference_dispatches") == "1"
    assert db("select count(*) from pilot_private.inference_requests where answer_credit") == "1"


def test_worker_never_calls_provider_with_expired_dispatch_permit(client, db, monkeypatch):
    send, server = client
    original = PilotUsage.call

    def delayed_worker(self, action, **fields):
        result = original(self, action, **fields)
        if action == "dispatch" and result.get("state") == "dispatched":
            result["not_after"] = "2000-01-01T00:00:00+00:00"
        return result

    attempts = []
    monkeypatch.setattr(PilotUsage, "call", delayed_worker)
    server.pilot_providers = attempts.append, attempts.append
    assert chat(send, question=LIBRARY)[1]["code"] == "reservation_expired"
    assert not attempts
    assert get_usage(send)[1]["remaining"] == 1
    assert db("select count(*) from pilot_private.inference_dispatches") == "1"


def test_emergency_restart_keeps_the_slot_until_old_dispatch_reports(client, db):
    send, server = client
    db("update pilot_private.inference_control set waiting_limit=0")

    def stop_restart_and_compete(payload):
        assert send(OPERATOR_PATH, "operator", {"enabled": False})[1]["enabled"] is False
        assert send(OPERATOR_PATH, "operator", {"enabled": True})[1]["enabled"] is True
        assert reserve(db, MERANTI_STUDENT, MERANTI)["error"] == "capacity_busy"
        return exact_mock(payload)

    server.pilot_providers = stop_restart_and_compete, exact_mock
    assert chat(send, question=LIBRARY)[1]["code"] == "inference_disabled"
    assert reserve(db, MERANTI_STUDENT, MERANTI)["state"] == "active"
