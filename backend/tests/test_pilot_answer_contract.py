"""The published corpus is context. Only independently approved, cited claims become student answers."""

import pytest

from university_api.pilot_answer_contract import inspect_answer_draft, review_span_id, reviewed_answer

SOURCES = {
    "s1": "Students may renew a library loan for 14 days.",
    "s2": "A longer library loan is subject to approval from the library committee.",
    "s3": "Student laboratory bookings open 7 days before the session.",
}
BINDINGS = {"s1": ("handbook-v2-p4",), "s2": ("notice-v1-p1",), "s3": ("lab-v3-p2",)}
SPANS = {key: review_span_id(key, 1, text, bindings=BINDINGS[key]) for key, text in SOURCES.items()}


def claim(text, *sources):
    return {"text": text, "sources": list(sources)}


ASPECTS = {"a1": "Which rule applies?", "a2": "What permission is needed?"}


def aspect(key, text, *sources, state="supported"):
    return {"id": key, "state": state, "text": text,
            "citations": [SPANS.get(sid, "p" + "0" * 12) for sid in sources]}


def review(rows, *, language="en", aspects=None, draft=()):
    return reviewed_answer({"aspects": rows}, draft, SOURCES, BINDINGS, language,
                           aspects=ASPECTS if aspects is None else aspects, span_ids=SPANS)



@pytest.mark.parametrize("language,wording", [
    ("en", "Students may renew a library loan for fourteen days."),
    ("ar", "يمكن تجديد إعارة المكتبة لمدة ١٤ يوماً."),
])
def test_independent_reviewer_can_correct_numbers_and_source_aliases(language, wording):
    wrong = claim("Students may renew a library loan for 42 days.", "s3")
    checked, detail = inspect_answer_draft({"claims": [wrong]}, SOURCES)
    assert detail == "draft_valid"
    assert review([aspect("a1", wording, "s1")], draft=checked, language=language,
                  aspects={"a1": "Renewal duration"}) == ((wording + " [1]", BINDINGS["s1"]), ())


def test_reviewer_corrects_draft_and_orders_references_by_requested_aspect():
    draft = (claim("A longer loan is approved by a student club.", "s2"),)
    rows = [aspect("a2", SOURCES["s2"], "s2"), aspect("a1", SOURCES["s1"], "s1")]
    assert review(rows, draft=draft) == (
        (SOURCES["s1"] + " [1]\n" + SOURCES["s2"] + " [2]", BINDINGS["s1"] + BINDINGS["s2"]), ())


@pytest.mark.parametrize("missing", [True, False])
def test_one_supported_aspect_never_silently_declares_a_compound_request_complete(missing):
    rows = [aspect("a1", SOURCES["s1"], "s1")]
    if not missing:
        rows.append(aspect("a2", "", state="unconfirmed"))
    (text, ids), checks = review(rows)
    assert not checks and ids == BINDINGS["s1"]
    assert text.startswith(SOURCES["s1"] + " [1]\n") and "I couldn’t confirm" in text


def test_insufficient_requires_explicit_unconfirmed_disposition_for_each_required_aspect():
    rows = [aspect("a1", "", state="unconfirmed"), aspect("a2", "", state="unconfirmed")]
    assert review(rows) == (None, ("insufficient",))
    assert review(rows[:1]) == (None, ("aspect_coverage",))


def test_an_identical_rule_supporting_two_aspects_is_rendered_once():
    rows = [aspect(key, SOURCES["s2"], "s2") for key in ASPECTS]
    assert review(rows) == ((SOURCES["s2"] + " [1]", BINDINGS["s2"]), ())


def test_reference_scope_binds_immutable_native_source_page_revision_and_wording():
    correct = review_span_id("s1", 4, SOURCES["s1"], location=("book", 2), bindings=("chunk-1",))
    for page, source, revision, chunk, wording in [
        (5, "book", 2, "chunk-1", SOURCES["s1"]), (4, "foreign", 2, "chunk-1", SOURCES["s1"]),
        (4, "book", 3, "chunk-1", SOURCES["s1"]), (4, "book", 2, "foreign-chunk", SOURCES["s1"]),
        (4, "book", 2, "chunk-1", SOURCES["s2"]),
    ]:
        assert review_span_id("s1", page, wording, location=(source, revision), bindings=(chunk,)) != correct


def test_foreign_citation_withholds_only_affected_aspect():
    invalid = aspect("a2", "An unsupported new policy.", "stale")
    assert review([invalid]) == (None, ("source_binding",))
    valid = aspect("a1", SOURCES["s1"], "s1")
    (text, ids), checks = review([valid, invalid])
    assert not checks and ids == BINDINGS["s1"]
    assert text.startswith(SOURCES["s1"] + " [1]") and "I couldn’t confirm" in text
    assert invalid["text"] not in text


@pytest.mark.parametrize("row,detail", [
    (claim(SOURCES["s2"], "s1", "outsider"), "draft_source_binding"),
    (claim(SOURCES["s1"]), "draft_source_binding"),
    (claim(SOURCES["s1"], "s1", "s1"), "draft_source_binding"),
    ({"text": None, "sources": ["s1"]}, "draft_structure"),
    ({**claim(SOURCES["s1"], "s1"), "pdf_page": 42}, "draft_structure"),
])
def test_forged_source_binding_or_structural_violation_stops_generation(row, detail):
    assert inspect_answer_draft({"claims": [row]}, SOURCES) == ((), detail)


