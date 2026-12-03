"""Regression set for enquiry shapes, never for hard-coded campus policies."""

import pytest

from university_api.pilot_attendance import attendance_evidence, attendance_relation
from university_api.pilot_procedure import registration_window
from university_api.pilot_question_intent import published_intent, review_aspects
from test_pilot_published_source_queries import TITLE, chunk, select


@pytest.mark.parametrize("question", [
    "Which fees are non-refundable if I formally withdraw from the university?",
    "Which fees are not refundable if I officially withdraw from the university?",
    "Which fees are nonrefundable after withdrawing from the university?",
    "Which fees are not refundable after withdrawal from the university?",
])
def test_refund_exclusion_is_not_a_positive_refund_or_an_unsupported_negation(question):
    evidence = [
        "After formal withdrawal from the university, the induction fee is not refundable.",
        "The accommodation deposit may be refunded following inspection.",
    ]
    intent = published_intent(question, evidence)
    assert intent and "Refund exclusions." in intent
    assert ("if " in intent) == (" if " in question)
    assert ("after " in intent) == (" after " in question)
    assert ("Formal status." in intent) == ("officially" in question or "formally" in question)
    assert list(review_aspects(intent).values()) == [
        "Which fees are not refundable in this situation? Distinguish those fees from any refundable fees."
    ]
    assert "Refund exclusions." not in published_intent("What fees are refundable after withdrawal from the university?", evidence)
    assert published_intent(question.replace("from the university", "from the university if Professor Doe signs"),
                            evidence) is None


@pytest.mark.parametrize(("question", "scope", "text"), [
    ("Which documents should I bring for an equipment booking?", "equipment",
     "Bookings for equipment require the identification card and a current training certificate."),
    ("What paperwork is required for laboratory orientation?", "laboratory",
     "Anyone attending laboratory orientation must bring an identification card and their signed safety form."),
    ("Which proof should I provide for class absence?", "absent",
     "Students who are absent from classes must submit written proof or supporting documentation."),
    ("What documents do I need to submit to justify missing a lecture?", "absence",
     "Students must substantiate their class absence with supporting documents and medical certificates."),
])
def test_document_objective_is_independent_of_policy_topic(question, scope, text):
    intent = published_intent(question, [text])
    assert intent and scope in intent
    assert len(review_aspects(intent)) == 1
    assert "Which supporting documents" in next(iter(review_aspects(intent).values()))


def test_proof_retrieval_gets_class_docs_not_exam_or_visa_documents():
    q = "What supporting paperwork should I show if I miss a lecture?"
    right = chunk("class", "A student must provide supporting documentation for class absence.", page=26)
    exam = chunk("exam", "A learner who misses an examination is required to provide a doctor's note.", page=13)
    visa = chunk("visa", "Students must provide documentation of class absence for visa approval.", page=14)
    assert attendance_relation(q) == "proof"
    assert attendance_evidence({c.id: c for c in (exam, visa, right)}, proof_only=True) == {"class": (right,)}
    assert select(q, [exam, visa, right]) == (right,)
    assert select(q + f" Please cite the page in the {TITLE.replace('International', 'Local')}.", [right]) == ()


@pytest.mark.parametrize(("question", "text", "topic"), [
    ("Could I make an appeal during the academic term?",
     "Students may submit an appeal within six weeks of the academic term.", "appeal"),
    ("Can I drop a subject during the semester?",
     "Students may add or drop subjects within seven days of the semester.", "subject"),
    ("Is dropping a course permitted during the semester?",
     "Students may add or drop courses within seven days of the semester.", "course"),
])
def test_permission_about_a_term_is_a_window_and_keeps_scope(question, text, topic):
    rule = chunk("period", text, page=25)
    distractor = chunk("processing", f"The office will process each {topic} request within three working days.", page=3)
    assert select(question, [distractor, rule]) == (rule,)
    intent = published_intent(question, [text])
    assert intent and "During academic term." in intent
    assert "Application window." in intent
    assert "Processing time." not in intent


def test_quantitative_requirement_is_not_two_goals_but_separate_question_is():
    evidence = ["Students must maintain 87% library induction attendance to borrow materials.",
                "The borrowing requirements include an orientation card."]
    first = "What percentage of library induction attendance do I need to maintain?"
    one = published_intent(first, evidence)
    assert list(review_aspects(one).values()) == ["What percentage or proportion does the source require or specify?"]
    separate = published_intent(first + " What are the borrowing requirements?", evidence)
    assert "Requirements or prerequisites?" in review_aspects(separate).values()


def test_scope_numbers_actor_privacy_and_negative_conditions_stay_intact():
    evidence = ["Students must present an orientation certificate for equipment rental after lab orientation."]
    base = "Which documents must I provide for equipment rental"
    for suffix in ("if my password is private?", "without approval from Abdul Example?",
                   "after 99 years?", "at an unknown campus in Lima?",
                   "unless my email is a@b.invalid?"):
        assert published_intent(f"{base} {suffix}", evidence) is None
    assert published_intent(f"{base} after lab orientation?", evidence) != published_intent(
        f"{base} without lab orientation?", evidence)


def test_definition_can_find_an_exact_public_subject_absent_from_intent_catalog():
    rule = chunk("definition", "Provisional registration means a conditional booking for the academic term.", page=27)
    nearby = chunk("passing", "The academic office opens for provisional registration at nine.", page=3)
    q = "What counts as provisional registration?"
    assert rule in select(q, [nearby, rule])
    intent = published_intent(q, [rule.wording("en")])
    assert intent and "Definition." in intent
    assert published_intent(q.replace("provisional registration", "Professor Doe's conduct"),
                            [rule.wording("en")]) is None


def test_new_permission_route_cannot_replace_a_condition_or_second_objective_with_a_window():
    assert registration_window("Can I drop a subject during the semester?")
    assert not registration_window("Can I drop a subject during the semester without approval?")
    assert not registration_window("Can I drop a subject during the semester? What form is required?")
