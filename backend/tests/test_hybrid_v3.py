"""Candidate safeguards and conversation behavior, not live answer accuracy."""

import json

import pytest
from university_api.evidence_v2 import EvidenceIndex
from university_api.groq_client import GroqError
from university_api.groq_v3 import TokenBudget, duration
from university_api.handbook_chat_v3 import HandbookChatV3, weighted_average


class Retrieval:
    """Use real verified sources with deterministic selection to isolate dialogue tests."""

    def __init__(self):
        self.by_id = EvidenceIndex().by_id
        self.queries = []

    def select(self, question, previous=""):
        self.queries.append((question, previous))
        return [EvidenceIndex.payload(self.by_id["u10-01"])]


class Client:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, messages, **kwargs):
        self.calls.append(messages)
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return json.dumps(value)


def response(status="answer", **changes):
    result = {
        "status": status,
        "claims": [
            {"text": "Use total grade points divided by total credits.", "sources": ["u10-01"]}
        ],
        "question": "",
        "reason": "none",
        "search_query": "",
    }
    result.update(changes)
    return result


@pytest.fixture
def retrieval():
    return Retrieval()


def test_one_call_and_locally_resolved_source(retrieval):
    client = Client(response())
    chat = HandbookChatV3(client, retrieval)
    answer = chat.ask("How is CGPA calculated?")
    assert len(client.calls) == 1
    assert answer["sources"][0]["quote"] == retrieval.by_id["u10-01"]["quote"]
    assert "[PDF p. 10]" in answer["text"]


def test_greeting_needs_no_model():
    assert HandbookChatV3().ask("hey")["status"] == "clarification"


def test_repair_has_two_call_ceiling(retrieval):
    repair = response("retrieve", claims=[], search_query="weighted grade points")
    client = Client(repair, repair)
    chat = HandbookChatV3(client, retrieval)
    assert chat.ask("What is the calculation?")["status"] == "unsupported"
    assert len(client.calls) == 2


def test_translation_resume_does_not_repeat_translation(retrieval):
    client = Client(
        {"query": "calculate CGPA"},
        GroqError("Please wait 5 seconds; no request sent."),
        response(),
    )
    chat = HandbookChatV3(client, retrieval)
    with pytest.raises(GroqError):
        chat.ask("كيف أحسب معدلي؟")
    assert chat.pending["repair"]
    assert chat.ask("كيف أحسب معدلي؟")["status"] == "answer"
    assert len(client.calls) == 3
    assert retrieval.queries == [("calculate CGPA", ""), ("calculate CGPA", "")]


def test_followup_and_correction_are_in_prompt(retrieval):
    client = Client(response("clarification", claims=[], question="Which programme?"), response())
    chat = HandbookChatV3(client, retrieval)
    chat.ask("What grade is needed to pass a subject?")
    chat.ask("No, computer science undergraduate")
    payload = json.loads(client.calls[-1][-1]["content"])
    assert payload["conversation"][-1]["content"] == "No, computer science undergraduate"
    assert payload["conversation"][-2]["content"] == "Which programme?"
    assert retrieval.queries[-1][1]
    chat.clear()
    assert chat.context_query("both") == ""


@pytest.mark.parametrize(
    "changes",
    [
        {"claims": [{"text": "Claim", "sources": ["invented"]}]},
        {"claims": []},
        {"question": "Uncited policy"},
        {"reason": []},
        {"claims": [{"text": "Claim u10-01", "sources": ["u10-01"]}]},
    ],
)
def test_reject_invalid_citations_and_shape(retrieval, changes):
    chat = HandbookChatV3(Client(response(**changes)), retrieval)
    with pytest.raises(GroqError):
        chat.ask("Calculate CGPA")
    assert chat.history == []


def test_arithmetic_and_source(retrieval):
    chat = HandbookChatV3(retriever=retrieval)
    assert weighted_average([(4, 3), (3, 2)]) == "3.60"
    result = chat.calculate("4:3,3:2")
    assert "3.60" in result["text"]
    assert "total grade points" in result["sources"][0]["quote"]
    for data in [[(5, 3)], [(3, 0)], [(float("nan"), 1)], []]:
        with pytest.raises(ValueError):
            weighted_average(data)


def test_budget_uses_actual_usage_and_header_reset():
    now = [0.0]
    budget = TokenBudget(clock=lambda: now[0])
    budget.expected = 6000
    budget.reserve(100000)
    budget.observe(
        {"x-ratelimit-remaining-tokens": "1000", "x-ratelimit-reset-tokens": "1m2s"},
        {"total_tokens": 1000},
    )
    with pytest.raises(ValueError, match="62 seconds"):
        budget.reserve(1)
    now[0] = 63
    budget.reserve(1)
    assert budget.entries[-1][1] == 6000


def test_small_requests_have_no_blanket_wait():
    budget = TokenBudget()
    budget.expected = 1000
    budget.reserve(999999)
    budget.reserve(999999)
    assert len(budget.entries) == 2
    budget.cooldown(10)
    with pytest.raises(ValueError, match="no request sent"):
        budget.reserve(0)


@pytest.mark.parametrize(
    "value,result", [("1m2s", 62), ("150ms", 0.15), ("2h", 7200), ("invalid", None), (None, None)]
)
def test_header_durations(value, result):
    assert duration(value) == result


def test_redundant_marker_only_if_already_cited(retrieval):
    good = response(claims=[{"text": "Use total credits. [u10-01]", "sources": ["u10-01"]}])
    chat = HandbookChatV3(Client(good), retrieval)
    assert chat.ask("Explain CGPA")["text"] == "Use total credits. [PDF p. 10]"
    bad = response(claims=[{"text": "Use total credits. [u13-02]", "sources": ["u10-01"]}])
    with pytest.raises(GroqError):
        HandbookChatV3(Client(bad), retrieval).ask("Explain CGPA")
