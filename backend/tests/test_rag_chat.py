"""Offline orchestration/citation tests; not a substitute for live answer review."""

import json
from unittest.mock import Mock

import pytest
from university_api.groq_client import GroqError
from university_api.rag_chat import RagConversation

PASSAGE = {"id": "cityu-p37-fixture", "pdf_page": 37,
           "quote": "all fees due for all semesters are paid in full."}


def draft():
    return {"status": "answer", "message": "", "claims": [
        {"id": PASSAGE["id"],
         "text": "All fees due for all semesters must be paid in full."}]}


def test_valid_citation_page_from_source():
    result = RagConversation.validate(draft(), {PASSAGE["id"]: PASSAGE})
    assert result["sources"][0]["pdf_page"] == 37
    assert "PDF p. 37" in result["text"]


@pytest.mark.parametrize("field,value", [("id", "invented"),
                                         ("text", ""), ("id", [])])
def test_fabricated_evidence_rejected(field, value):
    obj = draft()
    obj["claims"][0][field] = value
    with pytest.raises(GroqError):
        RagConversation.validate(obj, {PASSAGE["id"]: PASSAGE})


def test_context_and_original_query_retained():
    client, retrieval = Mock(), Mock()
    retrieval.search.return_value = [PASSAGE]
    clarification = {"status": "clarification", "claims": [],
                     "message": "Which degree level are you studying?"}
    client.complete.side_effect = [json.dumps(clarification), json.dumps(draft())]
    session = RagConversation(client, retrieval, Mock(read=Mock(return_value=[PASSAGE]), catalog=Mock(return_value=[])))
    session.ask("How much to pass a subject?")
    session.ask("undergradute")
    second_plan = client.complete.call_args_list[1].args[0][1]["content"]
    assert "How much to pass a subject?" in second_plan
    assert "Which degree level" in second_plan
    assert "undergradute" in second_plan
    assert any(call.args[0] == "undergradute" for call in retrieval.search.call_args_list)


def test_provider_failure_preserves_pending_context():
    client, retrieval = Mock(), Mock()
    retrieval.search.return_value = [PASSAGE]
    client.complete.side_effect = GroqError("Rate limited")
    session = RagConversation(client, retrieval, Mock(read=Mock(return_value=[PASSAGE]), catalog=Mock(return_value=[])))
    session.history = [{"role": "assistant", "content": "Which programme?"}]
    with pytest.raises(GroqError):
        session.ask("CS")
    assert session.history[0]["content"] == "Which programme?"
    assert session.turns == 1
    assert retrieval.search.called


def test_budget_prevents_network():
    client = Mock()
    session = RagConversation(client, Mock(), Mock())
    session.turns = 20
    with pytest.raises(GroqError, match="limit"):
        session.ask("visa renewal")
    client.complete.assert_not_called()


def test_malformed_answer_has_no_retry():
    client, retrieval = Mock(), Mock()
    retrieval.search.return_value = [PASSAGE]
    client.complete.return_value = 'not JSON'
    with pytest.raises(GroqError):
        RagConversation(client, retrieval).ask("visa renewal")
    assert client.complete.call_count == 1


def test_nonanswer_cannot_include_claims():
    obj = draft()
    obj["status"] = "unsupported"
    obj["message"] = "Unknown"
    with pytest.raises(GroqError):
        RagConversation.validate(obj, {PASSAGE["id"]: PASSAGE})


def test_refusal_cannot_smuggle_uncited_policy():
    result = RagConversation.validate({"status": "unsupported", "claims": [],
        "message": "It only mentions results release after tuition payment."}, {})
    assert "results release" not in result["text"]
    assert result["sources"] == []


def test_greeting_uses_no_resources():
    client, retrieval = Mock(), Mock()
    session = RagConversation(client, retrieval)
    session.history = [{"role": "assistant", "content": "Which programme?"}]
    assert session.ask("hey")["status"] == "clarification"
    client.complete.assert_not_called()
    retrieval.search.assert_not_called()
    assert session.turns == 0
    assert session.history[0]["content"] == "Which programme?"


def test_one_request_and_bounded_prompt():
    from university_api.rag_chat import MAX_PROMPT_BYTES, message_size
    client, retrieval = Mock(), Mock()
    retrieval.search.return_value = [PASSAGE]
    client.complete.return_value = json.dumps(draft())
    session = RagConversation(client, retrieval)
    session.ask("How much to sit the final exam?")
    assert client.complete.call_count == 1
    assert message_size(client.complete.call_args.args[0]) <= MAX_PROMPT_BYTES


def test_source_quote_is_resolved_without_model_transcription():
    obj = draft()
    result = RagConversation.validate(obj, {PASSAGE["id"]: PASSAGE})
    assert result["sources"][0]["quote"] == PASSAGE["quote"]
    assert "quote" not in obj["claims"][0]
