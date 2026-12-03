from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
from types import SimpleNamespace
from urllib.error import URLError
from urllib.request import Request

import pytest

from university_api import pilot_runtime
from university_api.gemini_review import approved_live_input, configured_providers, DisclosureWithheld
from university_api.pilot_provider_contract import ProviderFailure
from university_api.pilot_provider_policy import guarded_token_estimate
from university_api.pilot_runtime import ApplicationRuntime
from university_api.pilot_usage import PilotUsage, UsageError
from university_api.tenant_corpus import Chunk


SETTINGS = {
    "PILOT_RUNTIME_MODE": "application",
    "PILOT_ALLOW_LIVE_PROVIDERS": "true",
    "PILOT_GROQ_MODEL": pilot_runtime.MODELS["groq"],
    "PILOT_GEMINI_MODEL": pilot_runtime.MODELS["gemini"],
    "PILOT_USAGE_WORKER_SECRET": "local-fixture-worker-unique-identifier",
    "GROQ_API_KEY": "gsk_GroqFixtureKeyUnitTesting",
    "GEMINI_API_KEY": "GeminiFixtureKeyUnitTesting",
}
PAYLOAD = {
    "semantic_answer": True,
    "question": "Where can students borrow a library book?",
    "language": "en",
    "evidence": [{"source_id": "s1", "pdf_page": 1, "text": "Students can borrow books from the campus library."}],
    "unrelated_local_metadata": "private fixture session identifier",
}


@pytest.mark.parametrize("unset", ["PILOT_ALLOW_LIVE_PROVIDERS", "PILOT_GROQ_MODEL", "PILOT_GEMINI_MODEL",
                                  "GROQ_API_KEY", "GEMINI_API_KEY", "PILOT_USAGE_WORKER_SECRET"])
def test_application_requires_explicit_complete_configuration_without_echo(unset):
    settings = {key: value for key, value in SETTINGS.items() if key != unset}
    with pytest.raises(RuntimeError) as exc:
        ApplicationRuntime.from_environment(environment=settings)
    assert "configuration" in str(exc.value)
    assert all(secret not in str(exc.value) for secret in (
        SETTINGS["GROQ_API_KEY"], SETTINGS["GEMINI_API_KEY"], SETTINGS["PILOT_USAGE_WORKER_SECRET"],
    ))


@pytest.mark.parametrize("overrides", [
    {"PILOT_PROVIDER_MODE": "mock"}, {"PILOT_RUNTIME_MODE": "unknown"},
    {"GEMINI_API_KEY": "broken\r\nheader-value"}, {"PILOT_GROQ_MODEL": "unapproved"},
    {"PILOT_GROQ_TIMEOUT": "31"}, {"PILOT_GEMINI_TOKENS": "769"},
])
def test_application_rejects_malformed_or_mixed_modes(overrides):
    with pytest.raises(RuntimeError, match="configuration"):
        ApplicationRuntime.from_environment(environment=SETTINGS | overrides)


def test_modes_do_not_fall_back_to_unguarded_transport(monkeypatch):
    assert all(ApplicationRuntime.from_environment(environment={"PILOT_RUNTIME_MODE": mode}) is None
               for mode in ("development", "acceptance"))
    assert ApplicationRuntime.from_environment(environment={}) is None
    monkeypatch.setenv("PILOT_PROVIDER_MODE", "live")
    monkeypatch.setenv("PILOT_ALLOW_LIVE_PROVIDERS", "true")
    with pytest.raises(ProviderFailure, match="provider_configuration"):
        configured_providers()
    runtime = ApplicationRuntime.from_environment(environment=SETTINGS)
    with pytest.raises(ProviderFailure, match="provider_configuration"):
        configured_providers(application_runtime=runtime, live_run=object())


