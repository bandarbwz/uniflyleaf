"""Privacy-safe analytics and draft contracts against disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import urlencode
from uuid import uuid4

from test_pilot_tenant_postgres import (
    CITY, CITY_ADMIN, CITY_OWNER, CITY_STUDENT, LIBRARY, MERANTI, MERANTI_ADMIN, ROOT_ROUTE,
    chat, claims, client, db, db_cluster, literal,
)
from university_api.gemini_review import ProviderFailure, exact_mock
from university_api.pilot_intent import nonacademic


SUFFIX = "/admin/questions-analytics"
DRAFTS = SUFFIX + "/drafts"
PRIVATE_QUESTION = "My name is Example Student, my email is private@example.invalid, and my passport is ZT123456."


def grant(db, identity, university=CITY, permission="analytics_read"):
    db(f"insert into pilot_private.analytics_permissions values "
       f"('{university}', '{identity['id']}', {literal(permission)})")


def owner_access(db):
    db(f"insert into pilot_private.dashboard_access values ('{CITY}', '{CITY_OWNER['id']}', 'owner')")


def analytics(send, account="city-owner", tenant=CITY, **filters):
    return send(ROOT_ROUTE + tenant + SUFFIX + ("?" + urlencode(filters) if filters else ""), account)


def draft(send, id, account="city-owner", tenant=CITY, **extra):
    return send(ROOT_ROUTE + tenant + DRAFTS, account, {"request_id": id, **extra})


def test_analytics_permissions_and_no_direct_table_grants(client, db):
    send, _ = client
    owner_access(db)
    db(f"insert into pilot_private.dashboard_access values ('{CITY}', '{CITY_ADMIN['id']}', 'overview_read')")
    for identity in ("city", "guest", "operator", "meranti-admin", "city-admin"):
        assert analytics(send, identity)[0] == 403
    for identity in (None, "invalid-session"):
        assert analytics(send, identity)[0] == 401
    assert analytics(send, tenant=MERANTI)[0] == 403
    status, result, headers = analytics(send)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert result["can_create_draft"] and result["counts"]["received"] == 0
    assert result["records"] == result["attention"] == []
    assert result["outcomes"] == {}
    assert result["language_coverage"] == {"eligible": 0, "classified": 0, "unclassified": 0}
    assert len(result["activity"]) == 30
    assert all(point["received"] == point["answered"] == 0 for point in result["activity"])
    grant(db, CITY_ADMIN)
    assert not analytics(send, "city-admin")[1]["can_create_draft"]
    for role in ("anon", "service_role"):
        direct = db(f"set role {role}; select public.pilot_questions_analytics("
                    f"'{CITY}', null, null, 'day', 'all', '', null)", check=False)
        assert direct.returncode and "permission denied" in direct.stderr
    direct = db(claims(CITY_ADMIN, "select * from pilot_private.knowledge_drafts"), check=False)
    assert direct.returncode and "permission denied" in direct.stderr
    db(f"update public.pilot_memberships set status='revoked',revoked_at=now() where user_id='{CITY_ADMIN['id']}'")
    assert analytics(send, "city-admin")[0] == 403


def test_real_outcomes_history_privacy_aggregation_and_filters(client, db):
    send, server = client
    owner_access(db)
    key = str(uuid4())
    assert chat(send, key=key, question=LIBRARY, language="ar")[1]["status"] == "answered"
    assert chat(send, key=key, question=LIBRARY, language="ar")[1]["status"] == "answered"
    assert chat(send, question=PRIVATE_QUESTION)[1]["status"] == "missing_evidence"
    assert chat(send, MERANTI, "meranti", question=LIBRARY)[1]["status"] == "answered"
    server.pilot_providers = (lambda _: {"source_ids": []}, exact_mock)
    assert chat(send, question=LIBRARY)[1]["status"] == "unverified"

    def offline(_):
        raise ProviderFailure("provider_timeout")

    server.pilot_providers = offline, exact_mock
    assert chat(send, question=LIBRARY)[0] == 504
    db(f"update public.pilot_source_versions set withdrawn_at=clock_timestamp() where university_id='{CITY}'")
    # The provider mock would now throw if retrieval attempted a call.
    assert chat(send, question=LIBRARY)[1]["status"] == "missing_evidence"
    day = db("select pilot_private.usage_day(now())")
    for bucket in ("day", "week", "month"):
        status, data, _ = analytics(send, bucket=bucket, **{"from": day, "to": day})
        assert status == 200
        assert data["counts"] == {"received": 5, "answered": 1, "insufficient_evidence": 1,
                                   "missing_knowledge": 1, "technical_failure": 1}
        assert data["outcomes"] == {"answered": 1, "insufficient_evidence": 1, "missing_knowledge": 1,
                                     "verification_failed": 1, "technical_failure": 1}
        assert sum(data["outcomes"].values()) == data["counts"]["received"]
        assert len(data["activity"]) == 1
        assert data["activity"][0]["received"] == 5 and data["activity"][0]["answered"] == 1
        assert {row["status"] for row in data["records"]} == {
            "answered", "insufficient_evidence", "missing_knowledge", "verification_failed", "technical_failure"
        }
        assert {row["status"] for row in data["attention"]} == {"insufficient_evidence", "missing_knowledge"}
        assert all(set(row) == {"id", "date", "status", "draft_id", "topic", "original_language", "summary", "translation"} for row in data["records"])
        for private in ("private@example.invalid", "ZT123456", "Example Student", CITY_STUDENT["id"], LIBRARY):
            assert private not in str(data)
    status, matches, _ = analytics(send, status="knowledge_gap", q="insufficient evidence")
    assert status == 200 and [row["status"] for row in matches["records"]] == ["insufficient_evidence"]
    assert matches["outcomes"]["verification_failed"] == 1 and matches["outcomes"]["answered"] == 1
    assert analytics(send, q="private@example.invalid")[1]["records"] == []
    assert analytics(send, **{"from": "2020-01-01", "to": "2020-01-01"})[1]["counts"]["received"] == 0
    for filters in ({"to": "2026-02-30"}, {"from": "2020-01-01"}, {"bucket": "hour"}, {"q": "q"*81},
                    {"status": "unknown"}, {"after": "not-a-uuid"}):
        assert analytics(send, **filters)[0] == 400


def test_drafts_are_tenant_scoped_private_and_idempotent_under_concurrency(client, db):
    send, _ = client
    owner_access(db)
    grant(db, CITY_ADMIN)
    grant(db, MERANTI_ADMIN, MERANTI)
    grant(db, MERANTI_ADMIN, MERANTI, "knowledge_draft_create")
    assert chat(send, question=PRIVATE_QUESTION)[1]["status"] == "missing_evidence"
    assert chat(send, question=LIBRARY)[1]["status"] == "answered"
    records = {row["status"]: row["id"] for row in analytics(send)[1]["records"]}
    gap = records["insufficient_evidence"]
    assert draft(send, gap, "city-admin")[0] == 403
    assert draft(send, gap, "city")[0] == 403
    assert draft(send, gap, "meranti-admin", MERANTI)[0] == 404
    assert draft(send, records["answered"])[0] == 404
    assert draft(send, gap, question=PRIVATE_QUESTION)[0] == 400
    grant(db, CITY_ADMIN, permission="knowledge_draft_create")
    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = workers.map(lambda role: draft(send, gap, role), ("city-owner", "city-admin"))
    assert first[0] == second[0] == 200 and first[1] == second[1]
    assert first[1]["status"] == "draft" and set(first[1]) == {"status", "id"}
    assert db("select count(*),min(title),min(body),min(origin_reason) from pilot_private.knowledge_drafts") == (
        "1|Review university knowledge gap||insufficient_evidence"
    )
    assert analytics(send)[1]["attention"][0]["draft_id"] == first[1]["id"]
    count = db(f"select count(*) from public.pilot_source_versions where university_id='{CITY}'")
    assert count == "1"


def test_record_cursor_pages_across_same_admission_time(client, db):
    send, _ = client
    owner_access(db)
    db(f"""insert into pilot_private.inference_requests (
        id, university_id, owner_id, request_key, fingerprint, state, admitted_at, usage_day,
        expires_at, groq_tokens, gemini_tokens, failure
    )
    select gen_random_uuid(), '{CITY}', '{CITY_STUDENT['id']}', gen_random_uuid(), repeat('a',64),
        'failed', statement_timestamp(), pilot_private.usage_day(statement_timestamp()),
        statement_timestamp(), 0, 0, 'provider_timeout'
    from generate_series(1, 30)""")
    _, first, _ = analytics(send)
    _, second, _ = analytics(send, after=first["next_cursor"])
    assert len(first["records"]) == 25 and len(second["records"]) == 5
    assert len({record["id"] for record in first["records"] + second["records"]}) == 30
    assert first["counts"] == second["counts"] and second["next_cursor"] is None


def test_private_english_intents_separate_original_language_and_nonacademic_gaps(client, db):
    send, server = client
    owner_access(db)
    seen = []
    server.pilot_providers = lambda payload: seen.append(payload) or exact_mock(payload), exact_mock
    greeting = chat(send, question="أهلًا وسهلًا!", language="en")[1]
    assert "questions about your university" in greeting["text"]
    assert greeting["sources"] == [] and seen == []
    raw = "هل يوجد حد أدنى لنسبة الحضور؟ أنا Example Student student@example.invalid"
    outcome = chat(send, question=raw, language="en")[1]
    assert outcome["status"] == "missing_evidence" and outcome["language"] == "en"
    _, data, _ = analytics(send)
    casual, academic = next(row for row in data["records"] if row["status"] == "nonacademic"), data["attention"][0]
    assert academic["summary"] == "What academic attendance rules apply to students?"
    assert academic["topic"] == "Attendance" and academic["original_language"] == "Arabic"
    assert data["topics"] == [{"label":"Attendance", "count":1}]
    assert data["languages"] == [{"label":"Arabic", "count":1}]
    assert casual["summary"] is None and casual["topic"] is None
    assert "Example Student" not in str(data) and "student@example.invalid" not in str(data)
    assert draft(send, casual["id"])[0] == 404
    assert draft(send, academic["id"])[0] == 200


def test_social_and_named_external_predictions_do_not_create_knowledge_gaps(client, db):
    send, server = client
    owner_access(db)
    seen = []
    server.pilot_providers = lambda payload: seen.append(payload) or exact_mock(payload), exact_mock
    excluded = ("Hey, how is it going today?", "السلام عليكم، كيف أمورك؟",
                "Who do you think will win the next English Premier League?",
                "من سوف يفوز بالدوري الإنجليزي الممتاز هذا الموسم؟")
    retained = ("Hello, how are you? " + LIBRARY,
                "أهلاً كيف حالك؟ هل أستطيع تغيير عدد الساعات المعتمدة؟",
                "Who will win the campus football tournament?",
                "كيف أسجل مع النادي الرياضي في الجامعة؟",
                "Who will win the World Cup and is our university screening it?",
                "من راح يفوز في مباراة الليلة؟")
    for question in excluded + retained:
        local = json.loads(db(f"select pilot_private.analytics_question_traits({literal(question)})"))
        assert local["nonacademic"] is nonacademic(question)
        assert local["nonacademic"] is (question in excluded)
        if question in excluded:
            assert local == {"nonacademic": True}
    for question in excluded:
        status, response, _ = chat(send, question=question, language="en")
        assert status == 200 and response["status"] == "missing_evidence"
        assert response["sources"] == []
        if question in excluded[:2]:
            assert "I’m doing well" in response["text"]
        else:
            assert "questions about your university" in response["text"]
    assert seen == []
    assert chat(send, question=retained[1], language="en")[1]["status"] == "missing_evidence"
    _, result, _ = analytics(send)
    assert result["counts"]["received"] == 5 and not result["counts"]["missing_knowledge"]
    assert result["counts"]["insufficient_evidence"] == 1
    assert result["outcomes"] == {"insufficient_evidence": 1, "nonacademic": 4}
    assert result["topics"] == []
    assert result["languages"] == [{"label": "Arabic", "count": 1}]
    assert result["language_coverage"] == {"eligible": 1, "classified": 1, "unclassified": 0}
    assert len(result["attention"]) == 1
    assert sum(row["status"] == "nonacademic" for row in result["records"]) == 4
    assert all(row["translation"] is None and row["summary"] is None and row["topic"] is None
               for row in result["records"] if row["status"] == "nonacademic")
    assert all(draft(send, row["id"])[0] == 404 for row in result["records"] if row["status"] == "nonacademic")
    assert db(f"select count(*) from public.pilot_turns where university_id='{CITY}' and status='missing_evidence'") == "5"


def test_mixed_language_and_unknown_language_are_not_topic_or_ui_language(client, db):
    send, _ = client
    owner_access(db)
    mixed = "هل يمكنني تعديل عدد الساعات؟ How can I change my credit load?"
    unknown = "abcdef"
    assert chat(send, question=mixed, language="en")[0] == 200
    assert chat(send, question=unknown, language="ar")[0] == 200
    result = analytics(send)[1]
    assert result["topics"] == []
    assert result["languages"] == [{"label": "Mixed language", "count": 1}]
    assert result["language_coverage"] == {"eligible": 2, "classified": 1, "unclassified": 1}
    assert all(row["topic"] is None and row["translation"] is None for row in result["records"])
    assert {row["original_language"] for row in result["records"]} == {None, "Mixed language"}
    assert mixed not in str(result) and unknown not in str(result)


def test_full_supported_translation_preserves_deadline_and_strips_identified_private_tail(client, db):
    send, _ = client
    owner_access(db)
    raw = "متى آخر موعد لإضافة المواد أو حذفها؟ اسمي Example Student student@example.invalid"
    while_extra = "متى آخر موعد لإضافة المواد أو حذفها وهل تنطبق السياسة على الانتقال إلى تخصص آخر؟"
    assert chat(send, question=raw)[0] == 200
    assert chat(send, question=while_extra)[0] == 200
    recent, translated = analytics(send)[1]["records"]
    assert translated["translation"] == "What is the deadline for adding or dropping subjects?"
    assert translated["original_language"] == "Arabic" and translated["summary"] != translated["translation"]
    assert recent["translation"] is None
    for private in ("Example Student", "student@example.invalid", "متى"):
        assert private not in str(recent) + str(translated)
