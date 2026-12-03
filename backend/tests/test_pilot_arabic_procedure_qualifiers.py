"""Translation-level qualifier equivalences and opposing meanings. No inference or external transport."""

import pytest

from university_api.pilot_disclosure_privacy import candidate_clear
from university_api.pilot_grounding import approved_grounded_claims, inspect_generated_claims


def examine(quote, wording):
    return inspect_generated_claims({"claims": [{"source_id": "s1", "text": wording}]},
                                    {"s1": quote}, "ar", bound_sources=True)


@pytest.mark.parametrize("quote,wording", [
    ("The faculty only processes registration requests.", "لا تعالج الكلية إلا طلبات التسجيل."),
    ("Do not submit several requests during this period.", "يجب عدم تقديم طلبات متعددة خلال هذه الفترة."),
    ("Do not submit several requests during this period.", "يجب ألا تقدم طلبات متعددة خلال هذه الفترة."),
    ("Do not submit several requests during this period.", "يحظر تقديم طلبات متعددة خلال هذه الفترة."),
    ("Requests based on personal preferences are not accepted.", "لن تقبل طلبات التغيير بناء على التفضيلات الشخصية."),
    ("Requests based on personal preferences are not accepted.", "لن يتم قبول طلبات التغيير بناء على التفضيلات الشخصية."),
    ("Submit the form for issues that meet these criteria.", "يمكنك تقديم النموذج للمشكلة التي تندرج ضمن هذه المعايير."),
])
def test_public_procedure_translation_keeps_each_same_qualifier(quote, wording):
    claims, result = examine(quote, wording)
    assert claims and result == "draft_valid"
    assert candidate_clear(wording, source=quote)
    assert not approved_grounded_claims({"verdicts": [
        {"source_id": "s1", "supported": True, "complete": False, "correct_language": True}]}, claims)


@pytest.mark.parametrize("quote,wording", [
    ("The faculty only processes registration requests.", "تعالج الكلية طلبات التسجيل."),
    ("The faculty only processes registration requests.", "لا تقتصر الكلية على طلبات التسجيل."),
    ("The faculty only processes registration requests.", "لا تعالج الكلية طلبات التسجيل إلا إذا ورد النموذج."),
    ("Do not submit repeated requests.", "لا يمنع تقديم طلبات متعددة خلال هذه الفترة."),
    ("Do not submit repeated requests.", "لا يحظر تقديم طلبات متعددة خلال هذه الفترة."),
    ("Do not submit repeated requests.", "لا يجب عدم تقديم طلبات متعددة خلال هذه الفترة."),
    ("Do not submit repeated requests.", "تقديم الطلبات المتعددة غير ممنوع."),
    ("The requests are not accepted.", "يمكن قبول طلبات التغيير خلال هذه الفترة."),
    ("Submit the form for issues that meet these criteria.", "يمكن تقديم النموذج لهذه المشكلة."),
    ("Submit the form for issues that meet these criteria.", "يمكن تقديم النموذج للمشكلة التي لا تندرج ضمن هذه المعايير."),
])
def test_opposite_or_missing_qualifier_stays_outside_review(quote, wording):
    assert examine(quote, wording) == ((), "draft_policy_qualifier")


def test_qualifier_equivalence_never_permits_an_identity_or_direct_contact():
    quote = "The faculty only processes registration requests."
    text = "لا تعالج الكلية إلا طلبات التسجيل."
    for other in (text + " اسم الطالب: خالد.", text + " alice@example.test"):
        assert not candidate_clear(other, source=quote)

@pytest.mark.parametrize("original,translation,valid", [
    ("The faculty processes registration requests.", "لا تقتصر الكلية على طلبات التسجيل.", False),
    ("The faculty only processes registration requests.", "لا تقتصر الكلية على طلبات التسجيل.", False),
    ("The faculty is not limited to registration requests.", "لا تقتصر الكلية على طلبات التسجيل.", True),
    ("The faculty processes registration requests.", "تقديم الطلبات غير ممنوع.", False),
    ("Submitting applications is not prohibited.", "تقديم الطلبات غير ممنوع.", True),
    ("Submit the application if it meets the published criteria.", "قدم الطلب إذا لم يستوف المعايير المنشورة.", False),
    ("Submit the application if it does not meet the required criteria.", "قدم الطلب إذا استوفى المعايير المطلوبة.", False),
])
def test_expanded_scope_and_negated_eligibility_are_not_neutral(original, translation, valid):
    assert bool(examine(original, translation)[0]) is valid
