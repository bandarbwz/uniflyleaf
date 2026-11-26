"""Commercial access, seats, and settlement on isolated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from test_pilot_tenant_postgres import (
    CITY, CITY_OWNER, CITY_STUDENT, MERANTI, OPERATOR, ROOT_ROUTE, WORKER, chat, claims, client, db, db_cluster, literal,
)
from university_api.gemini_review import ProviderFailure, exact_mock
from university_api.pilot_usage import PilotUsage, UsageError

API = "/api/pilot/platform/"
TODAY = datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()


@pytest.fixture
def platform(client, db, monkeypatch):
    monkeypatch.setenv("PILOT_PUBLICATIONS_ENABLED", "true")
    send, server = client
    db(f"insert into pilot_private.platform_owners values ('{OPERATOR['id']}');"
       f"insert into pilot_private.dashboard_access values ('{CITY}','{CITY_OWNER['id']}','owner')")
    return send, server


def terms(**fields):
    return {"period_id": None, "renewed_from": None, "revision": 0, "reference": "City synthetic contract",
            "value": "1200.00", "currency": "MYR", "starts_on": str(TODAY),
            "ends_on": str(TODAY + timedelta(days=3)), "student_seats": 5, "admin_seats": 3, "allocation": 1,
            "state": "confirmed", "notes": "Restricted internal contract note", **fields}


def action(send, command, target, data, account="operator", key=None):
    return send(API+"actions", account, {"action": command, "target": target, "request_id": key or str(uuid4()),
                                        "fields": {"confirm": True, "reason": "Synthetic verification", **data}})


def contract(send, target=CITY, **fields):
    status, result, _ = action(send, "contract_save", target, terms(**fields))
    assert status == 200, result
    return result["period_id"]


def balance(db, period):
    return json.loads(db(f"select pilot_private.credit_balance('{period}',clock_timestamp())"))


def test_platform_authorization_contract_versions_and_read_only_tenant_fields(platform, db):
    send, _ = platform
    for role in ("city-owner", "city-admin", "city", "meranti"):
        assert send(API+"overview", role)[0] == 403
        assert send(API+"audit", role)[0] == 403
        assert action(send, "contract_save", CITY, terms(), account=role)[0] == 403
    assert send(API+"overview", None)[0] == 401
    assert send(API+"overview", "operator")[1]["active_universities"] == 2
    key = str(uuid4())
    first = action(send, "contract_save", CITY, terms(state="draft"), key=key)
    assert first[0] == 200, first[1]
    assert action(send, "contract_save", CITY, terms(state="draft"), key=key)[1] == first[1]
    assert action(send, "contract_save", CITY, terms(), key=key)[0] == 409
    period = first[1]["period_id"]
    assert balance(db, period)["allocated"] == 0
    assert action(send, "contract_save", CITY, terms(period_id=period, revision=1))[0] == 200
    assert action(send, "contract_save", CITY, terms(period_id=period, revision=2, value="1800.00"))[0] == 200
    status, history, _ = send(API+"subscriptions?period_id="+period, "operator")
    assert status == 200, history
    assert [v["revision"] for v in history["versions"]] == [3, 2, 1]
    assert history["items"][0]["notes"] == "Restricted internal contract note"
    assert balance(db, period)["allocated"] == 1
    status, overview, _ = send(ROOT_ROUTE+CITY+"/admin/overview", "city-owner")
    assert status == 200 and overview["credit_balance"]["available"] == 1
    assert overview["commercial_seats"]["student"]["contracted"] == 5
    assert "Restricted internal" not in json.dumps(overview)
    assert send(ROOT_ROUTE+CITY+"/admin/overview", "operator")[0] == 403
    assert send(ROOT_ROUTE+CITY+"/admin/overview", "meranti-admin")[0] == 403
    assert any(row["action"] == "subscription_amended" for row in send(API+"audit","operator")[1]["items"])


def test_named_plan_versions_and_current_contract_totals(platform, db):
    send, _ = platform
    start = send(API+"overview", "operator")[1]
    assert (start["contracted_student_seats"], start["contracted_admin_seats"]) == (0, 0)
    for invalid_plan in ([], {}, 1, " ", "x" * 121, "control\ncharacter"):
        assert action(send, "contract_save", CITY, terms(plan_name=invalid_plan))[0] == 400

    period = contract(send, state="draft", plan_name="  Synthetic campus plan  ", allocation=10)
    assert send(API+"overview", "operator")[1]["contracted_student_seats"] == 0
    assert action(send, "contract_save", CITY, terms(period_id=period, revision=1, allocation=10))[0] == 200
    assert action(send, "contract_save", CITY, terms(period_id=period, revision=2, allocation=10,
        plan_name="Revised campus plan"))[0] == 200
    future = contract(send, renewed_from=period, starts_on=str(TODAY+timedelta(days=4)),
        ends_on=str(TODAY+timedelta(days=7)), student_seats=20, admin_seats=5, allocation=50)
    status, history, _ = send(API+"subscriptions?university_id="+CITY+"&period_id="+period, "operator")
    assert status == 200
    assert history["items"][0]["plan_name"] == "Revised campus plan"
    assert [row["plan_name"] for row in history["versions"]] == [
        "Revised campus plan", "Synthetic campus plan", "Synthetic campus plan",
    ]
    renewal = send(API+"subscriptions?university_id="+CITY+"&period_id="+future, "operator")[1]
    assert renewal["items"][0]["plan_name"] == "Revised campus plan"
    assert renewal["items"][0]["status"] == "scheduled"

    assert action(send, "credit_adjust", CITY, {"period_id": period, "units": 3})[0] == 200
    overview = send(API+"overview", "operator")[1]
    assert overview["subscriptions"]["active"] == overview["subscriptions"]["scheduled"] == 1
    assert (overview["contracted_student_seats"], overview["contracted_admin_seats"]) == (5, 3)
    assert overview["credits"] == {"allocated": 10, "adjusted": 3, "consumed": 0, "reserved": 0, "available": 13}
    university = send(ROOT_ROUTE+CITY+"/admin/overview", "city-owner")[1]["subscription"]
    assert university["plan_name"] == "Revised campus plan"
    assert university["credits"]["adjusted"] == 3 and university["credits"]["available"] == 13
    events = send(API+"audit", "operator")[1]["items"]
    assert any(row["action"] == "subscription_amended"
        and row["before_state"].get("plan_name") == "Synthetic campus plan"
        and row["after_state"].get("plan_name") == "Revised campus plan" for row in events)


def test_charge_once_with_saved_answer_and_keep_history_pdf_and_announcements_at_zero(platform, db):
    send, server = platform
    server.pilot_providers = exact_mock, exact_mock
    period = contract(send)
    request_id = str(uuid4())
    status, answer, _ = chat(send, key=request_id)
    assert status == 200 and answer["status"] == "answered", answer
    assert balance(db, period) == {"allocated": 1, "adjusted": 0, "consumed": 1, "reserved": 0, "expired": 0, "available": 0}
    assert db("select count(*) from pilot_private.final_answers") == "1"
    assert chat(send, key=request_id)[1] == answer
    blocked = chat(send)
    assert blocked[0] == 409 and blocked[1]["code"] == "university_credits_exhausted", blocked[1]
    assert send(ROOT_ROUTE+CITY+"/announcements", "city")[0] == 200
    assert send(answer["sources"][0]["pdf_url"], "city")[0] == 200
    history = send(ROOT_ROUTE+CITY+"/conversations/"+answer["conversation_id"], "city")[1]
    assert history["turns"][0]["answer"]["text"] == answer["text"]
    assert action(send, "credit_adjust", CITY, {"period_id": period, "units": -1})[0] == 409
    assert action(send, "credit_adjust", MERANTI, {"period_id": period, "units": 1})[0] == 404
    assert action(send, "credit_adjust", CITY, {"period_id": period, "units": 1})[0] == 200
    assert chat(send)[0] == 200
    assert balance(db, period)["consumed"] == 2
    assert db(claims(CITY_STUDENT,"select public.pilot_usage_answer_snapshots("
        f"'{CITY}','browser-no-worker','{answer['conversation_id']}',array[1])->>'error'")) == "forbidden"


def test_unanswered_and_technical_failures_release_balance(platform, db):
    send, server = platform
    period = contract(send)

    def fail(_):
        raise ProviderFailure("provider_timeout")

    server.pilot_providers = fail, exact_mock
    assert chat(send)[1]["code"] == "provider_timeout"
    assert balance(db, period)["available"] == 1
    server.pilot_providers = exact_mock, exact_mock
    candidate = send(ROOT_ROUTE+CITY+"/chat", "city", {"question": "xyzzy gibberish octopus"}, headers={"Idempotency-Key":str(uuid4())})
    assert candidate[0] == 200 and candidate[1]["status"] != "answered", candidate[1]
    assert balance(db, period)["available"] == 1
    assert db(f"select count(*) from pilot_private.commercial_credit_events where period_id='{period}' and action='release'") == "2"


def reserve(db):
    request_id = uuid4()
    return json.loads(db(claims(CITY_STUDENT,
        f"select public.pilot_usage_reserve_chat('{CITY}','{WORKER}','{request_id}',repeat('a',64),null)")))


def settle(db, request):
    evidence = db(f"select id from public.pilot_source_chunks where university_id='{CITY}' order by id limit 1")
    return json.loads(db(claims(CITY_STUDENT, f"""select public.pilot_usage_finish_with_answer(
        '{CITY}','{WORKER}','{request['id']}','{request['conversation_id']}',0,'Synthetic question','en',
        'answered',array['{evidence}'::uuid],array['{evidence}'::uuid],'none','Synthetic verified answer')""")))


def test_concurrent_exhaustion_negative_adjustment_and_suspension_fence(platform, db):
    send, _ = platform
    period = contract(send)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [job.result() for job in (pool.submit(reserve, db), pool.submit(reserve, db))]
    lease, = (result for result in (first, second) if "id" in result)
    denied, = (result for result in (first, second) if "error" in result)
    assert denied["error"]=="university_credits_exhausted"
    assert balance(db, period)["reserved"] == 1
    assert action(send, "credit_adjust", CITY, {"period_id": period, "units": -1})[0] == 409
    assert action(send, "suspend", CITY, {})[0] == 200
    assert send(ROOT_ROUTE+CITY+"/announcements", "city")[0] == 403
    assert send(ROOT_ROUTE+MERANTI+"/announcements", "meranti")[0] == 200
    assert action(send, "reactivate", CITY, {})[0] == 200
    assert settle(db,lease)["error"]=="subscription_changed"
    assert balance(db, period)["available"] == 1
    assert db("select count(*) from pilot_private.final_answers") == "0"


def test_scheduled_capacity_and_concurrent_invites(platform, db):
    send, _ = platform
    db(f"update public.pilot_entitlements set admin_seat_cap=5 where university_id='{CITY}'")
    period = contract(send, student_seats=4, admin_seats=4)
    assert action(send, "contract_save", CITY, terms(period_id=period,revision=1,student_seats=0))[1]["code"] == "seat_reduction"
    contract(send, renewed_from=period, starts_on=str(TODAY+timedelta(days=4)),
             ends_on=str(TODAY+timedelta(days=10)), student_seats=3, admin_seats=3)
    for path, stem in (("/admin/students/invitations","student"), ("/admin/settings/invitations","admin")):
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(send, ROOT_ROUTE+CITY+path, "city-owner", {"email": f"{stem}-{n}@city.invalid"})
                    for n in range(2)]
            outcomes=[job.result() for job in jobs]
            assert sorted(outcome[0] for outcome in outcomes) == [201,409], outcomes
    _, directory, _ = send(API+"universities?university_id="+CITY,"operator")
    seats = directory["items"][0]["seats"]
    assert seats["student"]["effective_limit"] == 3 and seats["student"]["available"] == 0
    assert seats["administrator"]["effective_limit"] == 3 and seats["administrator"]["available"] == 0


def test_expired_subscription_renewal_closes_ledger_and_preserves_suspension(platform, db):
    send, _ = platform
    expired = str(uuid4())
    db(f"""insert into pilot_private.subscription_periods(id,university_id) values('{expired}','{CITY}');
        insert into pilot_private.subscription_versions(period_id,revision,reference,value,currency,starts_on,ends_on,
            student_seats,admin_seats,allocation,state,notes,actor_id)
        values('{expired}',1,'Historical contract',10,'MYR','{TODAY-timedelta(days=6)}','{TODAY-timedelta(days=1)}',
            5,3,4,'confirmed','','{OPERATOR['id']}');
        insert into pilot_private.commercial_credit_events(university_id,period_id,action,units,reason)
            values('{CITY}','{expired}','allocate',4,'Historical fixture');""")
    assert send(ROOT_ROUTE+CITY+"/announcements", "city")[0] == 403
    assert send("/api/pilot/contexts","city")[1]["restrictions"][0]["status"]=="subscription_expired"
    assert action(send,"suspend",CITY,{})[0] == 200
    assert action(send,"reactivate",CITY,{})[1]["code"] == "subscription_ineligible"
    new = contract(send, renewed_from=expired, allocation=2)
    assert db(f"select units from pilot_private.commercial_credit_events where period_id='{expired}' and action='expire'") == "4"
    assert balance(db, new)["available"] == 0
    assert action(send,"reactivate",CITY,{})[0] == 200
    assert balance(db, new)["available"] == 2
    assert send(ROOT_ROUTE+CITY+"/announcements", "city")[0] == 200


def test_audit_is_immutable_and_a_failed_insert_rolls_back_contract(platform, db):
    send, _ = platform
    period = contract(send)
    assert db("update pilot_private.platform_audit set reason='changed'",check=False).returncode != 0
    assert db("delete from pilot_private.platform_audit",check=False).returncode != 0
    db("""create function pilot_private.synthetic_fail_platform_audit() returns trigger language plpgsql as $$
        begin raise exception 'Synthetic audit failure'; end $$;
        create trigger synthetic_fail_platform_audit before insert on pilot_private.platform_audit
        for each row execute function pilot_private.synthetic_fail_platform_audit()""")
    try:
        payload = literal(json.dumps({"period_id": period,"units":2,"confirm":True,"reason":"Rollback test"}))
        result = db(claims(OPERATOR, f"select public.pilot_platform_write('credit_adjust','{CITY}',{payload}::jsonb,"
                                    f"'{uuid4()}',null)"), check=False)
        assert result.returncode != 0 and "Synthetic audit failure" in result.stderr
        assert balance(db, period)["adjusted"] == 0
    finally:
        db("drop trigger synthetic_fail_platform_audit on pilot_private.platform_audit;"
           "drop function pilot_private.synthetic_fail_platform_audit()")


def test_renewal_does_not_move_hold_and_expired_lease_cannot_save(platform, db):
    send, _ = platform
    original = contract(send, ends_on=str(TODAY))
    lease=reserve(db)
    assert lease["state"]=="active"
    renewed = contract(send, renewed_from=original, starts_on=str(TODAY+timedelta(days=1)),
                       ends_on=str(TODAY+timedelta(days=5)), allocation=3)
    assert db("select commercial_period_id from pilot_private.inference_requests where state='active'") == original
    assert db("select count(*) from pilot_private.inference_requests where "
              f"pilot_private.commercial_hold_current(inference_requests,pilot_private.contract_end(date '{TODAY}')-interval '1 microsecond')") == "1"
    assert db("select count(*) from pilot_private.inference_requests where "
              f"pilot_private.commercial_hold_current(inference_requests,pilot_private.contract_end(date '{TODAY}'))") == "0"
    db(f"update pilot_private.inference_requests set expires_at=clock_timestamp()-interval '1 microsecond' where id='{lease['id']}'")
    assert settle(db,lease)["error"]=="reservation_expired"
    assert balance(db, original)["consumed"] == balance(db, renewed)["consumed"] == 0
    assert db("select count(*) from pilot_private.final_answers") == "0"
    assert db(f"select count(*) from pilot_private.commercial_credit_events where period_id='{original}' and action='release'") == "1"


def test_saved_answer_and_credit_roll_back_together(platform, db):
    send, _ = platform
    period = contract(send)
    db("""create function pilot_private.synthetic_fail_consume() returns trigger language plpgsql as $$
        begin if new.action='consume' then raise sqlstate 'UFC03' using message='Synthetic ledger write failure'; end if;
        return new; end $$;
        create trigger synthetic_fail_consume before insert on pilot_private.commercial_credit_events
        for each row execute function pilot_private.synthetic_fail_consume()""")
    try:
        result=chat(send)
        assert result[0]==400 and result[1]["code"]=="invalid_input", result[1]
        assert db("select count(*) from public.pilot_turns") == "0"
        assert db("select count(*) from pilot_private.final_answers") == "0"
        assert balance(db, period)["consumed"] == 0
        assert balance(db, period)["available"] == 1
    finally:
        db("drop trigger synthetic_fail_consume on pilot_private.commercial_credit_events;"
           "drop function pilot_private.synthetic_fail_consume()")

def test_lost_commercial_settlement_acknowledgement_replays_without_charging_again(platform, db, monkeypatch):
    send, server = platform
    server.pilot_providers = exact_mock, exact_mock
    period = contract(send)
    original = PilotUsage.call

    def lose_acknowledgement(self, action, **fields):
        result=original(self,action,**fields)
        if action=="finish_with_answer":
            raise UsageError("inference_failed")
        return result

    monkeypatch.setattr(PilotUsage,"call",lose_acknowledgement)
    key=str(uuid4())
    assert chat(send,key=key)[0]==503
    assert balance(db,period)["consumed"]==1
    status, answer, _=chat(send,key=key)
    assert status==200 and answer["status"]=="answered"
    assert balance(db,period)["consumed"]==1
    assert db("select count(*) from pilot_private.final_answers")=="1"