def test_policy_readiness_and_disclosure_use_bound_identity_and_worker_credential_digest():
    runtime = ApplicationRuntime.from_environment(environment=SETTINGS)
    called = []
    current = {"enabled": True, "groq_model": runtime.models["groq"], "gemini_model": runtime.models["gemini"]}

    def rpc(name, university, **params):
        called.append((name, university, params))
        return current if name == "pilot_ai_runtime_status" else {"allowed": True}

    store = SimpleNamespace(rpc=rpc, university="tenant")
    assert runtime.public_mode(store) == "live"
    chunk = Chunk(
        "tenant", "private-doc-identifier", 1, "private-chunk-identifier", 1,
        "Borrowing Guide", "book-borrowing", "loan", "routine",
        (PAYLOAD["evidence"][0]["text"],) * 4, "managed_instruction", external_restricted=False,
    )
    package, intent = approved_live_input(
        "tenant", [chunk], "en", None,
        question=PAYLOAD["question"] + " My email is hidden@example.invalid",
        application_runtime=runtime, store=store,
    )
    assert "library" in intent.lower() and "hidden" not in intent and "@" not in intent
    assert package[0]["source_id"] == chunk.id
    current["groq_model"] = "different"
    assert runtime.public_mode(store) == "unknown"
    digest = sha256(json.dumps([SETTINGS["GROQ_API_KEY"], SETTINGS["GEMINI_API_KEY"]],
                              separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
    assert all(row[1] == "tenant" and row[2]["p_keyset"] == digest for row in called)
    assert called[1] == ("pilot_ai_runtime_evidence_allowed", "tenant", {
        "p_worker": SETTINGS["PILOT_USAGE_WORKER_SECRET"], "p_keyset": digest, "p_evidence": [chunk.id],
    })
    with pytest.raises(DisclosureWithheld):
        approved_live_input("tenant", [replace(chunk, external_restricted=True)], "en", None,
                            question=PAYLOAD["question"], application_runtime=runtime, store=store)
    store.rpc = lambda *args, **kwargs: {"allowed": False}
    with pytest.raises(DisclosureWithheld):
        approved_live_input("tenant", [chunk], "en", None, question=PAYLOAD["question"],
                            application_runtime=runtime, store=store)


@pytest.mark.parametrize("provider", ["groq", "gemini"])
def test_application_dispatch_is_committed_before_real_adapter_and_uses_the_exact_wire(monkeypatch, provider):
    order, requests = [], []
    now = datetime.now(timezone.utc)
    payload = PAYLOAD | {"candidate_claims": []}

    if provider == "groq":
        verdict = {"claims": []}
        envelope = {"model": pilot_runtime.MODELS[provider], "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(verdict)}}],
            "usage": {"total_tokens": 200}}
    else:
        verdict = {"aspects": []}
        envelope = {"modelVersion": pilot_runtime.MODELS[provider], "candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(verdict)}]}}],
            "usageMetadata": {"totalTokenCount": 200}}

    def fake_open(request, *, timeout):
        order.append("egress")
        requests.append(request)
        assert timeout == runtime.timeouts[provider]
        assert runtime.may_connect("socket.getaddrinfo", (pilot_runtime.HOSTS[provider], 443))
        assert not runtime.may_connect("socket.connect", (None, ("8.8.8.8", 443)))
        response = BytesIO(json.dumps(envelope).encode())
        response.headers = {}
        return response

    runtime = ApplicationRuntime.from_environment(
        environment=SETTINGS, transport_factory=lambda _: SimpleNamespace(open=fake_open), clock=lambda: now,
    )
    draft, reviewer = configured_providers(application_runtime=runtime)
    adapter = draft if provider == "groq" else reviewer
    usage = PilotUsage(SimpleNamespace(store=None, university="tenant"), application_runtime=runtime)
    usage.reservation = "local-fixture"

    def rpc(action, **fields):
        order.append(action)
        if action == "dispatch_application":
            assert fields["p_model"] == runtime.models[provider]
            assert fields["p_keyset"] == runtime.keyset_digest
            assert fields["p_evidence"] == ["private-chunk"]
            assert fields["p_tokens"] == guarded_token_estimate(len(adapter.packet_bytes(payload)), 768)
        else:
            assert action == "provider_result" and fields["p_actual"] == 200
        return {"state": "dispatched", "not_after": (now + timedelta(seconds=18)).isoformat()}

    monkeypatch.setattr(usage, "call", rpc)
    # A DB denial commits no lease and egress is never attempted.
    with monkeypatch.context() as invalid:
        def blocked(*args, **kwargs):
            raise UsageError("provider_disclosure_withheld")
        invalid.setattr(usage, "call", blocked)
        with pytest.raises(UsageError, match="withheld"):
            usage.dispatch(provider, adapter, payload, ["private-chunk"])
    assert order == []
    with pytest.raises(ProviderFailure, match="provider_configuration"):
        adapter(payload)
    assert order == []
    assert usage.dispatch(provider, adapter, payload, ["private-chunk"]) == verdict
    assert order == ["dispatch_application", "egress", "provider_result"]
    assert requests[0].data == adapter.packet_bytes(payload)
    assert not any(secret in requests[0].data.decode() for secret in
                   ("private fixture session identifier", "private-chunk", SETTINGS["GROQ_API_KEY"], SETTINGS["GEMINI_API_KEY"]))
    assert not runtime.may_connect("socket.getaddrinfo", (pilot_runtime.HOSTS[provider], 443))


def test_dispatch_is_one_shot_and_does_not_allow_redirect_or_different_bytes():
    requests = []
    now = datetime.now(timezone.utc)
    runtime = ApplicationRuntime.from_environment(environment=SETTINGS, clock=lambda: now,
        transport_factory=lambda _: SimpleNamespace(open=lambda request, *, timeout: requests.append(request)))
    draft, _ = configured_providers(application_runtime=runtime)
    packet = draft.packet_bytes(PAYLOAD)
    deadline = now + timedelta(seconds=6)
    estimate = guarded_token_estimate(len(packet), 768)
    opener = runtime.opener("groq")

    def request(url=pilot_runtime.GROQ_ENDPOINT, data=packet):
        return Request(url, data=data, headers={"Authorization": "Bearer " + SETTINGS["GROQ_API_KEY"]})

    for wrong in (request("https://example.invalid/api"), request(data=packet + b" ")):
        with runtime.permit_dispatch("groq", packet, deadline, estimate):
            with pytest.raises(ProviderFailure, match="provider_input_limit"):
                opener.open(wrong, timeout=4)
            with pytest.raises(ProviderFailure, match="provider_configuration"):
                opener.open(request(), timeout=4)
    with pytest.raises(ProviderFailure, match="provider_timeout"):
        with runtime.permit_dispatch("groq", packet, now, estimate):
            pytest.fail("An expired lease must never arm the transport")
    assert requests == []
    with runtime.permit_dispatch("groq", packet, deadline, estimate):
        opener.open(request(), timeout=4)
        with pytest.raises(ProviderFailure, match="provider_configuration"):
            opener.open(request(), timeout=4)
    assert len(requests) == 1


def test_default_transport_never_connects_to_nonpublic_provider_dns(monkeypatch):
    runtime = ApplicationRuntime.from_environment(environment=SETTINGS)
    draft, _ = configured_providers(application_runtime=runtime)
    packet = draft.packet_bytes(PAYLOAD)
    request = Request(pilot_runtime.GROQ_ENDPOINT, data=packet, headers={
        "Authorization": "Bearer " + SETTINGS["GROQ_API_KEY"],
    })

    def resolve(host, port, **kwargs):
        assert runtime.may_connect("socket.getaddrinfo", (host, port))
        return [
            (pilot_runtime.socket.AF_INET, pilot_runtime.socket.SOCK_STREAM, 6, "", (address, 443))
            for address in ("127.0.0.1", "192.168.0.2", "224.0.0.1")
        ]

    monkeypatch.setattr(pilot_runtime.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(pilot_runtime.socket, "socket", lambda *args, **kwargs: pytest.fail("Unsafe DNS result"))
    with runtime.permit_dispatch("groq", packet, datetime.now(timezone.utc) + timedelta(seconds=10),
                                 guarded_token_estimate(len(packet), 768)):
        with pytest.raises(URLError):
            runtime.opener("groq").open(request, timeout=5)
    assert not runtime.may_connect("socket.getaddrinfo", (pilot_runtime.HOSTS["groq"], 443))
