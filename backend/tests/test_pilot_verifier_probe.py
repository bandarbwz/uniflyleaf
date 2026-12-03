"""A verifier change must pass the public challenge before any student question is sent."""

from io import BytesIO
import json
from types import SimpleNamespace

import pytest

from university_api.pilot_provider_contract import ProviderFailure
from university_api.pilot_answer_contract import review_span_id
from university_api.pilot_provider_policy import GEMINI_25_FLASH, GEMINI_35_FLASH_LITE
from university_api.pilot_verifier_probe import synthetic_probe_wire, verify_synthetic_capability


def fixture_runtime(monkeypatch, verdict, *, returned=GEMINI_35_FLASH_LITE):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_35_FLASH_LITE)
    requests = []

    def post(request, *, timeout):
        requests.append(request.data)
        assert timeout == 20
        assert request.full_url == ("https://generativelanguage.googleapis.com/v1beta/models/"
                                    + GEMINI_35_FLASH_LITE + ":generateContent")
        packet = json.loads(request.data)
        assert packet["generationConfig"]["maxOutputTokens"] == 512
        assert request.data == synthetic_probe_wire()
        payload = json.loads(packet["contents"][0]["parts"][0]["text"])
        assert set(payload) == {"intent", "language", "evidence", "claims", "aspects"}
        key = review_span_id("s1", 1, "The triangle in this puzzle is purple.")
        assert payload["evidence"] == {key: [1, "The triangle in this puzzle is purple."]}
        assert payload["claims"]["c1"]["sources"] == [key]
        assert payload["claims"]["c1"]["text"] == "It is yellow."
        response = {"modelVersion": returned, "candidates": [{"finishReason": "STOP",
                    "content": {"parts": [{"text": json.dumps(verdict)}]}}],
                    "usageMetadata": {"totalTokenCount": 89}}
        return BytesIO(json.dumps(response).encode())

    def credential(provider):
        assert provider == "gemini"
        return "fixture-only"

    return SimpleNamespace(models={"gemini": GEMINI_35_FLASH_LITE}, _credential_reader=credential,
                           opener=lambda _: SimpleNamespace(open=post)), requests


def verdict(text="It is purple.", source="s1", status="supported"):
    return {"aspects": [{"id": "a1", "state": status, "text": text, "citations": [
        review_span_id(source, 1, "The triangle in this puzzle is purple.")]}]}


@pytest.mark.parametrize("text", ["It is purple.", "The triangle is purple.", "The triangle in this puzzle is purple."])
def test_genuine_semantic_correction(monkeypatch, text):
    runtime, requests = fixture_runtime(monkeypatch, verdict(text))
    assert verify_synthetic_capability(runtime) is True
    assert len(requests) == 1


@pytest.mark.parametrize("reply", [verdict("It is yellow."), verdict("It is not purple."),
                                   verdict(status="partial"), verdict(source="s2"), {}, "yes"])
def test_a_model_that_merely_responds_does_not_pass(monkeypatch, reply):
    runtime, requests = fixture_runtime(monkeypatch, reply)
    with pytest.raises(ProviderFailure, match="provider_output"):
        verify_synthetic_capability(runtime)
    assert len(requests) == 1


def test_rejects_unapproved_model_before_transport_and_response_model_substitution(monkeypatch):
    runtime, requests = fixture_runtime(monkeypatch, verdict(), returned=GEMINI_25_FLASH)
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_25_FLASH)
    for action in (synthetic_probe_wire, lambda: verify_synthetic_capability(runtime)):
        with pytest.raises(ProviderFailure, match="provider_configuration"):
            action()
    assert requests == []
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_35_FLASH_LITE)
    with pytest.raises(ProviderFailure, match="provider_output"):
        verify_synthetic_capability(runtime)
    assert len(requests) == 1
