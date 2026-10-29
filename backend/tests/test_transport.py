"""Exercise real HTTP behavior without loading the encoder in every unit test."""

import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest
from university_api import transport


@pytest.fixture
def connection(monkeypatch):
    monkeypatch.setattr(transport, "classify", lambda q: {"category": "Hostel", "answer": None})
    server = ThreadingHTTPServer(("127.0.0.1", 0), transport.ClassificationHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    yield client
    client.close()
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.mark.parametrize(
    "body",
    [
        b"null",
        b"[]",
        b"{}",
        b'{"question":1}',
        b'{"question":" "}',
        b'{"question":"x","extra":1}',
        b"broken",
        b"\xff",
    ],
)
def test_invalid_json_never_reaches_model(body, monkeypatch):
    with pytest.raises(ValueError):
        transport.parse_question(body)


def test_success_and_no_cache(connection):
    connection.request(
        "POST",
        "/api/classify",
        json.dumps({"question": "Hostel rules?"}),
        {"Content-Type": "application/json"},
    )
    response = connection.getresponse()
    assert response.status == 200
    assert response.getheader("Cache-Control") == "no-store"
    assert json.loads(response.read())["answer"] is None


def test_health_is_not_model_readiness(connection):
    connection.request("GET", "/api/classify")
    response = connection.getresponse()
    assert response.status == 200
    assert json.loads(response.read())["model_ready_verified"] is False


def test_wrong_content_type(connection):
    connection.request("POST", "/api/classify", "hello", {"Content-Type": "text/plain"})
    response = connection.getresponse()
    assert response.status == 415
    response.read()


def test_oversized_body(connection):
    connection.request("POST", "/api/classify", "x" * 20001, {"Content-Type": "application/json"})
    response = connection.getresponse()
    assert response.status == 413
    response.read()


def test_internal_error_is_redacted(connection, monkeypatch):
    def fail(question):
        raise RuntimeError("private filesystem details")

    monkeypatch.setattr(transport, "classify", fail)
    connection.request(
        "POST", "/api/classify", '{"question":"test"}', {"Content-Type": "application/json"}
    )
    response = connection.getresponse()
    assert response.status == 503
    assert b"private" not in response.read()