@pytest.mark.parametrize("text", [SOURCES["s1"] + " [2]", "Please contact someone@example.invalid.",
                                  SOURCES["s1"] + "\u202e", "<script>"])
def test_dangerous_text_is_never_forwarded_but_independent_safe_words_are_available(text):
    safe = claim(SOURCES["s1"], "s1")
    checked, _ = inspect_answer_draft({"claims": [claim(text, "s2"), safe]}, SOURCES)
    assert checked == (safe,)
    assert inspect_answer_draft({"claims": [claim(text, "s2")]}, SOURCES) == ((), "candidate_disclosure_withheld")
    assert review([aspect("a1", text, "s1")], language="ar") == (None, ("privacy_claim",))


@pytest.mark.parametrize("rows,cause", [
    ([aspect("a1", SOURCES["s1"], "s9")], "source_binding"),
    ([aspect("a1", SOURCES["s1"], "s1", "s1")], "source_binding"),
    ([aspect("wrong", SOURCES["s1"], "s1")], "aspect_coverage"),
    ([aspect("a1", SOURCES["s1"], "s1"), aspect("a1", SOURCES["s2"], "s2")], "aspect_coverage"),
    ([], "aspect_coverage"),
    ([aspect("a1", SOURCES["s1"], "s1", state="unknown")], "protocol"),
    ([aspect("a1", SOURCES["s1"], "s1", state="unconfirmed")], "protocol"),
])
def test_forged_aspect_or_source_and_invalid_status_do_not_pass(rows, cause):
    assert review(rows) == (None, (cause,))


def test_legacy_single_output_with_no_aspect_coverage_cannot_pass():
    old = {"status": "answered", "claims": [claim(SOURCES["s1"], "s1")]}
    assert reviewed_answer(old, (), SOURCES, BINDINGS, "en", aspects=ASPECTS, span_ids=SPANS) == (None, ("protocol",))


def test_private_reviewer_invention_cannot_reach_final_answer():
    (text, ids), checks = review([aspect("a1", "The student name: Hanan Example.", "s1")],
                                 aspects={"a1": "Renewal duration?"})
    assert not checks and ids == BINDINGS["s1"]
    assert text == SOURCES["s1"] + " [1]"


def test_combined_privacy_failure_preserves_earlier_independent_claim(monkeypatch):
    monkeypatch.setattr("university_api.pilot_answer_contract.reviewed_delivery_clear",
                        lambda text: SOURCES["s2"] not in text or SOURCES["s1"] not in text)
    rows = [aspect("a1", SOURCES["s1"], "s1"), aspect("a2", SOURCES["s2"], "s2")]
    (text, ids), checks = review(rows)
    assert not checks and ids == BINDINGS["s1"]
    assert text.startswith(SOURCES["s1"] + " [1]") and "I couldn’t confirm" in text
    assert SOURCES["s2"] not in text


@pytest.mark.parametrize("language,wording,expected", [
    ("ar", "Students can renew a library loan for fourteen days.", ("language",)),
    ("en", "يمكن للطلاب تجديد إعارة الكتب لمدة أربعة عشر يوماً في FOIT", ()),
    ("ar", "Faculty of Information Technology", ()),
    ("ar", "12–18 credit hours", ()),
    ("en", "كلية تقنية المعلومات", ()),
    ("ar", "يمكنك تقديم طلب لدى Faculty of Information Technology", ()),
])
def test_whole_answer_language_accepts_names_units_and_mixed_prose(monkeypatch, language, wording, expected):
    monkeypatch.setattr("university_api.pilot_answer_contract.reviewed_text_clear", lambda *_, **__: True)
    result, checks = review([aspect("a1", wording, "s1")], language=language)
    assert checks == expected and bool(result) == (not expected)
    if language == "en" and len(wording) > 50:
        assert result[0].startswith(SOURCES["s1"])


@pytest.mark.parametrize("status,expected", [(403, "gemini_http_403"), (429, "gemini_http_429"),
                                              (503, "gemini_http_503"), (418, "gemini_http_other")])
def test_verifier_http_failure_has_fixed_code_and_keeps_body_private(monkeypatch, status, expected):
    from io import BytesIO
    from urllib.error import HTTPError
    from university_api.gemini_review import GeminiReview, ProviderFailure

    from university_api.pilot_provider_policy import GEMINI_35_FLASH_LITE
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_35_FLASH_LITE)

    class Rejected:
        def open(self, request, *, timeout):
            raise HTTPError(request.full_url, status, "private test reason", {},
                            BytesIO(b"private test provider body"))

    verifier = GeminiReview(768, 2, grounded=True, opener=Rejected(), api_key="synthetic")
    with pytest.raises(ProviderFailure) as rejected:
        verifier({"semantic_answer": True, "language": "en", "question": "Academic policy.",
                  "evidence": [{"source_id": "s1", "text": SOURCES["s1"], "pdf_page": 3}],
                  "candidate_claims": [claim(SOURCES["s1"], "s1")]})
    assert rejected.value.code == "provider_unavailable" and rejected.value.diagnostic == expected
    assert "private" not in str(rejected.value) and "private" not in repr(rejected.value.__dict__)
    assert ProviderFailure("provider_output", diagnostic="private free-form text").diagnostic is None
