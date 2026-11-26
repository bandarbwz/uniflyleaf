"""Local scope cues distinguish programme entitlement from a generic definition."""

import pytest

from university_api.pilot_academic import needs_programme_context


@pytest.mark.parametrize(("question", "expected"), [
    ("Where can I find the Head of Programme entry for Robotics?", True),
    ("Which HOP listing should I consult for Industrial Design?", True),
    ("Who is the head of the program?", True),
    ("مين رئيس تخصصي؟", True),
    ("أَتواصل مع مَسؤول التخصّص فين؟", True),
    ("Siapa ketua program yang boleh saya hubungi?", True),
    ("我该联系哪位专业负责人？", True),
    ("When can I register for my intake?", True),
    ("What does HOP stand for?", False),
    ("What is the role of a head of programme?", False),
    ("Where is the university-wide HOP directory?", False),
    ("What are the library opening hours?", False),
    ("I hop twice and jump away.", False),
])
def test_programme_clarification_is_advisory_not_generic_office_term(question, expected):
    assert needs_programme_context(question) is expected


@pytest.mark.parametrize("question", [
    "What is the research registration checklist for my particular programme?",
    "Where is the enrolment form for our current intake?",
    "Do the assessment requirements apply to the Biomedical Engineering programme?",
    "What is the registration deadline for the diploma in business administration?",
    "What documents are needed under this programme?",
    "When is the deadline for the intake I joined?",
    "ايش متطلبات التسجيل في البرنامج اللي انا ادرس فيه؟",
    "هل فيه نموذج حذف واضافة لبرنامجي المعين؟",
    "متى مواعيد التسجيل لطالبات تخصص علوم البيانات؟",
    "وش متطلبات القبول في تخصص هندسة البرمجيات؟",
    "ما شروط التسجيل للبرنامج المحدد تبعي؟",
    "ما إجراءات التسجيل للبرنامج؟",
])
def test_affiliation_or_qualified_scope_requires_context_without_assigning_one(question):
    assert needs_programme_context(question)


@pytest.mark.parametrize("question", [
    "What are the university-wide enrolment dates for all programmes?",
    "What is the enrolment deadline regardless of programme?",
    "Do these registration rules apply across all faculties?",
    "What does the term faculty mean?",
    "What are the general registration dates?",
    "What is the definition of the Robotics programme?",
    "متى يفتح التسجيل لكل البرامج؟",
    "ايش شروط التسجيل لجميع التخصصات؟",
    "ما موعد التسجيل على مستوى الجامعة؟",
    "متى تفتح المكتبة؟",
    "أبغى أنقل لشعبة ثانية لأني أفضل وقتها، الكلية تقبل هذا السبب؟",
])
def test_general_denominator_and_unscoped_procedure_do_not_invent_profile_dependency(question):
    assert not needs_programme_context(question)
