"""Only controlled facets and screened source vocabulary may describe a student question."""

import pytest

from university_api.pilot_question_intent import published_intent, review_aspect_label, review_aspects


STUDIO = ["Students must complete orientation before attending the studio workshop."]
LAB = ["Students may reserve laboratory equipment after training. Laboratory bookings require approval."]
LOANS = ["Students can renew books for 5 days after approval. An overdue book cannot be renewed."]
CREDIT = ["Full-time students take 12 to 18 credit hours. An overload requires the Dean's approval."]
REGISTRATION = ["FOIT accepts add and drop requests for a timetable clash. Processing takes 3 to 5 working days."]


def test_modal_with_other_subjects_and_explicit_period_keeps_the_query_anonymous():
    source = ["Credit hours for a full-time student are measured in each semester."]
    result = published_intent("How many credit hours can a full-time student take per semester?", source)
    assert result and "Quantity." in result and "Full-time." in result and "semester" in result
    assert result != published_intent("How many credit hours may a student take?", source)
    assert published_intent("Could students attend the workshop before completing orientation?", STUDIO)
    assert published_intent("Could students attend the workshop if Sarah approves?", STUDIO) is None


def test_new_publication_and_argument_order():
    forward = published_intent("Can I attend the studio workshop before completing orientation?", STUDIO)
    reverse = published_intent("Can I complete orientation before attending the studio workshop?", STUDIO)
    assert forward and reverse and forward != reverse
    assert "orientation" in forward.partition("before ")[2]
    assert "workshop" in reverse.partition("before ")[2]


def test_condition_and_exception_bind_to_their_object():
    with_condition = published_intent("Can I renew books if overdue?", LOANS)
    with_exception = published_intent("Can I renew books unless overdue?", LOANS)
    assert "if terms[overdue]" in with_condition
    assert "except terms[overdue]" in with_exception
    assert published_intent("Can I renew books if eligible for a secret award?", LOANS) is None
    assert published_intent("Can I renew books if?", LOANS) is None


def test_negative_phrase_and_omitted_argument_are_not_a_positive_request():
    affirmative = published_intent("Can I renew books after approval?", LOANS)
    negative = published_intent("Can I renew books without approval?", LOANS)
    assert affirmative and negative and affirmative != negative
    assert "without terms[approval]" in negative
    assert published_intent("Can I renew books without?", LOANS) is None


def test_arabic_asks_about_unregistered_topic_via_screened_public_concepts():
    positive = published_intent("هل يمكنني حجز معدات المختبر؟", LAB)
    assert positive and "Permission." in positive and "equipment" in positive and "laboratory" in positive
    assert published_intent("هل يمكنني حجز معدات المختبر بدون سرخاص؟", LAB) is None
    assert published_intent("هل يمكنني حجز معدات المختبر؟", LOANS) is None


@pytest.mark.parametrize("query", [
    "Can I renew books for 7 days?", "Can I renew books for 55512345678?",
    "Can I renew books for 05 May?", "Can I renew books for 3.5 days?",
    "Can I renew books if my password is confidential?", "Can I renew the quantum reactor?",
    "Can I renew books unless 王老师 agrees?", "Contact secret@example.invalid about books?",
])
def test_unbound_values_identifiers_and_unrepresentable_conditions_stay_local(query):
    assert published_intent(query, LOANS) is None


def test_disclosed_quantity_requires_matching_unit_and_value_in_screened_source():
    assert "5 day" in published_intent("Can I renew books for 5 days?", LOANS)
    assert published_intent("Can I renew books for 5 hours?", LOANS) is None


def test_detached_signature_never_enters_the_provider_description():
    result = published_intent("Can I renew books? My address is hidden@example.invalid", LOANS)
    assert result == published_intent("Can I renew books?", LOANS)
    assert result is not None and "hidden" not in result


def test_two_independent_facets_survive_with_short_descriptions():
    english = published_intent("How many credits am I supposed to take if I'm a full-time student? What if I want more?", CREDIT)
    arabic = published_intent("جدولي فيه مادتين بنفس الوقت، هل أقدر أقدم طلب إضافة وحذف من كلية تقنية المعلومات وكم يأخذ؟", REGISTRATION)
    assert english and "Quantity." in english and "Full-time." in english and "overload" in english
    assert arabic and "Timetable clash." in arabic and "FOIT" in arabic and "Processing time." in arabic
    assert "جدولي" not in arabic and "I'm" not in english
    assert max(len(english.encode()), len(arabic.encode())) < 180


