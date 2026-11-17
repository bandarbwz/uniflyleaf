"""Focused regressions from observed production failures; no external API calls."""

import json

import pytest
from university_api.groq_client import GroqError
from university_api.groq_v3 import generation_failure
from university_api.grounded_chat import CHOICE, GroundedChat, passages
from university_api.hybrid_retrieval import HybridRetriever, normalize_query


@pytest.fixture(scope="module")
def search():
    return HybridRetriever()


@pytest.mark.parametrize(
    "proposal", [None, "Your refund is guaranteed and has no conditions."]
)
def test_exact_refund_regression_keeps_verified_policy_and_its_conditions(search, proposal):
    question = "can we get the money back from uni after paying?"
    evidence, _ = GroundedChat(retriever=search).prepare(question, question)
    unit = next(unit for unit in evidence if unit["pdf_page"] == 32)
    key, quote = next(
        (key, quote) for key, quote in passages(unit).items()
        if quote.startswith("Refunds in Exceptional Circumstances")
    )
    draft = {
        "status": "answer", "selections": [key],
        "answers": [quote if proposal is None else proposal],
        "question": "", "search_query": "",
    }
    chat = GroundedChat(retriever=search)
    chat.validate(draft, evidence)
    result = chat._render(question, {"query": question, "repair": True}, draft, evidence)
    assert result["status"] == "answer"
    assert result["sources"] == [
        {"id": key, "pdf_page": 32, "quote": quote, "title": unit["title"]}
    ]
    assert "where a student would not otherwise be eligible" in result["text"]
    assert "at the discretion of Financial" in result["text"]
    assert "guaranteed" not in result["text"]


@pytest.mark.parametrize(
    "text",
    [
        "It depends on the fee. Which fee did you pay?",
        "Refunds are guaranteed. Which fee did you pay?",
        "Which fee did you pay, e.g. tuition or registration?",
        "Which fee did you pay, e.g. when adding a subject?",
    ],
)
def test_clarification_keeps_one_question_and_drops_unverified_intro(text):
    draft = {
        "status": "clarification", "selections": [], "answers": [],
        "question": text, "search_query": "",
    }
    chat = GroundedChat()
    chat.validate(draft, [])
    result = chat._render("I paid a fee.", {}, draft, [])
    assert result["status"] == "clarification" and result["sources"] == []
    assert result["text"].startswith("Which fee")
    assert "guaranteed" not in result["text"] and "depends" not in result["text"]


def test_invalid_clarification_identifies_the_rule_without_private_text():
    draft = {
        "status": "clarification", "selections": [], "answers": [],
        "question": "Which fee did you pay? When did you withdraw?", "search_query": "",
    }
    with pytest.raises(GroqError) as caught:
        GroundedChat().validate(draft, [])
    assert caught.value.rule == "clarification_question_count"
    assert "withdraw" not in str(caught.value)


@pytest.mark.parametrize("spelling", ["monay", "moany"])
def test_spelling_correction_reaches_the_governing_refund_policy(search, spelling):
    question = f"can i get the {spelling} back after paied for a uni ?"
    evidence, content = GroundedChat(retriever=search).prepare(question, question)
    assert any(30 <= unit["pdf_page"] <= 32 for unit in evidence)
    assert json.loads(content[-1]["content"])["conversation"][-1]["content"] == question


@pytest.mark.parametrize(
    "question", ["What is the overdue library fine?", "Can I add a subject?", "Does Mona study Monday?"]
)
def test_spelling_normalization_preserves_unrelated_words(question):
    assert normalize_query(question) == question


@pytest.mark.parametrize(
    "change,rule,field",
    [
        (lambda value: value.pop("answers"), "schema_required", "answers"),
        (lambda value: value.update(status="PRIVATE"), "schema_enum", "status"),
        (lambda value: value.update(answers=[123]), "schema_type", "answers"),
        (lambda value: value.update(PRIVATE_FIELD="PRIVATE"), "schema_extra", "root"),
    ],
)
def test_failed_generation_reports_only_known_schema_fields(change, rule, field):
    value = {
        "status": "clarification", "selections": [], "answers": [], "coverage": [],
        "question": "Which fee did you pay?", "search_query": "", "unresolved": "", "limit": "none",
    }
    change(value)
    diagnostic = generation_failure(json.dumps(value), CHOICE)
    assert diagnostic == (rule, field)
    assert "PRIVATE" not in str(diagnostic)


@pytest.mark.parametrize(
    "answers,rule",
    [
        ("PRIVATE", "answers_type"), ([], "answers_count"),
        ([123], "answer_item_type"), (["x" * 1601], "answer_item_size"),
    ],
)
def test_answer_diagnostics_distinguish_shape_count_type_and_size(answers, rule):
    unit = {"id": "rule", "title": "Test", "pdf_page": 1, "quote": "Students may borrow books."}
    draft = {
        "status": "answer", "selections": ["rule:1"], "answers": answers,
        "question": "", "search_query": "",
    }
    with pytest.raises(GroqError) as caught:
        GroundedChat().validate(draft, [unit])
    assert caught.value.rule == rule and caught.value.field == "answers"
    assert "PRIVATE" not in str(caught.value)


@pytest.mark.parametrize(
    "generation,rule",
    [
        ('{"status":', "schema_json"),
        (None, "schema_missing_generation"),
        ("x" * 16385, "schema_diagnostic_limit"),
    ],
)
def test_incomplete_failed_generations_are_not_recovered(generation, rule):
    assert generation_failure(generation, CHOICE) == (rule, "root")
