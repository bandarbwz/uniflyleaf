"""Verify the real local HTTP contract, citations, context and error recovery."""

import json
from http.client import HTTPConnection
from threading import Thread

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
