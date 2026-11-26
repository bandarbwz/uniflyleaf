"""Content-free diagnoses and exact evidence bindings before independent semantic review."""

import pytest

from university_api.pilot_grounding import approved_grounded_claims, inspect_generated_claims


def check(quote, candidate, *, language="ar"):
    row = {"source_id": "s1", "text": candidate}
    return inspect_generated_claims({"claims": [row]}, {"s1": quote}, language,
                                    bound_sources=True)


def test_ordinal_and_spelled_range_only_in_quantity_context():
    quote = "Semester 1 requests take 3 to 5 working days."
    text = "تستغرق طلبات الفصل الدراسي الأول من ثلاثة إلى خمسة أيام عمل."
    claims, reason = check(quote, text)
    assert claims == ({"source_id": "s1", "text": text},)
    assert reason == "draft_valid"
    for changed in (text.replace("خمسة", "ستة"), text.replace("الأول", "الثاني"),
                    text.replace("أيام عمل", "أيام"), text.replace("ثلاثة", "ثلاثة عشر")):
        assert not check(quote, changed)[0]


def test_first_in_ordinary_prose_is_not_evidence_of_semester_one():
    assert check("Semester 1 requires approval.", "الموافقه على البديل الأول من العميد.")[1] == "draft_quantity"


def test_a_natural_conditional_paraphrase_requires_all_independent_verdicts():
    quote = "Submit the application for requests meeting the published criteria."
    text = "قدّم الطلب إذا استوفى المعايير المنشورة."
    claims, reason = check(quote, text)
    assert reason == "draft_valid" and claims
    assert check("Submit the form if the criteria apply.", "قدم النموذج المنشور للجامعة.")[1] == "draft_policy_qualifier"
    for key in ("supported", "complete", "correct_language"):
        verdict = {"source_id": "s1", "supported": True, "complete": True, "correct_language": True}
        verdict[key] = False
        assert not approved_grounded_claims({"verdicts": [verdict]}, claims)
    assert not approved_grounded_claims({"verdicts": []}, claims)


@pytest.mark.parametrize("quote,text,reason", [
    ("Only registered students can apply.", "يمكن للطلبة تقديم الطلب.", "draft_policy_qualifier"),
    ("Do not submit more requests.", "يمكن تقديم طلبات أخرى.", "draft_policy_qualifier"),
    ("Class changes are not accepted.", "يمكن تقديم طلب تغيير الشعبة.", "draft_policy_qualifier"),
    ("Students must submit the form.", "يمكن للطلبة تقديم النموذج.", "draft_policy_qualifier"),
    ("The qualifying fee is USD 30.", "الرسوم المستحقة هي ٣٠ رينغيت.", "draft_date_currency"),
    ("Students may apply before 3 July.", "يمكن للطلبة التقديم قبل ٣ يناير.", "draft_date_currency"),
    ("Students must file the form.", "Students must file the form.", "draft_language"),
    ("Students must file the form.", "يجب إرسال النموذج إلى example@example.test.", "draft_unsafe_text"),
])
def test_different_material_rules_or_privacy_and_language_cannot_be_deferred(quote, text, reason):
    assert check(quote, text) == ((), reason)


def test_compact_candidate_cannot_control_or_forge_a_quote_or_repeat_an_id():
    allowed = {"s1": "Students may apply.", "s2": "Students may register."}
    row = {"source_id": "s1", "text": "Students may apply."}
    kwargs = {"bound_sources": True}
    for raw, expected in (([row], "draft_count"), ([row, row], "draft_source_binding"),
                          ([row, {**row, "source_id": "s3"}], "draft_source_binding"),
                          ([row, {**row, "source_id": "s2", "quote": "different"}], "draft_structure")):
        assert inspect_generated_claims({"claims": raw}, allowed, "en", **kwargs) == ((), expected)
    assert inspect_generated_claims({"claims": [{**row, "quote": "A different quotation."}]},
                                    {"s1": allowed["s1"]}, "en") == ((), "draft_quote_binding")


def test_credit_range_restated_in_student_language_requires_a_bound_identical_policy():
    from university_api.pilot_disclosure_privacy import candidate_clear
    source = "The total credit hours for full-time students are between 12 to 18 credit hours."
    text = "Full-time students normally take 12 to 18 credit hours."
    assert candidate_clear(text, source=source)
    for other in (None, source.replace("full-time", "part-time"), source.replace("18", "20"),
                  source + " Applicants must also submit a request."):
        assert not candidate_clear(text, source=other)
    assert not candidate_clear(text + " Email Pat at pat@example.invalid.", source=source)
    assert not candidate_clear(text.replace("students", "Alex Smith"), source=source)


def test_condition_with_approval_preserves_required_authority_and_refuses_opposing_claim():
    source = "Students are allowed to register for more credit hours in a semester, subject to approval from the Dean."
    text = "You may register for additional credit hours with approval from the Dean."
    assert check(source, text, language="en")[1] == "draft_valid"
    for other in (text.replace("with approval", "without approval"), text.replace(" with approval from the Dean", ""),
                  text.replace("the Dean.", "the Dean or without approval.")):
        assert check(source, other, language="en")[1] == "draft_policy_qualifier"


def test_qualifier_diagnostic_is_only_a_fixed_category_and_direction():
    from university_api.pilot_grounding import _MODIFIERS, _QUALIFIER_KINDS
    assert len(_QUALIFIER_KINDS) == len(_MODIFIERS)
    row = {"source_id": "private-id", "text": "Only students can submit a request."}
    allowed = {"private-id": "Students must submit a request."}
    diagnostic = {}
    assert inspect_generated_claims({"claims": [row]}, allowed, "en", bound_sources=True,
                                    diagnostics=diagnostic) == ((), "draft_policy_qualifier")
    assert diagnostic == {"missing": ["obligation"], "added": ["exclusivity"]}
    for text, reason in ((allowed["private-id"], "draft_valid"), ("Students must submit a request within 500 days.", "draft_quantity")):
        other = {}
        result = inspect_generated_claims({"claims": [{**row, "text": text}]}, allowed, "en",
                                          bound_sources=True, diagnostics=other)
        assert result[1] == reason and not other


def test_negative_independent_verdict_reports_only_fixed_failed_checks():
    from university_api.pilot_grounding import inspect_grounded_verdicts
    claims = ({"source_id": "private-source", "text": "Private content."},)
    verdict = {"source_id": "private-source", "supported": False, "complete": False, "correct_language": True}
    assert inspect_grounded_verdicts({"verdicts": [verdict]}, claims) == ((), ("incomplete", "unsupported"))
    for changes, expected in (({"source_id": "private-foreign"}, "source_binding"),
                              ({"supported": "unknown"}, "protocol")):
        assert inspect_grounded_verdicts({"verdicts": [{**verdict, **changes}]}, claims) == ((), (expected,))
    correct = {**verdict, "complete": True, "supported": True}
    assert inspect_grounded_verdicts({"verdicts": [correct]}, claims) == (claims, ())
