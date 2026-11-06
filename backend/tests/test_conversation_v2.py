"""Behavior checks for the candidate, not a substitute for live source review."""

import copy
import json

import pytest
from university_api.conversation_v2 import (
    CHECK,
    DRAFT,
    GENERATE,
    PLAN,
    VERIFY,
    ConversationV2,
    PacedClient,
    messages,
    schema,
)
from university_api.evidence_v2 import EvidenceIndex
from university_api.groq_client import GroqError
from university_api.request_budget import RequestBudget


@pytest.fixture(scope="module")
def index():
    return EvidenceIndex()


def plan(goal="calculate credit weighted CGPA", facts=None):
    return {"goal": goal, "queries": [goal], "facts": facts or [], "unresolved": ""}


def draft(sid="u10-01"):
    return {
        "status": "answer",
        "message": "",
        "search_query": "",
        "claims": [
            {"text": "CGPA uses total grade points divided by total credits.", "sources": [sid]}
        ],
    }


def review(approve=True):
    return {
        "approved": approve,
        "message_safe": True,
        "addresses_goal": True,
        "checks": [{"claim": 0, "supported": approve, "reason": "Source formula checked."}],
    }


class FakeClient:
    """Use explicit outputs so tests exercise orchestration and rejection behavior."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def complete(self, content, **kwargs):
        self.requests.append((content, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return json.dumps(response)


def test_cited_answer_requires_three_stages(index):
    c = FakeClient([plan(), draft(), review()])
    s = ConversationV2(c, index)
    answer = s.ask("How can I calculate my CGPA?")
    assert answer["status"] == "answer"
    assert answer["sources"][0]["pdf_page"] == 10
    assert len(c.requests) == 3
    assert len(s.history) == 2


def test_citation_exists_but_semantic_review_rejects(index):
    c = FakeClient([plan(), draft(), review(False)])
    result = ConversationV2(c, index).ask("How can I calculate CGPA?")
    assert result["status"] == "unavailable"
    assert not result["sources"]
    assert "total grade points" not in result["text"]


def test_failed_review_resumes_without_repeating_paid_stages(index):
    c = FakeClient([plan(), draft(), GroqError("rate limit"), review()])
    s = ConversationV2(c, index)
    with pytest.raises(GroqError):
        s.ask("calculate CGPA")
    state = s.export_state()
    assert state["pending"]["stage"] == "verify"
    assert not s.history
    resumed = ConversationV2(c, index)
    resumed.restore(state)
    assert resumed.ask("calculate CGPA")["status"] == "answer"
    assert len(c.requests) == 4


def test_search_is_bounded_and_uses_new_query(index):
    search = {
        "status": "search",
        "message": "",
        "claims": [],
        "search_query": "grade points cumulative credit hours",
    }
    c = FakeClient([plan(), search, copy.deepcopy(search)])
    result = ConversationV2(c, index).ask("average my semesters")
    assert result["status"] == "unsupported"
    assert len(c.requests) == 3


def test_fabricated_fact_is_rejected(index):
    c = FakeClient(
        [
            plan(
                facts=[
                    {
                        "name": "programme",
                        "value": "engineering",
                        "user_quote": "I study engineering",
                    }
                ]
            )
        ]
    )
    with pytest.raises(GroqError, match="quotation"):
        ConversationV2(c, index).ask("What is the pass grade?")


def test_clear_does_not_reset_request_limit(index):
    s = ConversationV2(index=index)
    s.calls = 80
    s.clear()
    with pytest.raises(GroqError, match="80-request"):
        s.ask("What is CGPA?")


def test_review_must_cover_every_claim():
    assert not ConversationV2._check_review(review(), 2)
    malformed = review()
    malformed["checks"][0]["claim"] = True
    assert not ConversationV2._check_review(malformed, 1)


def test_unknown_citation_rejected():
    with pytest.raises(GroqError, match="Citation"):
        ConversationV2._validate_draft(draft("made-up"), [])


def test_source_scope_and_conflicts_survive(index):
    engineering = index.by_id["grade-engineering"]
    assert "45-49 marks | C- | 1.67 points | Fail" in engineering["table"]
    assert engineering["warnings"]
    penalty = next(u for u in index.units if u["pdf_page"] == 22 and u["title"] == "Penalty")
    assert "misconduct" in penalty["warnings"][0]
    assert "found guilty" in penalty["quote"]
    visitors = next(u for u in index.units if u["title"] == "7. VISITORS")
    assert "registration day only" in visitors["quote"]
    assert "weekends" in visitors["quote"]
    assert visitors["warnings"]


@pytest.mark.parametrize(
    "query,page",
    [
        ("weighted cumulative GPA calculate credits different semesters", 10),
        ("damaged furniture report hostel warden", 56),
        ("repeat failed subject undergraduate grade F", 14),
        ("visa student pass renewal application expires", 18),
        ("RM100 add drop submission registration form", 34),
        ("passport renewed release outstanding payment", 38),
        ("engineering C- marks pass grade", 9),
    ],
)
def test_goal_search_finds_primary_page(index, query, page):
    assert page in {e["pdf_page"] for e in index.select([query])}


def test_full_payload_fits_transport_budget(index):
    # Include schema and output allocation: prompt-only checks miss this overhead.
    for query in [
        "weighted CGPA credits",
        "renew visa student pass",
        "engineering pass grade",
        "hostel visitors",
        "add drop penalty",
    ]:
        evidence = index.select([query])
        for name, instruction, definition, payload in [
            (
                "generate",
                GENERATE,
                DRAFT,
                {
                    "question": query,
                    "goal": query,
                    "facts": [],
                    "unresolved": "",
                    "evidence": evidence,
                },
            ),
            (
                "review",
                VERIFY,
                CHECK,
                {"question": query, "goal": query, "draft": draft(), "evidence": evidence},
            ),
        ]:
            body = {
                "model": "openai/gpt-oss-120b",
                "messages": messages(instruction, payload),
                "max_completion_tokens": 1024,
                "response_format": {"type": "json_schema", "json_schema": schema(name, definition)},
            }
            assert len(json.dumps(body, ensure_ascii=False).encode()) + 1024 + 256 <= 7400


def test_pacing_waits_before_call_not_after_failure():
    now = [0.0]

    class Inner:
        model = "fake"
        budget = RequestBudget(clock=lambda: now[0])
        calls = 0

        def complete(self, *args, **kwargs):
            self.calls += 1
            raise GroqError("HTTP failure")

    inner = Inner()
    inner.budget.reserve(7300)
    client = PacedClient(
        inner, notify=lambda _: None, sleep=lambda seconds: now.__setitem__(0, now[0] + seconds)
    )
    with pytest.raises(GroqError, match="HTTP failure"):
        client.complete(messages("Check", {"question": "hello"}), json_schema=schema("p", PLAN))
    assert now[0] >= 60
    assert inner.calls == 1


def test_corrected_goal_and_actual_user_fact_reach_generation(index):
    corrected = plan(
        "mechanical engineering passing subject grade",
        facts=[
            {
                "name": "programme",
                "value": "mechanical engineering",
                "user_quote": "mechanical engineering",
            }
        ],
    )
    response = {
        "status": "clarification",
        "message": "Is this your overall subject grade?",
        "claims": [],
        "search_query": "",
    }
    audit = {"approved": True, "checks": [], "message_safe": True, "addresses_goal": True}
    c = FakeClient([corrected, response, audit])
    s = ConversationV2(c, index)
    s.history = [
        {"role": "user", "content": "general undergraduate"},
        {"role": "assistant", "content": "What programme are you studying?"},
    ]
    s.ask("I mean mechanical engineering")
    payload = json.loads(c.requests[1][0][-1]["content"])
    assert payload["facts"][0]["value"] == "mechanical engineering"
    assert "mechanical engineering" in payload["goal"]
    assert any(e["id"] == "grade-engineering" for e in payload["evidence"])


def test_last_completed_result_is_checkpointed(index):
    states = []
    s = ConversationV2(FakeClient([plan(), draft(), review()]), index)
    s.checkpoint = lambda: states.append(s.export_state())
    result = s.ask("calculate CGPA")
    assert states[-1]["completed"]["result"] == result
    assert states[-1]["pending"] is None


def test_old_provenance_survives_short_history_window():
    old = plan(
        facts=[{"name": "programme", "value": "engineering", "user_quote": "I study engineering"}]
    )
    ConversationV2._validate_plan(old, [{"role": "user", "content": "and the minimum?"}], old)


def test_table_conflict_includes_actual_companion_source(index):
    evidence = index.select(["engineering grade pass C-"], budget=2800)
    assert "grade-engineering" in {u["id"] for u in evidence}
    assert "u10-00" in {u["id"] for u in evidence}


def test_incomplete_or_untrusted_policy_message_is_not_displayed(index):
    response = {
        "status": "clarification",
        "message": "Everyone gets a free degree. Which one?",
        "claims": [],
        "search_query": "",
    }
    check = {"approved": False, "checks": [], "message_safe": False, "addresses_goal": False}
    s = ConversationV2(FakeClient([plan(), response, check]), index)
    result = s.ask("calculate CGPA")
    assert "free degree" not in result["text"]
    assert result["status"] == "unavailable"


def test_evaluation_resumes_middle_of_turn_without_repeating_stages(index, tmp_path, monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "candidate_eval_test", root / "work/evaluate-conversation-v2.py"
    )
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "id": "calculation",
                        "turns": ["calculate CGPA"],
                        "review_expectation": "Use the formula.",
                    }
                ]
            }
        )
    )
    (tmp_path / "evaluation").mkdir()
    (tmp_path / "evaluation/comparison-v1-manifest.json").write_text(
        json.dumps({"fixture_sha256": runner.base.digest(fixture)})
    )
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner.base, "FIXTURE", fixture)
    monkeypatch.setattr(runner, "identity", lambda: {"test": "fixed"})
    monkeypatch.setattr(runner, "EvidenceIndex", lambda: index)
    client = FakeClient([plan(), draft(), GroqError("temporary stop"), review()])
    monkeypatch.setattr(runner, "OfflineClient", lambda: client)
    monkeypatch.setattr(sys, "argv", ["evaluate", "--limit", "1"])
    assert runner.main() == 1
    assert runner.main() == 0
    assert len(client.requests) == 4
    report = json.loads((tmp_path / "outputs/evaluation/candidate-v2/offline.json").read_text())
    assert len(report["rows"]) == 1
    assert report["rows"][0]["result"]["status"] == "answer"
    assert len(report["rows"][0]["trace"]) == 3
