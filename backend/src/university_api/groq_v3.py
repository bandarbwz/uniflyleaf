"""Opt-in token-aware transport; baseline transport and evidence remain unchanged."""

import hashlib
import json
import math
import os
import re
import time
from collections import deque
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError

from university_api.groq_client import GroqClient, GroqError
from university_api.stage_timing import stage

ROOT = Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def tokenizer():
    """Use a locally cached pinned encoding; fail instead of downloading at chat time."""
    import tiktoken

    manifest = json.loads((ROOT / "configs/tokenizer-v3.json").read_text())
    for path, digest in manifest["files"].items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise GroqError("Local tokenizer checksum mismatch.")
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".cache/tokenizer")
    return tiktoken.get_encoding(manifest["encoding"])


def estimate(messages, definition, output):
    """Estimate serialized input plus output and chat-template margin, not byte count."""
    text = json.dumps({"messages": messages, "schema": definition}, ensure_ascii=False)
    return len(tokenizer().encode(text, disallowed_special=())) + output + 256


def duration(value):
    """Parse provider duration headers without interpreting arbitrary header text."""
    if not isinstance(value, str) or not re.fullmatch(r"(?:\d+(?:\.\d+)?(?:ms|s|m|h))+", value):
        return None
    return sum(
        float(n) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
        for n, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h)", value)
    )


class TokenBudget:
    """One client quota ledger plus observed organization headers; not production global storage."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.entries = deque()
        self.blocked_until = 0
        self.expected = 0
        self.remaining = None
        self.reset = 0
        self.requests = None
        self.request_reset = 0

    def reserve(self, unused_byte_count):
        now = self.clock()
        while self.entries and self.entries[0][0] <= now - 60:
            self.entries.popleft()
        if not 0 < self.expected <= 7400:
            raise ValueError("Request exceeds the local token ceiling.")
        wait = max(0, self.blocked_until - now)
        total = sum(x[1] for x in self.entries)
        if total + self.expected > 7400:
            # Compute the first expiry that actually frees enough room.
            for stamp, size in self.entries:
                total -= size
                if total + self.expected <= 7400:
                    wait = max(wait, stamp + 60 - now)
                    break
        if self.remaining is not None and now < self.reset and self.remaining < self.expected:
            wait = max(wait, self.reset - now)
        if self.requests == 0 and now < self.request_reset:
            wait = max(wait, self.request_reset - now)
        if wait > 0:
            raise ValueError(f"Please wait {math.ceil(wait)} seconds; no request sent.")
        self.entries.append((now, self.expected))
        if self.remaining is not None:
            self.remaining = max(0, self.remaining - self.expected)
        if self.requests is not None:
            self.requests = max(0, self.requests - 1)

    def cooldown(self, seconds):
        self.blocked_until = max(self.blocked_until, self.clock() + seconds)

    def observe(self, headers, usage):
        """Reconcile reservation with actual total tokens and provider remaining counters."""
        actual = usage.get("total_tokens")
        if type(actual) is int and actual >= 0 and self.entries:
            stamp, _ = self.entries.pop()
            self.entries.append((stamp, actual))
        now = self.clock()
        for stem, attr, reset_attr in [
            ("tokens", "remaining", "reset"),
            ("requests", "requests", "request_reset"),
        ]:
            raw = headers.get("x-ratelimit-remaining-" + stem)
            delay = duration(headers.get("x-ratelimit-reset-" + stem))
            if isinstance(raw, str) and raw.isdigit() and delay is not None:
                setattr(self, attr, int(raw))
                setattr(self, reset_attr, now + delay)


class GroqV3(GroqClient):
    """Reuse HTTPS/redaction/no-redirect protection; replace only budget measurement."""

    def __init__(self):
        super().__init__()
        self.budget = TokenBudget()
        self.last_usage = {}
        original = self.opener
        owner = self

        class Observed:
            def __init__(self, response):
                self.response = response

            def __enter__(self):
                self.stream = self.response.__enter__()
                return self

            def __exit__(self, *args):
                return self.response.__exit__(*args)

            def read(self, *args):
                with stage("groq_request"):
                    raw = self.stream.read(*args)
                try:
                    usage = json.loads(raw).get("usage", {})
                    owner.last_usage = {
                        k: usage[k]
                        for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                        if type(usage.get(k)) is int and usage[k] >= 0
                    }
                    owner.budget.observe(self.stream.headers, owner.last_usage)
                except (ValueError, AttributeError, TypeError):
                    pass
                return raw

        class Opener:
            def open(self, request, **kwargs):
                try:
                    with stage("groq_request"):
                        return Observed(original.open(request, **kwargs))
                except HTTPError as error:
                    if error.code != 400:
                        raise
                    # Provider messages can quote student text. Expose only known categories.
                    try:
                        detail = json.loads(error.read(8192)).get("error", {})
                        code = detail.get("code") if isinstance(detail, dict) else None
                    except (ValueError, AttributeError, OSError):
                        code = None
                    finally:
                        error.close()
                    label = {
                        "json_validate_failed": "Generated output failed provider validation.",
                        "context_length_exceeded": "Provider context limit exceeded.",
                        "invalid_json_schema": "Provider rejected the response schema.",
                    }.get(code if isinstance(code, str) else None)
                    raise GroqError(
                        "Groq request failed (HTTP 400)." + (" " + label if label else ""),
                        "provider_output" if code == "json_validate_failed" else "provider_request",
                        "provider_schema" if code == "json_validate_failed" else "",
                    ) from None

        self.opener = Opener()

    def complete(self, messages, max_tokens=1536, json_schema=None):
        self.budget.expected = estimate(messages, json_schema, max_tokens)
        self.last_usage = {}
        # Only the local reservation explicitly guarantees that no HTTP request was sent.
        # Hold the prepared messages, wait once, and submit the identical payload.
        try:
            return super().complete(messages, max_tokens=max_tokens, json_schema=json_schema)
        except GroqError as error:
            wait = re.fullmatch(r"Please wait (\d+) seconds; no request sent\.", str(error))
            if not wait or not 1 <= int(wait[1]) <= 65:
                raise
            print(
                f"Quota available in about {wait[1]} seconds. Your question is queued.", flush=True
            )
            with stage("quota_wait"):
                time.sleep(int(wait[1]))
            return super().complete(messages, max_tokens=max_tokens, json_schema=json_schema)
