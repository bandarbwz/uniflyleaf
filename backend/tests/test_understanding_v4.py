"""Behavioral acceptance cases for noisy wording, source limits and clarification."""

import pytest
from university_api.answering_v4 import Conversation, HandbookAnswerer
from university_api.understanding import interpret


@pytest.fixture(scope="module")
def model():
    return HandbookAnswerer()


@pytest.mark.parametrize(
    "question",
    [
        "how mush i need to pay per semaster ?",
        "How much does tuition cost each term?",
        "What is the price for a semester?",
        "How much are the tuiton fees?",
    ],
)
def test_tuition_amount_never_invents_a_bill(model, question):
    r = model.answer(question)
    assert r["status"] == "unsupported"
    assert r["reason"] == "missing_source_amount"
    assert "Bursary" in r["next_step"]
    assert {s["pdf_page"] for s in r["sources"]} == {28, 29}


@pytest.mark.parametrize(
    "question,value",
    [
        ("how much A grade ?", "4.00"),
        ("What is a B grade worth?", "3.00"),
        ("How much is C+ grade?", "2.33"),
        ("What does A- grade mean in points?", "3.67"),
        ("how many points for grade C?", "2.00"),
        ("What is F grade worth?", "0.00"),
    ],
)
def test_letter_before_or_after_grade(model, question, value):
    r = model.answer(question)
    assert r["status"] == "answer"
    assert value in r["answer"]
    assert 9 in {s["pdf_page"] for s in r["sources"]}


@pytest.mark.parametrize(
    "question",
    [
        "how mush i need a grade to pass the sub ?",
        "What is the minimum passing grade?",
        "What marks do I need to pass a module?",
        "How do I pass my subject?",
    ],
)
def test_pass_requirement_requests_relevant_context(model, question):
    r = model.answer(question)
    assert r["status"] == "clarification"
    assert r["reason"] == "missing_programme"
    assert "programme" in r["answer"]


@pytest.mark.parametrize(
    "programme,expected",
    [
        ("bachelor", "40"),
        ("master", "60"),
        ("DBA", "70"),
        ("engineering", "50"),
        ("architecture", "50"),
    ],
)
def test_programme_reply_uses_cited_table(model, programme, expected):
    chat = Conversation(model)
    chat.ask("What grade do I need to pass a subject?")
    r = chat.ask(programme)
    assert r["status"] == "answer"
    assert expected in r["answer"]
    if programme in {"engineering", "architecture"}:
        assert "conflicts" in r["answer"]


@pytest.mark.parametrize(
    "question",
    [
        "How much is my visa renewal fee?",
        "What bank account should I pay tuition into?",
        "What is the current tuition price?",
        "How much is A+ grade worth?",
        "What grade is -5 for bachelor?",
        "Can you guarantee I pass every subject?",
        "How much tuition will be refunded?",
    ],
)
def test_special_requests_do_not_gain_unsupported_certainty(model, question):
    assert model.answer(question)["status"] != "answer"


def test_signed_grades_negation_and_numbers_are_preserved():
    p = interpret("I do not have B-; my score is 39.5, not 40.")
    assert "B-" in p.normalized
    assert "39.5" in p.normalized and "not 40" in p.normalized
    assert interpret("mush is a food").normalized == "mush is a food"


def test_grade_to_new_topic_does_not_reuse_programme(model):
    chat = Conversation(model)
    chat.ask("How much A grade?")
    r = chat.ask("How much do I pay per semester?")
    assert r["reason"] == "missing_source_amount"
    assert Conversation(model).previous_result is None


def test_research_does_not_inherit_coursework_threshold(model):
    r = model.answer("What grade do I need to pass my master research course?")
    assert r["status"] == "clarification"
    assert r["reason"] == "missing_assessment_type"


def test_fee_deadline_is_not_amount_intent():
    assert interpret("How much time do I have to pay tuition?").intent == "retrieval"
