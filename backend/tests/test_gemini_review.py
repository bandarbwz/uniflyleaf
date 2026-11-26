"""Verify the pilot review adapter without external requests or real credentials."""

import io
import json
from types import SimpleNamespace
from urllib.error import URLError

import pytest

from university_api.gemini_review import (
    GeminiReview, ProviderFailure, configured_providers, evidence_payload, verified_ids,
)
from university_api.tenant_corpus import fixture_bundle

CITY = "10000000-0000-4000-8000-000000000001"
MERANTI = "10000000-0000-4000-8000-000000000002"


def test_mixed_evidence_is_rejected_before_provider():
    chunks = (fixture_bundle(CITY).chunks[0], fixture_bundle(MERANTI).chunks[0])
    with pytest.raises(ValueError, match="Mixed university"):
        evidence_payload(CITY, chunks, "en")


@pytest.mark.parametrize("output", [
    None, {"claims": None}, {"claims": [{}]}, {"claims": [{"source_id": [], "text": "Exact policy"}]},
    {"claims": [{"source_id": "allowed", "text": "Exact policy, plus invention"}]},
    {"claims": [{"source_id": "foreign", "text": "Exact policy"}]},
])
def test_model_agreement_is_not_evidence(output):
    assert verified_ids(output, {"allowed": "Exact policy"}) == ()


def test_gemini_request_contract_is_bounded_and_parsed_in_mock_transport(monkeypatch):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", "gemini-test")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-secret")
    seen = []

    class FixtureResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, size):
            assert size == 65537
            draft = json.dumps({"claims": []})
            return json.dumps({"candidates": [{"finishReason": "STOP",
                                               "content": {"parts": [{"text": draft}]}}]}).encode()

    def open_request(request, *, timeout):
        seen.append((request, timeout))
        return FixtureResponse()

    monkeypatch.setattr("university_api.gemini_review.build_opener", lambda *_: SimpleNamespace(open=open_request))
    assert GeminiReview(256, 5)({"language": "en", "evidence": []}) == {"claims": []}
    assert seen[0][1] == 5 and "synthetic-secret" not in seen[0][0].full_url
    assert json.loads(seen[0][0].data)["generationConfig"]["maxOutputTokens"] == 256


def test_transport_failure_does_not_return_provider_details(monkeypatch):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", "gemini-test")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-not-a-key")

    def fail(*args, **kwargs):
        raise URLError(TimeoutError("private synthetic data"))

    monkeypatch.setattr("university_api.gemini_review.build_opener", lambda *_: SimpleNamespace(open=fail))
    with pytest.raises(ProviderFailure, match="^provider_timeout$"):
        GeminiReview(256, 1)({})


def test_defaults_do_not_use_credentials_even_if_present(monkeypatch):
    monkeypatch.delenv("PILOT_PROVIDER_MODE", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_synthetic")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic")
    draft, reviewer = configured_providers()
    assert draft({"evidence": []}) == reviewer({"evidence": []}) == {"claims": []}



@pytest.mark.parametrize("reported,retired,accepted", [
    (None, False, False), ("gemini-3.5-flash-lite", False, False),
    ("gemini-test", True, False), ("gemini-test", False, True),
])
def test_grounded_review_checks_exact_reported_model(monkeypatch, reported, retired, accepted):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", "gemini-test")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-secret")
    decoded = {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":'{"verdicts":[]}'}]}}]}
    if reported:
        decoded["modelVersion"] = reported
    if retired:
        decoded["modelStatus"] = {"modelStage":"RETIRED"}
    mocked = SimpleNamespace(open=lambda *_args, **_kwargs: io.BytesIO(json.dumps(decoded).encode()))
    review = GeminiReview(256, 5, grounded=True, opener=mocked)
    if accepted:
        assert review({}) == {"verdicts":[]}
    else:
        with pytest.raises(ProviderFailure, match="^provider_output$"):
            review({})


_MODEL_MISSING = ("models/gemini-test is not found for API version v1beta, or is not supported for "
                  "generateContent. Call ListModels to see the list of available models and their supported methods.")


def _rpc_error(message, **fields):
    return json.dumps({"error": {"code": 404, "status": "NOT_FOUND", "message": message, **fields}}).encode()


@pytest.mark.parametrize("body,expected", [
    (_rpc_error(_MODEL_MISSING), "gemini_http_404_model_or_method"),
    (_rpc_error("models/gemini-test is not supported for generateContent."), "gemini_http_404_model_or_method"),
    (_rpc_error("models/gemini-test is not found for API version v1beta."), "gemini_http_404_model_or_method"),
    (_rpc_error(_MODEL_MISSING.replace("gemini-test", "gemini-other")), "gemini_http_404"),
    (_rpc_error(_MODEL_MISSING.replace("generateContent", "embedContent")), "gemini_http_404"),
    (_rpc_error(_MODEL_MISSING, status="PERMISSION_DENIED"), "gemini_http_404"),
    (_rpc_error(_MODEL_MISSING, code=403), "gemini_http_404"),
    (_rpc_error("private fixture", details=[{"reason": "MODEL_NOT_FOUND"}]), "gemini_http_404"),
    (_rpc_error("private fixture: " + _MODEL_MISSING), "gemini_http_404"),
    (_rpc_error(_MODEL_MISSING + " private fixture"), "gemini_http_404"),
    (_rpc_error(_MODEL_MISSING, extra="x" * 4097), "gemini_http_404"),
    (b'{"error": {"status": "NOT_FOUND"}}', "gemini_http_404"),
    (b'[]', "gemini_http_404"),
    (b"private fixture", "gemini_http_404"),
])
def test_verifier_model_404_requires_explicit_matching_evidence(monkeypatch, body, expected):
    from urllib.error import HTTPError

    monkeypatch.setenv("PILOT_GEMINI_MODEL", "gemini-test")
    response = io.BytesIO(body)

    def reject(request, *, timeout):
        raise HTTPError(request.full_url, 404, "private transport message", {}, response)

    review = GeminiReview(256, 2, opener=SimpleNamespace(open=reject), api_key="synthetic")
    with pytest.raises(ProviderFailure) as rejected:
        review({})
    assert vars(rejected.value) == {"code": "provider_unavailable", "diagnostic": expected}
    assert response.closed and rejected.value.__context__ is None