def test_distinct_public_actor_and_request_owner_and_ambiguous_roles():
    rules = ["The faculty can approve the committee's request. The committee can review an appeal."]
    first = published_intent("Can the faculty approve the committee's request?", rules)
    second = published_intent("Can the committee approve the faculty's request?", rules)
    assert first and second and first != second
    assert "actor[faculty]" in first and "request-owner[committee]" in first
    assert "actor[committee]" in second and "request-owner[faculty]" in second
    assert published_intent("Can the committee and the faculty review the request?", rules) is None


def test_numeric_ranges_must_match_the_original_range_and_its_unit():
    evidence = ["Students may borrow books for 3 to 5 working days."]
    result = published_intent("Can I borrow books for 3–5 working days?", evidence)
    assert result and "3–5 working day" in result
    assert published_intent("Can I borrow books for 5–3 working days?", evidence) is None
    assert published_intent("Can I borrow books for 3–5 credits?", evidence) is None


def test_unrecognized_script_in_meaningful_clause_is_not_dropped():
    assert published_intent("Can I renew books without 李明 approval?", LOANS) is None


def test_unrelated_source_words_cannot_authorize_a_reconstructed_faculty_name():
    question = "How long does an add or drop request take for the faculty of orange books?"
    evidence = ["The faculty of arts accepts add or drop requests. Orange forms are used for books."]
    assert published_intent(question, evidence) is None


def test_review_objectives_keep_distinct_bilingual_subquestions():
    arabic = published_intent("جدولي فيه مادتين بنفس الوقت، هل أقدر أقدم طلب إضافة وحذف من كلية تقنية المعلومات وكم يأخذ؟", REGISTRATION)
    english = published_intent("How many credits am I supposed to take if I'm a full-time student? What if I want more?", CREDIT)
    assert review_aspects(arabic) == {
        "a1": "Does this situation qualify?", "a2": "Required action, form or route?",
        "a3": "Processing time and unit?",
    }
    assert review_aspects(english) == {"a1": "Usual amount or range and unit?", "a2": "Excess conditions and approval?"}


def test_review_objectives_follow_general_grammar_across_unseen_subjects():
    studio = published_intent("Can I attend the studio workshop before completing orientation?", STUDIO)
    books = published_intent("Can I renew books unless overdue?", LOANS)
    assert review_aspects(studio) == review_aspects(books) == {
        "a1": "Does this situation qualify?", "a2": "How does this condition apply?",
    }
    assert review_aspects("Quantity. terms[books] | Processing time. terms[returns]") == {
        "a1": "Usual amount or range and unit?", "a2": "Processing time and unit?",
    }
    assert review_aspects("Permission. terms[loans] | Processing time.") == {
        "a1": "Does this situation qualify?", "a2": "Processing time and unit?",
    }


def test_review_labels_are_localized_and_never_echo_an_unrecognized_string():
    supplied = "someone@example.invalid"
    goal = review_aspects("What color is the triangle?")["a1"]
    assert review_aspects(supplied) == {"a1": goal}
    assert review_aspect_label(supplied, "ar") == "هذه المعلومة"
    assert review_aspect_label("Processing time and unit?", "ar") == "المدة"
    assert review_aspect_label("Processing time and unit?", "en") == "the duration"


def test_compound_interrogatives_keep_their_meaning_before_the_modal_is_consumed():
    sources = ["The loans committee can approve a loan. Students can renew books."]
    assert review_aspects(published_intent("Who can approve a loan?", sources)) == {"a1": "Who approves?"}
    assert review_aspects(published_intent("How can I renew books?", sources)) == {"a1": "Required action, form or route?"}


def test_compound_graduation_followup_uses_the_prior_question_only_if_unambiguous():
    from university_api.pilot_question_intent import contextual_academic_query

    prior = "What is the minimum CGPA for graduation?"
    followup = "What other requirements do I need to complete?"
    assert contextual_academic_query(followup, prior) == "Graduation requirements. " + followup
    assert contextual_academic_query(followup, "") == followup
    assert contextual_academic_query(followup, prior + " Where is the library?") == followup
    separate = "What are the library requirements?"
    assert contextual_academic_query(separate, prior) == separate
