"""Verify the real local HTTP contract, citations, context and error recovery."""

import json
from http.client import HTTPConnection
from threading import Thread

import pytest
from university_api.serve_chat import ChatServer


def test_followup_citation_and_service_failure(monkeypatch):
    # A missing provider credential is a reproducible real service failure.
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with ChatServer(0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def post(body):
            with_connection = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            try:
                with_connection.request(
                    "POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"}
                )
                response = with_connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                with_connection.close()

        try:
            code, first = post({"question": "What is the assessment fee?"})
            assert code == 200 and first["status"] == "clarification"
            cid = first["conversation_id"]
            code, other = post({"question": "hello"})
            assert other["conversation_id"] != cid
            code, failed = post({"question": "What are the appeal rules?", "conversation_id": cid})
            assert code == 503 and failed["status"] == "unavailable" and failed["sources"] == []
            code, second = post({"question": "special consideration", "conversation_id": cid})
            assert code == 200 and second["conversation_id"] == cid and "free" in second["text"]
            source = second["sources"][0]
            assert source["pdf_page"] == 35 and "free of charge" in source["quote"]
            assert source["document"] == "131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf"
            assert post({"question": "hello", "conversation_id": "unknown"})[0] == 404
            assert post({"question": ""})[0] == 400
        finally:
            server.shutdown()
            thread.join()


