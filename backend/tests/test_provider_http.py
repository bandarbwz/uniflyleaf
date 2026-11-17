"""Exercise HTTP, real retrieval, transport decoding and account storage without external calls."""

import io
import json
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from university_api import groq_client
from university_api.grounded_chat import GroundedChat, passages
from university_api.hybrid_retrieval import HybridRetriever
from university_api.private_chats import StudentChats
from university_api.serve_chat import ChatServer

QUESTION = "Are materials fees refundable?"


@pytest.fixture(scope="module")
def retrieval():
    return HybridRetriever()


@pytest.mark.parametrize(
    "mode,status,detail",
    [
        ("valid", 200, ""),
        ("truncated", 502, "truncated"),
        ("empty", 502, "empty_content"),
        ("invalid_json", 502, "invalid_json"),
        ("schema_error", 502, "provider_schema"),
        ("schema_valid_generation", 200, ""),
        ("schema_missing_inactive", 200, ""),
        ("schema_missing_coverage", 502, "provider_schema"),
        ("schema_invalid_enum", 502, "provider_schema"),
        ("schema_invalid_source", 502, "invalid_contract"),
        ("rate_limit", 429, ""),
    ],
)
def test_raw_provider_response_through_http_and_storage(
    monkeypatch, caplog, retrieval, mode, status, detail
):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_testfixture")
    monkeypatch.setenv("SUPABASE_URL", "https://storage.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "fixture")
    evidence, _ = GroundedChat(retriever=retrieval).prepare(QUESTION, QUESTION)
    unit, key, quotation = next(
        (unit, key, text)
        for unit in evidence
        for key, text in passages(unit).items()
        if text.startswith("Where a materials fee")
    )
    draft = {
        "status": "answer", "selections": [key], "answers": [quotation],
        "coverage": [{
            "request": QUESTION, "kind": "fact", "supported": True, "evidence": [key],
            "application": {"status": "general", "circumstances": [], "conditions": []},
        }],
        "limit": "none", "unresolved": "", "question": "", "search_query": "",
    }
    draft["responses"] = [{"source": key, "text": quotation}]
    for legacy in ("selections", "answers", "limit", "unresolved"):
        draft.pop(legacy)
    inner = json.dumps(draft)
    content = "" if mode == "empty" else '{"status":' if mode == "invalid_json" else inner
    envelope = {
        "choices": [{
            "finish_reason": "length" if mode == "truncated" else "stop",
            "message": {"content": content},
        }],
        "usage": {"prompt_tokens": 200, "completion_tokens": 400, "total_tokens": 600},
    }

    def response(*_args, **_kwargs):
        if mode.startswith("schema_") or mode == "rate_limit":
            error = {"code": "json_validate_failed", "message": "PRIVATE"}
            if mode != "schema_error":
                candidate = json.loads(inner)
                if mode == "schema_missing_inactive":
                    candidate.pop("search_query")
                if mode == "schema_missing_coverage":
                    candidate.pop("coverage")
                if mode == "schema_invalid_enum":
                    candidate["status"] = "PRIVATE_INVALID_VALUE"
                if mode == "schema_invalid_source":
                    candidate["responses"][0]["source"] = "unknown-source:1"
                error["failed_generation"] = json.dumps(candidate)
            raise HTTPError(
                "https://provider.invalid", 429 if mode == "rate_limit" else 400, "",
                {"retry-after": "120"},
                io.BytesIO(json.dumps({"error": error}).encode()),
            )
        stream = io.BytesIO(json.dumps(envelope).encode())
        stream.headers = {}
        return stream

    opener = Mock()
    opener.open.side_effect = response
    monkeypatch.setattr(groq_client, "build_opener", lambda *_args: opener)
    saved = []

    def storage(self, method, path, **kwargs):
        assert self.headers["Authorization"] == "Bearer fixture"
        if path == "/auth/v1/user":
            return {"id": "fixture-user"}
        quota = {"used": len(saved), "remaining": 10 - len(saved), "limit": 10}
        if path.endswith("/handbook_quota"):
            return quota
        if path.endswith("/save_handbook_turn"):
            saved.append(kwargs["json"])
            return {"used": len(saved), "remaining": 10 - len(saved), "limit": 10}
        if path == "/rest/v1/handbook_chats":
            return [{"id": saved[0]["cid"], "revision": 1}]
        if path == "/rest/v1/handbook_turns":
            return saved
        raise AssertionError((method, path))

    monkeypatch.setattr(StudentChats, "request", storage)
    with ChatServer(0) as server:
        server.retriever = retrieval
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def post(authorized):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            try:
                headers = {"Content-Type": "application/json"}
                if authorized:
                    headers["Authorization"] = "Bearer fixture"
                conn.request("POST", "/api/chat", json.dumps({"question": QUESTION}), headers)
                reply = conn.getresponse()
                return reply.status, json.loads(reply.read())
            finally:
                conn.close()

        try:
            assert post(False)[0] == 401
            opener.open.assert_not_called()
            actual_status, answer = post(True)
            assert actual_status == status
            assert opener.open.call_count == 1
            sent = json.loads(opener.open.call_args.args[0].data)
            assert sent["model"] == "openai/gpt-oss-120b"
            assert sent["max_completion_tokens"] == 2048
            assert sent["response_format"]["json_schema"]["strict"] is True
            assert {"status", "text", "sources", "conversation_id", "quota", "timing_ms"} <= answer.keys()
            if mode in {"valid", "schema_valid_generation", "schema_missing_inactive"}:
                assert answer["status"] == "answer" and "not refundable" in answer["text"]
                assert answer["sources"][0]["quote"] == quotation
                assert answer["sources"][0]["pdf_page"] == unit["pdf_page"]
                assert len(saved) == 1 and answer["quota"]["remaining"] == 9
                cid = saved[0]["cid"]
                restored = GroundedChat(retriever=retrieval)
                assert StudentChats("Bearer fixture").restore(restored, cid) == (cid, 1)
                assert restored.history[-2]["content"] == QUESTION
                assert restored.history[-1]["content"] == answer["text"]
            else:
                assert saved == [] and answer["quota"]["remaining"] == 10
                assert answer["status"] == "unavailable" and answer["sources"] == []
                assert answer["reason"] == (
                    "rate_limit" if mode == "rate_limit" else
                    "model_validation" if mode in {"invalid_json", "schema_invalid_source"} else "provider_output"
                )
                if detail:
                    assert "detail=" + detail in caplog.text
                if mode == "schema_invalid_enum":
                    assert "rule=schema_enum field=status" in caplog.text
                if mode == "schema_invalid_source":
                    assert "rule=source_membership" in caplog.text
                assert "PRIVATE" not in caplog.text + str(answer)
        finally:
            server.shutdown()
            thread.join()
