"""Offline semantic transport, provenance, packet sizing and payload minimization tests."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from types import SimpleNamespace

import pytest

from university_api import pilot_provider_policy
from university_api.gemini_review import GeminiReview, PilotGroq, fit_answer_review, prepare_answer_evidence
from university_api.pilot_answer_contract import ANSWER_DRAFT, review_verdict_schema
from university_api.pilot_question_intent import review_aspects
from university_api.pilot_provider_contract import ProviderFailure
from university_api.pilot_provider_policy import GEMINI_25_FLASH, GEMINI_TOKEN_PACKET_LIMIT, GROQ_GPT_OSS_120B, guarded_token_estimate
from university_api.pilot_usage import PilotUsage


NOTICE = "Study rooms may be booked for up to 2 hours."
ORIGINALS = [{"source_id": f"local-private-chunk-{n}", "pdf_page": page, "text": NOTICE}
             for n, page in enumerate((4, 4, 4, 5, 4))]
LOCATIONS = {row["source_id"]: location for row, location in zip(ORIGINALS, (
    ("room-policy", 1), ("room-policy", 1), ("room-policy", 2), ("room-policy", 2), ("other-policy", 1),
))}


def prepare(rows=ORIGINALS, locations=LOCATIONS):
    return prepare_answer_evidence(rows, "Study room limit.", "ar", 768, GROQ_GPT_OSS_120B, locations)


def test_evidence_can_deduplicate_only_same_text_page_version_and_document():
    draft, evidence, bindings = prepare()
    assert draft == evidence
    assert list(bindings) == ["s1", "s2", "s3", "s4"]
    assert list(bindings.values()) == [[ORIGINALS[0]["source_id"], ORIGINALS[1]["source_id"]],
                                       *[[r["source_id"]] for r in ORIGINALS[2:]]]
    assert [r["pdf_page"] for r in evidence] == [4, 4, 5, 4]
    assert all(r["text"] == NOTICE for r in evidence)
    assert len({r["span_id"] for r in evidence}) == 4


@pytest.mark.parametrize("rows,locations", [
    ([], {}), ([ORIGINALS[0], ORIGINALS[0]], LOCATIONS), (ORIGINALS, {}),
])
def test_unbound_inputs_fail(rows, locations):
    with pytest.raises(ProviderFailure, match="^provider_configuration$"):
        prepare(rows, locations)


@pytest.mark.parametrize("name", ["groq", "gemini"])
def test_actual_wire_and_database_price_agree_without_local_identifiers(monkeypatch, name):
    class TestDate(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 26, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(pilot_provider_policy, "datetime", TestDate)
    monkeypatch.setenv("PILOT_GROQ_MODEL", GROQ_GPT_OSS_120B)
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_25_FLASH)
    monkeypatch.setenv("PILOT_USAGE_WORKER_SECRET", "x" * 40)

    draft, evidence, _ = prepare()
    assert draft == evidence
    payload = {"semantic_answer": True, "language": "ar", "question": "Study room limit.",
               "evidence": evidence, "unrelated_local_metadata": "private-field"}
    claims = [{"text": "يمكن حجز القاعة لساعتين.", "sources": ["s1", "s4"]}]
    verdict = {"aspects": [{"id": "a1", "state": "supported", "text": claims[0]["text"],
                           "citations": [evidence[0]["span_id"]]}]}
    expected_result = {"claims": claims} if name == "groq" else verdict
    captured = []
    def post(request, *, timeout):
        captured.append(request.data)
        output = json.dumps(expected_result, ensure_ascii=False)
        body = ({"model": GROQ_GPT_OSS_120B, "choices": [{"finish_reason": "stop", "message": {"content": output}}],
                 "usage": {"total_tokens": 41}} if name == "groq" else
                {"modelVersion": GEMINI_25_FLASH, "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": output}]}}],
                 "usageMetadata": {"totalTokenCount": 41}})
        response = BytesIO(json.dumps(body).encode())
        response.headers = {}
        return response

    opener = SimpleNamespace(open=post)
    if name == "groq":
        adapter = PilotGroq(768, 5, grounded=True, opener=opener, api_key="gsk_OfflineFixture")
    else:
        adapter = GeminiReview(768, 5, grounded=True, opener=opener, api_key="offline-only")
        payload["candidate_claims"] = [{**claims[0], "unrelated_metadata": "private-field"}]
    usage = PilotUsage(SimpleNamespace(store=None, university="test-tenant"))
    usage.reservation = "test-reservation"
    charges = []
    def rpc(action, **fields):
        charges.append((action, fields))
        return {"state": "dispatched", "not_after": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()}
    monkeypatch.setattr(usage, "call", rpc)
    assert usage.dispatch(name, adapter, payload, list(LOCATIONS)) == expected_result
    assert captured == [adapter.packet_bytes(payload)]
    assert charges[0][1]["p_tokens"] == guarded_token_estimate(len(captured[0]), 768)
    assert charges[1][1]["p_actual"] == 41
    assert all(private not in captured[0] for private in (b"private-field", b"local-private", b"semantic_answer"))
    document = json.loads(captured[0])
    expected = {"intent": payload["question"], "aspects": review_aspects(payload["question"]), "language": "ar",
                "evidence": {row["source_id"]: [row["pdf_page"], row["text"]] for row in evidence}}
    if name == "groq":
        assert json.loads(document["messages"][1]["content"]) == expected
        assert document["response_format"]["json_schema"]["schema"] == ANSWER_DRAFT
    else:
        expected["evidence"] = {row["span_id"]: [row["pdf_page"], row["text"]] for row in evidence}
        expected["claims"] = {"c1": {"text": claims[0]["text"],
                                     "sources": [evidence[0]["span_id"], evidence[3]["span_id"]]}}
        assert json.loads(document["contents"][0]["parts"][0]["text"]) == expected
        assert document["generationConfig"]["responseJsonSchema"] == review_verdict_schema(expected["evidence"])


@pytest.mark.parametrize("adapter", [PilotGroq, GeminiReview])
def test_unconfigured_semantic_route_cannot_fall_through_to_legacy(adapter):
    with pytest.raises(ProviderFailure, match="^provider_configuration$"):
        adapter(768, 3).packet_bytes({"semantic_answer": True})


def test_outsize_evidence_and_candidate_are_rejected_before_admission(monkeypatch):
    with pytest.raises(ProviderFailure, match="^provider_input_limit$"):
        prepare([{**ORIGINALS[0], "text": NOTICE * 150 + " Exceptions require approval."}])
    _, evidence, _ = prepare()
    monkeypatch.setenv("PILOT_USAGE_WORKER_SECRET", "x" * 40)
    usage = PilotUsage(SimpleNamespace(store=None, university="test-tenant"))
    monkeypatch.setattr(usage, "call", lambda *_a, **_kw: pytest.fail("Oversize review reserved budget"))
    payload = {"semantic_answer": True, "language": "ar", "question": "Study room booking.", "evidence": evidence,
               "candidate_claims": [{"text": "حجز قاعة " * 900, "sources": ["s2"]}]}
    with pytest.raises(ProviderFailure, match="^provider_input_limit$"):
        usage.dispatch("gemini", GeminiReview(768, 5, grounded=True), payload, list(LOCATIONS))


def test_shorter_generation_context_keeps_whole_ranked_pages_and_all_conditions_for_review():
    rows = [
        {"source_id": "policy", "pdf_page": 1, "text": "The library accepts renewal requests during term. " * 4},
        {"source_id": "other", "pdf_page": 4, "text": "Other study facilities use a separate booking policy. " * 25},
        {"source_id": "hours", "pdf_page": 2, "text": "The booking period is 2 hours."},
        {"source_id": "exception", "pdf_page": 1, "text": "Except during the semester break, approval is required."},
    ]
    locations = {row["source_id"]: ("doc", 1) for row in rows}
    draft, context, bindings = prepare(rows, locations)
    assert [row["source_id"] for row in draft] == ["s1", "s3", "s4"]
    assert [row["text"] for row in context] == [row["text"] for row in rows]
    assert bindings["s2"] == ["other"] and bindings["s4"] == ["exception"]


def test_cannot_fit_original_verification_context_even_with_compact_draft():
    rows = [{"source_id": "primary", "pdf_page": 1, "text": NOTICE}]
    rows.extend({"source_id": f"extra_{i}", "pdf_page": i + 2,
                 "text": "Students must follow the published borrowing policy. " * 40} for i in range(4))
    with pytest.raises(ProviderFailure, match="^provider_input_limit$"):
        prepare(rows, {row["source_id"]: ("doc", 1) for row in rows})


def test_never_split_a_single_oversized_material_page_group():
    rows = [{"source_id": "main", "pdf_page": 2, "text": "Applications are accepted during term. " * 40},
            {"source_id": "except", "pdf_page": 2, "text": "Except for the final semester."}]
    with pytest.raises(ProviderFailure, match="^provider_input_limit$"):
        prepare(rows, {row["source_id"]: ("rules", 1) for row in rows})


def test_fit_review_renumbers_only_whole_claims_with_every_original_source(monkeypatch):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_25_FLASH)
    reviewer = GeminiReview(768, 2, grounded=True)
    # Leave enough review payload room for two short claims. Each source still
    # fits the existing per-passage limit and the full context stays unchanged.
    evidence = [{"source_id": f"s{i+1}", "span_id": f"p{i+1:012x}",
                 "pdf_page": i+1, "text": "The university has a booking policy."}
                for i in range(4)]
    base = {"semantic_answer": True, "language": "en", "question": "Study room booking.",
            "evidence": evidence, "candidate_claims": []}
    spare = GEMINI_TOKEN_PACKET_LIMIT - guarded_token_estimate(len(reviewer.packet_bytes(base)), 768)
    for row in evidence:
        row["text"] += "a" * ((spare // 2 - 650) // len(evidence))
    first = {"text": "Book during term.", "sources": ["s2"]}
    large = {"text": "Some unusually long commentary. " * 38, "sources": ["s1", "s2"]}
    last = {"text": "Contact the library.", "sources": ["s4"]}
    original = {**base, "candidate_claims": [first, large, last]}
    with pytest.raises(ProviderFailure, match="^provider_input_limit$"):
        reviewer.packet_bytes(original)
    fitted = fit_answer_review(original, reviewer)
    assert fitted["candidate_claims"] == [first, last] and original["candidate_claims"] == [first, large, last]
    wire = json.loads(reviewer.packet_bytes(fitted))
    content = json.loads(wire["contents"][0]["parts"][0]["text"])
    assert content["claims"] == {"c1": {**first, "sources": [evidence[1]["span_id"]]},
                                 "c2": {**last, "sources": [evidence[3]["span_id"]]}}
    assert content["evidence"] == {row["span_id"]: [row["pdf_page"], row["text"]] for row in evidence}
    assert fit_answer_review({**base, "candidate_claims": [large]}, reviewer)["candidate_claims"] == []
    assert fit_answer_review({**base, "language": "ar", "candidate_claims": [large]}, reviewer)["candidate_claims"] == []
