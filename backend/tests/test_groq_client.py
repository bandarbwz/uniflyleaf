"""Offline transport checks; no real keys or provider calls."""

import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from university_api.groq_client import GroqClient, GroqError, NoRedirect


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_testfixture")
    obj = GroqClient()
    obj.opener = Mock()
    return obj


def test_missing_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(GroqError, match="Missing"):
        GroqClient()


def test_success(client):
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]}
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    assert client.complete([{"role": "user", "content": "Hello"}]) == "OK"
    assert client.opener.open.call_args.kwargs["timeout"] == 30


@pytest.mark.parametrize("code", [401, 403, 429, 500, 302])
def test_redacted_errors_without_retry(client, code):
    client.opener.open.side_effect = HTTPError("hidden", code, "SECRET", {}, None)
    with pytest.raises(GroqError) as caught:
        client.complete([{"role": "user", "content": "Hello"}])
    assert "SECRET" not in str(caught.value)
    assert "gsk_" not in str(caught.value)
    assert client.opener.open.call_count == 1


def test_incomplete_output_rejected(client):
    payload = {"choices": [{"finish_reason": "length", "message": {"content": "half"}}]}
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    with pytest.raises(GroqError, match="incomplete"):
        client.complete([{"role": "user", "content": "Hello"}])


def test_input_budget_before_network(client):
    with pytest.raises(GroqError, match="input limit"):
        client.complete([{"role": "user", "content": "x" * 24001}])
    client.opener.open.assert_not_called()


def test_no_credential_redirect():
    assert NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.test") is None


def test_permission_reason_is_safe(client):
    payload = {"error": {"code": "model_permission_blocked_org", "message": "SECRET"}}
    client.opener.open.side_effect = HTTPError(
        "hidden", 403, "SECRET", {}, io.BytesIO(json.dumps(payload).encode())
    )
    with pytest.raises(GroqError, match="organization settings") as caught:
        client.complete([{"role": "user", "content": "Hello"}])
    assert "SECRET" not in str(caught.value)


def test_explicit_application_identity(client):
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]}
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    client.complete([{"role": "user", "content": "Hello"}])
    request = client.opener.open.call_args.args[0]
    assert request.get_header("User-agent") == "UniversityStudentAssistant/0.1"


def test_structured_contract_sent_and_budgeted(client):
    from university_api.response_contract import answer_schema
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    client.complete([{"role":"user","content":"test"}], json_schema=answer_schema(["source1"]))
    request = client.opener.open.call_args.args[0]
    sent = json.loads(request.data)
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert client.budget.entries[0][1] == len(request.data) + 512 + 256


@pytest.mark.parametrize("failure,reason", [
    (TimeoutError(), "provider_timeout"),
    (OSError(), "provider_network"),
    (HTTPError("hidden",401,"secret",{},None), "provider_auth"),
    (HTTPError("hidden",429,"secret",{},None), "rate_limit"),
])
def test_transport_preserves_only_safe_reason(client,failure,reason):
    client.opener.open.side_effect=failure
    with pytest.raises(GroqError) as caught:
        client.complete([{"role":"user","content":"private question"}])
    assert caught.value.category==reason and "private question" not in str(caught.value)
    assert client.opener.open.call_count==1


@pytest.mark.parametrize(
    "payload,detail",
    [
        ({"choices": [{"finish_reason": "length", "message": {"content": '{"status":'}}]}, "truncated"),
        ({"choices": [{"finish_reason": "stop", "message": {"content": ""}}]}, "empty_content"),
        ({"choices": [{"finish_reason": "stop", "message": {"content": None}}]}, "empty_content"),
        ({"choices": []}, "invalid_envelope"),
        ({"choices": [None]}, "invalid_envelope"),
        (["unexpected"], "invalid_envelope"),
    ],
)
def test_provider_output_details_are_safe_and_never_retried(client, payload, detail):
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    with pytest.raises(GroqError) as caught:
        client.complete([{"role": "user", "content": "private student question"}])
    assert caught.value.category == "provider_output"
    assert caught.value.detail == detail
    assert "private" not in str(caught.value)
    assert client.opener.open.call_count == 1


def test_complete_json_with_truncated_finish_is_still_rejected(client):
    payload = {"choices": [{"finish_reason": "length", "message": {"content": '{"status":"answer"}'}}]}
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    with pytest.raises(GroqError) as caught:
        client.complete([{"role": "user", "content": "test"}])
    assert caught.value.detail == "truncated"


def test_untrusted_provider_detail_is_not_logged():
    error = GroqError("Unavailable", "provider_output", "private payload")
    assert error.detail == ""



@pytest.mark.parametrize("reported", [None, "different-version", "unapproved/model"])
def test_guarded_inference_rejects_missing_or_wrong_model(client, reported):
    client.require_exact_response_model = True
    payload = {"choices": [{"finish_reason": "stop", "message": {"content": "unapproved answer"}}]}
    if reported:
        payload["model"] = reported
    client.opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
    with pytest.raises(GroqError) as caught:
        client.complete([{"role": "user", "content": "Hello"}])
    assert caught.value.category == "provider_output" and caught.value.detail == "model_identity"
    assert "unapproved answer" not in str(caught.value)
