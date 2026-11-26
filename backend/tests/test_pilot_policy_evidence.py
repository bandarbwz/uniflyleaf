from dataclasses import replace

from university_api.pilot_policy_evidence import requirements_evidence
from university_api.pilot_question_intent import published_intent, review_aspects
from university_api.tenant_corpus import Chunk


TEXT = (
    "Graduation Requirements for Undergraduate Program: Students will be awarded a degree "
    "when they have fulfilled the following criteria: i.",
    "Completed the minimum credit requirement for the program.",
    "ii.Obtained an overall CGPA of not less than 2.00. iii.",
    "Fulfilled the program specific requirements.",
    "iv.",
    "Applied for graduation and approved by the University.",
    "v.",
    "Paid in full all financial obligations to the University.",
    "vi.",
    "Free from any pending disciplinary action.",
    "Graduation Requirements for Postgraduate Programme.",
)


def page():
    return tuple(
        Chunk("tenant", "handbook-source", 1, str(i), 18, "International handbook", "", "", "graduation",
              (text,) * 4, "managed_pdf", False, i + 20)
        for i, text in enumerate(TEXT)
    )


def test_complete_list_can_supply_graduation_question_without_assuming_degree_level():
    rows = page()
    selected = requirements_evidence(
        "What is the minimum CGPA for graduation, and what else is required to graduate?",
        (rows[0],), rows, "en",
    )
    assert selected.scope == "undergraduate"
    assert tuple(c.wording("en") for c in selected.chunks) == tuple(TEXT[i] for i in (1, 2, 3, 5, 7, 9))
    assert "Do not assume" in selected.intent
    assert set(review_aspects(selected.intent).values()) == {
        "Usual amount or range and unit?", "Requirements or prerequisites?",
    }


def test_requirements_never_cross_page_or_drop_a_condition():
    rows = page()
    for visible in (
        rows[:9] + rows[10:],
        rows[:9] + (replace(rows[9], page=19), rows[10]),
        rows[:9] + (replace(rows[9], external_restricted=True), rows[10]),
        rows[:9] + (replace(rows[9], translations=("Paid by Mira Rutherford.",) * 4), rows[10]),
        rows[:9] + (replace(rows[9], translations=("Submitted to student@example.edu.",) * 4), rows[10]),
        rows[:-1],
    ):
        assert requirements_evidence("What are graduation requirements?", rows[:1], visible, "en") is None


def test_no_inferred_postgraduate_or_individual_exception():
    rows = page()
    for question in (
        "What are the postgraduate graduation requirements?",
        "What are graduation requirements if I have a waiver?",
        "How do I register for the library?",
    ):
        assert requirements_evidence(question, rows[:1], rows, "en") is None


def test_normal_intro_and_citation_request_are_not_disclosed():
    passage = "If a student genuinely believes there may be an issue with their marks, follow the official procedure through the Examination Unit and apply for a rechecking of the examination paper."
    short = "How do I apply for rechecking of the examination paper through the Examination Unit?"
    full = "I'm an international student at Example University. " + short + " Please provide the official sources."
    base = published_intent(short, [passage])
    assert base
    assert published_intent(full, [passage]) == base
    assert published_intent(short + " My account number is 445599412.", [passage]) is None
