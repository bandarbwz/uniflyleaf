"""Deterministic tests. No user records or external transport."""

from copy import deepcopy

import pytest

from university_api.pilot_grounding import approved_grounded_claims, verified_generated_claims

SOURCE = "11111111-0000-4000-8000-000000000002"
POLICY = "International students must submit Form C within 3 working days."
ARABIC = "يجب على الطلاب الدوليين تقديم النموذج C خلال ٣ أيام عمل."
VALID = {"claims": [{"source_id": SOURCE, "quote": POLICY, "text": ARABIC}]}
ALLOWED = {SOURCE: POLICY}
VERDICT = {"verdicts": [{"source_id": SOURCE, "supported": True, "complete": True, "correct_language": True}]}


@pytest.mark.parametrize("candidate,expected", [
    ("Students must pay RM200.", True), ("Students must pay USD200.", False),
    ("Students must pay 200.", False), ("Students may pay RM200.", False),
])
def test_prefix_currency_and_english_declarative_answer(candidate, expected):
    policy = "Students must pay RM200."
    raw = {"claims": [{"source_id": SOURCE, "quote": policy, "text": candidate}]}
    assert bool(verified_generated_claims(raw, {SOURCE:policy}, "en")) == expected


def test_arabic_student_language_claim_preserves_anchor_modality_scope_and_figures():
    locally_validated = verified_generated_claims(VALID, ALLOWED, "ar")
    assert locally_validated == ({"source_id": SOURCE, "text": ARABIC},)
    assert approved_grounded_claims(VERDICT, locally_validated) == locally_validated
    assert POLICY not in str(locally_validated)
    assert verified_generated_claims(VALID, ALLOWED, "en") == ()


@pytest.mark.parametrize("value", [
    ARABIC.replace("٣", "٤"),
    ARABIC.replace("الدوليين", "المحليين"),
    ARABIC.replace("أيام عمل", "أيام"),
    ARABIC.replace("يجب", "يمكن"),
    ARABIC + " اتصل بي على protected@example.invalid.",
    ARABIC + " <script>",
    ARABIC + " \u202e",
    "Students must submit Form C within 3 working days.",
])
def test_integrity_and_private_contact_rejected_before_reviewer(value):
    candidate = deepcopy(VALID)
    candidate["claims"][0]["text"] = value
    assert verified_generated_claims(candidate, ALLOWED, "ar") == ()


@pytest.mark.parametrize("key,change", [
    ("quote", POLICY + " Extra clause"), ("source_id", "elsewhere"), ("text", None)
])
def test_quote_and_source_identity_fail_closed(key, change):
    candidate = deepcopy(VALID)
    candidate["claims"][0][key] = change
    assert verified_generated_claims(candidate, ALLOWED, "ar") == ()


@pytest.mark.parametrize("key,change", [
    ("supported", False), ("complete", False), ("correct_language", False),
    ("supported", 1), ("source_id", "elsewhere")
])
def test_independent_reviewer_must_certify_each_dimension(key, change):
    actual = verified_generated_claims(VALID, ALLOWED, "ar")
    result = deepcopy(VERDICT)
    result["verdicts"][0][key] = change
    assert approved_grounded_claims(result, actual) == ()