def test_http_failure_categories_are_safe_and_distinct(monkeypatch, caplog):
    from unittest.mock import Mock

    from university_api.groq_client import GroqError
    from university_api.grounded_chat import GroundedChat

    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    ask = Mock()
    monkeypatch.setattr(GroundedChat, "ask", ask)
    with ChatServer(0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for reason, code in [
                ("provider_auth", 503),
                ("rate_limit", 429),
                ("provider_timeout", 504),
                ("provider_network", 503),
                ("model_validation", 502),
                ("provider_output", 502),
                ("provider_http", 502),
                ("internal", 500),
            ]:
                ask.side_effect = (
                    RuntimeError("private detail")
                    if reason == "internal"
                    else GroqError("private detail", reason)
                )
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    conn.request(
                        "POST",
                        "/api/chat",
                        '{"question":"Hello?"}',
                        {"Content-Type": "application/json"},
                    )
                    response = conn.getresponse()
                    data = json.loads(response.read())
                    assert (
                        response.status == code
                        and data["status"] == "unavailable"
                        and data["sources"] == []
                    )
                    assert data.get("reason", data["error"]) == (
                        reason if code != 500 else "processing_failed"
                    )
                    assert "private detail" not in str(data)
                    assert (
                        f"category={reason}" in caplog.text and "private detail" not in caplog.text
                    )
                finally:
                    conn.close()
        finally:
            server.shutdown()
            thread.join()


def test_underspecified_refund_is_clarified_then_grounded_over_http(monkeypatch):
    from university_api.groq_v3 import GroqV3

    monkeypatch.setenv("GROQ_API_KEY", "gsk_testfixture")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    calls = []

    def complete(_self, messages, **_kwargs):
        payload = json.loads(messages[-1]["content"])
        calls.append(payload)
        if not payload["conversation"][-1]["content"].startswith("It was tuition"):
            return json.dumps({
                "status": "clarification", "selections": [], "answers": [],
                "question": "What did you pay for, and why are you requesting a refund?",
                "search_query": "",
            })
        key = next(
            key
            for unit in payload["evidence"]
            for key, quote in unit["passages"].items()
            if unit["title"] == "Table B, new students" and "80%" in quote
        )
        return json.dumps(
            {"status": "answer", "selections": [key], "question": "", "search_query": ""}
        )

    monkeypatch.setattr(GroqV3, "complete", complete)
    with ChatServer(0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def post(question, **context):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            try:
                conn.request(
                    "POST",
                    "/api/chat",
                    json.dumps({"question": question, **context}),
                    {"Content-Type": "application/json"},
                )
                response = conn.getresponse()
                assert response.status == 200
                return json.loads(response.read())
            finally:
                conn.close()

        try:
            question = "can i get the money back from the uni after paying ?"
            other = post("Could I still get a refund from my university if I already paid?")
            first = post(question)
            cid = first["conversation_id"]
            repeated = post(question, conversation_id=cid)
            assert len(calls) == 3
            for result in (other, first, repeated):
                assert result["status"] == "clarification" and result["sources"] == []
                assert "What did you pay for" in result["text"]
                assert "why are you requesting a refund" in result["text"]
            assert other["conversation_id"] != cid == repeated["conversation_id"]

            followup = "It was tuition. I am a new student withdrawing within 14 days of classes starting."
            answer = post(followup, conversation_id=cid)
            assert len(calls) == 4
            assert calls[-1]["conversation"][-3]["content"] == question
            assert answer["status"] == "answer"
            assert "80%" in answer["text"] and "discretionary" in answer["text"]
            assert {source["pdf_page"] for source in answer["sources"]} == {30, 31}
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("minutes", [20, 35])
def test_exam_applicability_from_raw_model_json_to_http(monkeypatch, minutes):
    from university_api.groq_v3 import GroqV3
    from university_api.rag_chat import parse_object

    monkeypatch.setenv("GROQ_API_KEY", "gsk_testfixture")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    fact = f"I reached the exam hall {minutes} minutes after the exam started."
    entry = "Does the handbook let me sit the exam"
    time = f"will I get those {minutes} minutes back?"
    requests = [entry, time] if minutes == 20 else [entry]
    kinds = ["permission", "consequence"] if minutes == 20 else ["permission"]
    question = f"{fact} " + (f"{entry}, and {time}" if minutes == 20 else f"{entry}?")
    calls = []
    selected = {}

    def complete(_self, messages, **_kwargs):
        payload = json.loads(messages[-1]["content"])
        evidence = {
            key: (quote, unit["pdf_page"])
            for unit in payload["evidence"]
            for key, quote in unit["passages"].items()
        }
        anchors = (
            ("within the first thirty (30) minutes", "no additional time will be given")
            if minutes == 20
            else ("arrive more than thirty (30) minutes",)
        )
        for anchor in anchors:
            key = next(key for key, pair in evidence.items() if anchor in pair[0])
            selected[key] = evidence[key]
        keys = list(selected)
        draft = {
            "status": "answer",
            "selections": keys,
            "answers": [selected[k][0] for k in keys],
            "coverage": [
                {
                    "request": request,
                    "kind": kind,
                    "supported": False,
                    "evidence": [key],
                    "application": {
                        "status": "not_established",
                        "circumstances": [fact],
                        "conditions": [],
                    },
                }
                for request, kind, key in zip(requests, kinds, keys, strict=True)
            ],
            "limit": "individual_decision",
            "unresolved": entry,
            "question": "",
            "search_query": "",
        }
        raw = json.dumps(draft)
        calls.append(raw)
        return raw

    monkeypatch.setattr(GroqV3, "complete", complete)
    with ChatServer(0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with_connection = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            try:
                with_connection.request(
                    "POST",
                    "/api/chat",
                    json.dumps({"question": question}),
                    {"Content-Type": "application/json"},
                )
                response = with_connection.getresponse()
                assert response.status == 200
                result = json.loads(response.read())
            finally:
                with_connection.close()
        finally:
            server.shutdown()
            thread.join()

    assert len(calls) == 1
    raw_draft = parse_object(calls[0])
    assert [row["application"]["status"] for row in raw_draft["coverage"]] == [
        "not_established"
    ] * len(requests)
    assert result["status"] == "answer"
    expected = (
        [
            (
                "Your reported time of 20 minutes meets the rule's “within 30 minutes” condition. "
                "You will be allowed to take the examination. [PDF p. 20]"
            ),
            "However, no additional time will be given to these students. [PDF p. 20]",
        ]
        if minutes == 20
        else [
            (
                "Your reported time of 35 minutes meets the rule's “more than 30 minutes” condition. "
                "You will not be allowed to take the examination. [PDF p. 20]"
            )
        ]
    )
    assert result["text"].splitlines() == expected
    assert {
        source["id"]: (source["quote"], source["pdf_page"]) for source in result["sources"]
    } == selected
    assert all(
        source["document"] == "131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf"
        for source in result["sources"]
    )
