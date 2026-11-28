"""Fallback uses same-tenant complete policy facts, never guesses a missing clause."""
from dataclasses import replace

from university_api.pilot_evidence_recovery import recover_published_passages
from university_api.pilot_question_intent import published_intent, review_aspects
from university_api.tenant_corpus import Chunk, LANGUAGES


def clause(identifier, page, text, *, tenant="campus", version=1, kind="managed_pdf", restricted=False):
    return Chunk(tenant, "handbook", version, identifier, page, "Student Handbook",
                 "", identifier, "deadline", (text,) * len(LANGUAGES), kind, restricted)


def test_compound_policy_selects_related_clauses_only():
    procedure = clause("procedure", 7, "Students submit the academic appeal form to the Registrar.")
    timing = clause("timing", 7, "The academic appeal must be submitted within 5 days.")
    unrelated = clause("library", 11, "Return overdue library books within 14 days.")
    other = clause("other-campus", 7, "Students submit the academic appeal form to the Registrar.", tenant="other")
    old = clause("old", 7, "Students submit the academic appeal form to the Registrar.", version=2)
    private = clause("private", 7, "Students submit the academic appeal form to the Registrar.", restricted=True)
    q = "What is the procedure for an academic appeal, and what is the deadline?"
    found = recover_published_passages(q, (unrelated,), (other, old, private, unrelated, timing, procedure), "en",
                                       institution="Campus University")
    assert {c.id for c in found} == {"procedure", "timing"}
    intent = published_intent(q, [c.wording("en") for c in found])
    assert list(review_aspects(intent).values()) == ["Required action, form or route?", "Applicable deadline?"]


def test_question_scope_survives_and_interleaved_private_input_is_not_forwarded():
    source = ["Students withdraw from their studies by submitting a written request to the Registrar.",
              "A tuition refund may apply for withdrawal before the semester begins."]
    question = ("I want to withdraw from my current semester. What is the procedure, "
                "will I receive a tuition fee refund, and are there any deadlines or penalties I should be aware of?")
    result = published_intent(question, source)
    assert "Current semester." in result and "Tuition refund." in result
    assert len(review_aspects(result)) == 4
    assert published_intent(question.replace("my current semester", "my current semester if Fictional Person approves"),
                            source) is None


def test_normal_academic_periods_survive_when_passage_uses_short_form():
    source = ["The total credit hours for full-time students are between 12 to 18 credit hours."]
    for period in ("semester", "term", "academic year"):
        answer = published_intent(f"How many credit hours should a full-time student take per {period}?", source)
        assert answer and f"per {period}" in answer
    assert published_intent("How many credit hours should a full-time student take per 60 days?", source) is None


def test_recovery_checks_runner_up_rules_without_sending_private_neighbor_or_reranking():
    q = "Can students reserve the rehearsal studio?"
    primary = replace(clause("primary", 8, "Students may reserve the rehearsal studio."), full_manifest_position=10)
    condition = replace(clause("condition", 8, "However, the student's private booking contact is required.",
                               restricted=True), full_manifest_position=11)
    alternate = replace(clause("alternate", 9, "Students may reserve the rehearsal studio after safety training."),
                        document_id="procedures", full_manifest_position=5)
    wrong_tenant = replace(alternate, id="foreign", university_id="different")
    stale = replace(alternate, id="stale", version=2)
    bogus = replace(alternate, id="not-indexed")
    found = recover_published_passages(q, (primary,), (primary, condition, alternate, wrong_tenant), "en",
                                       candidates=(wrong_tenant, stale, bogus, alternate))
    assert found == (alternate,)


def test_recovery_retains_whole_adjacent_rule_and_exception_with_page_binding():
    q = "Can students rent books before safety orientation?"
    primary = replace(clause("primary", 8, "Students may rent library books before safety orientation."),
                      full_manifest_position=10)
    exception = replace(clause("exception", 8, "However, students must request approval for restricted library books."),
                        full_manifest_position=11)
    other_page = replace(exception, id="other-page", page=9)
    assert recover_published_passages(q, (primary,), (primary, other_page, exception), "en") == (primary, exception)


def test_recovery_never_substitutes_another_handbook_for_an_explicit_source():
    first = replace(clause("first", 6, "Students may rent library books after safety orientation."),
                    title="Example University International Student Handbook")
    second = replace(first, id="second", document_id="local", title="Example University Local Student Handbook")
    q = "Can students rent library books? Please cite the page in the International Student Handbook."
    assert recover_published_passages(q, (first,), (second, first), "en", candidates=(second,)) == (first,)
    assert recover_published_passages(q, (second,), (second,), "en", candidates=(first,)) == ()
