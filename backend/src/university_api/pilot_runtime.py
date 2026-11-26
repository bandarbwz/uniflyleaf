"""Fail-closed configuration and one-shot transport for normal Pilot inference."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from http.client import HTTPSConnection
from ipaddress import ip_address
import json
import os
import re
import socket
import ssl
from types import MappingProxyType
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

from university_api.groq_client import ENDPOINT as GROQ_ENDPOINT, NoRedirect
from university_api.pilot_provider_contract import ProviderFailure
from university_api.pilot_provider_policy import (
    GEMINI_35_FLASH_LITE, GEMINI_TOKEN_PACKET_LIMIT, GROQ_GPT_OSS_120B,
    GROQ_TOKEN_PACKET_LIMIT, MAX_PROVIDER_PACKET_BYTES, guarded_token_estimate,
)
from university_api.private_chats import AccountError


HOSTS = MappingProxyType({"groq": "api.groq.com", "gemini": "generativelanguage.googleapis.com"})
MODELS = MappingProxyType({"groq": GROQ_GPT_OSS_120B, "gemini": GEMINI_35_FLASH_LITE})
PACKET_LIMITS = MappingProxyType({"groq": GROQ_TOKEN_PACKET_LIMIT, "gemini": GEMINI_TOKEN_PACKET_LIMIT})


def _configuration_error():
    # Neither exception arguments nor startup logs may carry a setting value.
    return RuntimeError("Invalid or incomplete Pilot application AI configuration.")


def _setting(environment, name, fallback, maximum):
    value = environment.get(name, str(fallback))
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,4}", value):
        raise _configuration_error()
    parsed = int(value)
    if not 1 <= parsed <= maximum:
        raise _configuration_error()
    return parsed


@dataclass
class _Dispatch:
    provider: str
    digest: bytes
    deadline: datetime
    tokens: int
    used: bool = False


class _PinnedHTTPSHandler(HTTPSHandler):
    """Use only the resolved public address and retain the provider's TLS identity."""

    def __init__(self, runtime, provider):
        self.runtime, self.provider = runtime, provider
        super().__init__(context=ssl.create_default_context())

    def https_open(self, request):
        runtime, name = self.runtime, HOSTS[self.provider]

        class Connection(HTTPSConnection):
            def connect(self):
                if self.host != name or self.port != 443 or self._tunnel_host is not None:
                    raise OSError("Provider endpoint is unavailable.")
                scope = runtime._network_scope.get()
                if scope is None or scope[0] != name:
                    raise OSError("Provider endpoint is unavailable.")
                error = None
                for family, kind, protocol, _, address in socket.getaddrinfo(
                    name, 443, type=socket.SOCK_STREAM
                ):
                    try:
                        ip = ip_address(address[0])
                        if address[1] != 443 or not ip.is_global or ip.is_multicast:
                            continue
                    except ValueError:
                        continue
                    scope[1].add(address[:2])
                    stream = socket.socket(family, kind, protocol)
                    try:
                        # Retrying a connection here never resends an HTTP
                        # request: no request bytes have been written yet.
                        remaining = runtime._remaining(scope[2])
                        stream.settimeout(min(self.timeout, remaining))
                        stream.connect(address)
                        stream.settimeout(min(self.timeout, runtime._remaining(scope[2])))
                        stream = self._context.wrap_socket(stream, server_hostname=name)
                        # The SQL deadline controls when the packet may start,
                        # not the separately configured response read timeout.
                        runtime._remaining(scope[2])
                        stream.settimeout(self.timeout)
                        self.sock = stream
                        return
                    except BaseException as exc:
                        stream.close()
                        if not isinstance(exc, OSError):
                            raise
                        error = exc
                raise OSError("Unable to connect to the verified provider endpoint.") from error

        return self.do_open(Connection, request, context=self._context)


class _ApplicationOpener:
    def __init__(self, runtime, provider):
        self.runtime, self.provider = runtime, provider
        self.url = (GROQ_ENDPOINT if provider == "groq"
                    else f"https://{HOSTS['gemini']}/v1beta/models/{runtime.models[provider]}:generateContent")
        self.transport = (runtime._transport_factory(provider) if runtime._transport_factory is not None else
                          build_opener(ProxyHandler({}), _PinnedHTTPSHandler(runtime, provider), NoRedirect()))

    def open(self, request, *, timeout):
        runtime, name = self.runtime, self.provider
        lease = runtime._dispatch.get()
        if lease is None or lease.provider != name or lease.used:
            raise ProviderFailure("provider_configuration")
        # Even failed attempts cannot reuse a durable dispatch.
        lease.used = True
        packet = request.data
        if (request.full_url != self.url or request.get_method() != "POST"
                or not isinstance(packet, bytes) or not 0 < len(packet) <= MAX_PROVIDER_PACKET_BYTES
                or not compare_digest(sha256(packet).digest(), lease.digest)
                or type(timeout) not in (int, float) or not 0 < timeout <= runtime.timeouts[name]):
            raise ProviderFailure("provider_input_limit")
        try:
            body = json.loads(packet)
            tokens = (body["max_completion_tokens"] if name == "groq" else
                      body["generationConfig"]["maxOutputTokens"])
            if (name == "groq" and body["model"] != runtime.models[name]
                    or type(tokens) is not int or not 1 <= tokens <= runtime.tokens[name]
                    or guarded_token_estimate(len(packet), tokens) != lease.tokens
                    or lease.tokens > PACKET_LIMITS[name]):
                raise ValueError()
        except (ValueError, KeyError, TypeError, RecursionError):
            raise ProviderFailure("provider_input_limit") from None
        expected = ("Bearer " + runtime._credential_reader(name) if name == "groq"
                    else runtime._credential_reader(name))
        actual = request.get_header("Authorization" if name == "groq" else "X-goog-api-key", "")
        if not isinstance(actual, str) or not compare_digest(actual, expected):
            raise ProviderFailure("provider_configuration")
        runtime._remaining(lease.deadline)
        scope = runtime._network_scope.set((HOSTS[name], set(), lease.deadline))
        try:
            return self.transport.open(request, timeout=timeout)
        finally:
            runtime._network_scope.reset(scope)


