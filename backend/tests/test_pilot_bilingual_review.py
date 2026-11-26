"""General bilingual groundwork on independent, synthetic publications. No external transport."""

import json
from io import BytesIO

import pytest

from university_api.gemini_review import GeminiReview, draft_messages
from university_api.pilot_disclosure_privacy import candidate_clear, passages_clear
from university_api.pilot_grounding import approved_grounded_claims, inspect_generated_claims


LIBRARY = "Students may renew a library loan for 14 days."
LAB = "University laboratory reservations must be submitted at least 2 working days before the session."
TEXTS = [
    ("pdf", LIBRARY, "Students may renew a library loan for fourteen days.", "en"),
    ("policy", LIBRARY, "يمكن تجديد إعارة المكتبة لمدة ١٤ يوماً.", "ar"),
    ("poster", LAB, "يجب تقديم طلبات حجز المختبر قبل الجلسة بيومي عمل على الأقل.", "ar"),
    ("notice", "Library books must be returned within 7 working days.", "يجب إرجاع كتب المكتبة خلال ٧ أيام عمل.", "ar"),
    ("refund", "The university may refund the fees within 4 working days.", "يمكن للجامعة استرداد الرسوم خلال ٤ أيام عمل.", "ar"),
    ("handbook", "The total credit hours for full-time students are between 12 to 18 credit hours.",
     "Full-time enrollment ranges from 12 to 18 credit hours.", "en"),
]


@pytest.mark.parametrize("source_id,source,text,lang", TEXTS)
def test_paraphrases_are_bound_privacy_checked_and_require_all_independent_verdicts(source_id, source, text, lang):
    assert passages_clear([source]) and candidate_clear(text, source=source)
    candidate = {"claims": [{"source_id": source_id, "text": text}]}
    claims, reason = inspect_generated_claims(candidate, {source_id: source}, lang, bound_sources=True)
    assert claims and reason == "draft_valid"
    for condition in ("supported", "complete", "correct_language"):
        verdict = dict(source_id=source_id, supported=True, complete=True, correct_language=True)
        verdict[condition] = False
        assert not approved_grounded_claims({"verdicts": [verdict]}, claims)


@pytest.mark.parametrize("source,wording", [
    (LIBRARY, "Students may renew a library loan for fifteen days."),
    (LIBRARY, "Students may renew a library loan for one hundred and fourteen days."),
    (LAB, "يجب تقديم طلبات حجز المختبر قبل الجلسة بيومين على الأقل."),
    (LAB, "يمكن تقديم طلبات حجز المختبر قبل الجلسة بيومي عمل على الأقل."),
])
def test_new_unit_forms_reject_changed_figures_or_policy(source, wording):
    language = "ar" if source == LAB else "en"
    assert not inspect_generated_claims({"claims": [{"source_id": "B", "text": wording}]},
                                        {"B": source}, language, bound_sources=True)[0]


def test_unknown_names_private_record_and_unrelated_source_are_not_disclosure_authority():
    text = TEXTS[1][2]
    assert not candidate_clear(text, source="Students may pay the tuition fee within 14 days.")
    for suffix in (" عند محمد العلي", " لمها جميل", " اسم الطالب: نورة", " user@example.test", " 013-555-0123"):
        assert not candidate_clear(text + suffix, source=LIBRARY)
    assert not candidate_clear(text, source="Private and confidential. " + LIBRARY)


def test_compact_generation_policy_cues_are_computed_from_source():
    a = {"source_id": "s1", "text": "Students must pay within 3 working days.", "pdf_page": 2}
    b = {"source_id": "s2", "text": "Applications are considered only if eligible.", "pdf_page": 9}
    prompt = draft_messages({"question": "Payment rules.", "language": "ar", "evidence": [a, b], "compact": True}, True)
    assert "s1:يجب أيام عمل" in prompt[0]["content"]
    assert "s2:فقط إذا" in prompt[0]["content"]
    assert json.loads(prompt[1]["content"])["evidence"] == {"s1": [2, a["text"]], "s2": [9, b["text"]]}


@pytest.mark.parametrize("extractive", [False, True])
def test_gemini_checks_collective_responsiveness_even_for_non_extractive_drafts(monkeypatch, extractive):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", "gemini-2.5-flash")
    captures = []
    verdicts = {"verdicts": [
        {"source_id": "source", "supported": True, "complete": False, "correct_language": True}]}
    class OnlyLocal:
        def open(self, request, *, timeout):
            captures.append(json.loads(request.data))
            return BytesIO(json.dumps({"modelVersion": "gemini-2.5-flash", "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(verdicts)}]}}]}).encode())

    claims = [{"source_id": "source", "text": LIBRARY}]
    payload = {"language": "en", "topics": ["Loan renewal duration and associated charges."],
               "evidence": [{"source_id": "source", "pdf_page": 9, "text": LIBRARY}], "candidate_claims": claims}
    if extractive:
        payload["extractive_review"] = True
    result = GeminiReview(768, 2, grounded=True, opener=OnlyLocal(), api_key="test-fixture")(payload)
    assert len(captures) == 1
    assert "together must directly answer every part" in captures[0]["systemInstruction"]["parts"][0]["text"]
    assert json.loads(captures[0]["contents"][0]["parts"][0]["text"])["evidence"][0]["source_id"] == "source"
    assert not approved_grounded_claims(result, claims)