class ApplicationRuntime:
    """Application provider configuration; no acceptance roster or question manifest."""

    models = MODELS

    def __init__(self, keys, worker, tokens, timeouts, *, transport_factory=None, clock=None):
        self._keys = MappingProxyType(dict(keys))
        self._worker = worker
        # Bind the operator's spend attestation to the exact configured account pair.
        self.keyset_digest = sha256(json.dumps([keys["groq"], keys["gemini"]],
            separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()
        self.tokens = MappingProxyType(dict(tokens))
        self.timeouts = MappingProxyType(dict(timeouts))
        self._transport_factory = transport_factory
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._dispatch = ContextVar("pilot_application_dispatch", default=None)
        self._network_scope = ContextVar("pilot_application_network_scope", default=None)

    @classmethod
    def from_environment(cls, *, environment=None, transport_factory=None, clock=None):
        settings = os.environ if environment is None else environment
        mode = settings.get("PILOT_RUNTIME_MODE", "development")
        if mode in {"development", "acceptance"}:
            return None
        if (mode != "application" or settings.get("PILOT_ALLOW_LIVE_PROVIDERS") != "true"
                or settings.get("PILOT_PROVIDER_MODE", "live") != "live"):
            raise _configuration_error()
        keys = {
            "groq": settings.get("GROQ_API_KEY", ""),
            "gemini": settings.get("GEMINI_API_KEY", ""),
        }
        worker = settings.get("PILOT_USAGE_WORKER_SECRET", "")
        if (settings.get("PILOT_GROQ_MODEL") != MODELS["groq"]
                or settings.get("PILOT_GEMINI_MODEL") != MODELS["gemini"]
                or not re.fullmatch(r"gsk_[A-Za-z0-9]{10,200}", keys["groq"])
                or not re.fullmatch(r"[!-~]{16,512}", keys["gemini"])
                or not re.fullmatch(r"[!-~]{32,256}", worker)):
            raise _configuration_error()
        return cls(
            keys, worker,
            {name: _setting(settings, f"PILOT_{name.upper()}_TOKENS", 768, 768) for name in HOSTS},
            {name: _setting(settings, f"PILOT_{name.upper()}_TIMEOUT", fallback, 30)
             for name, fallback in (("groq", 20), ("gemini", 12))},
            transport_factory=transport_factory, clock=clock,
        )

    def _credential_reader(self, provider):
        return self._keys[provider]

    def public_mode(self, store):
        try:
            result = store.rpc("pilot_ai_runtime_status", store.university, p_worker=self._worker,
                               p_keyset=self.keyset_digest)
        except AccountError:
            return "unknown"
        if (isinstance(result, dict) and result.get("enabled") is True
                and result.get("groq_model") == self.models["groq"]
                and result.get("gemini_model") == self.models["gemini"]):
            return "live"
        return "unknown"

    def authorize_evidence(self, store, evidence_ids):
        result = store.rpc("pilot_ai_runtime_evidence_allowed", store.university, p_worker=self._worker,
                           p_evidence=list(evidence_ids), p_keyset=self.keyset_digest)
        return isinstance(result, dict) and result.get("allowed") is True

    def opener(self, provider):
        if provider not in HOSTS:
            raise ProviderFailure("provider_configuration")
        return _ApplicationOpener(self, provider)

    def _remaining(self, deadline):
        remaining = (deadline - self._clock()).total_seconds()
        if remaining <= 0:
            raise ProviderFailure("provider_timeout")
        return remaining

    @contextmanager
    def permit_dispatch(self, provider, packet, deadline, estimated_tokens):
        if (provider not in HOSTS or not isinstance(packet, bytes)
                or not 0 < len(packet) <= MAX_PROVIDER_PACKET_BYTES
                or type(estimated_tokens) is not int or not 1 <= estimated_tokens <= PACKET_LIMITS[provider]
                or not isinstance(deadline, datetime) or deadline.tzinfo is None):
            raise ProviderFailure("provider_configuration")
        self._remaining(deadline)
        lease = _Dispatch(provider, sha256(packet).digest(), deadline, estimated_tokens)
        token = self._dispatch.set(lease)
        try:
            yield
        finally:
            self._dispatch.reset(token)

    def may_connect(self, event, args):
        scope = self._network_scope.get()
        if scope is None:
            return False
        if event == "socket.getaddrinfo":
            return args[:2] == (scope[0], 443)
        if event == "socket.connect":
            address = args[1]
            return isinstance(address, tuple) and address[:2] in scope[1]
        return False
