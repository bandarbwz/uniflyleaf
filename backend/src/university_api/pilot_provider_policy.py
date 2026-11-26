"""Offline provider cutoffs and conservative transport limits for the pilot."""

from datetime import datetime, timezone

# Google does not publish a timezone for the December 1 switchover. Stop
# before December 1 in every timezone rather than risk automatic rerouting.
GEMINI_25_FLASH_CUTOFF = datetime(2026, 11, 30, 10, tzinfo=timezone.utc)
GEMINI_25_FLASH = "gemini-2.5-flash"
GEMINI_35_FLASH_LITE = "gemini-3.5-flash-lite"
GROQ_GPT_OSS_120B = "openai/gpt-oss-120b"
PILOT_GEMINI_MODELS = frozenset({GEMINI_25_FLASH, GEMINI_35_FLASH_LITE})
GEMINI_RETIRED = frozenset({"gemini-2.5-flash-preview-09-2025"})

MAX_PROVIDER_PACKET_BYTES = 8192
GEMINI_TOKEN_PACKET_LIMIT = 16_384
GROQ_TOKEN_PACKET_LIMIT = 6_500
GROQ_TOKEN_MINUTE_LIMIT = 6_500
GROQ_TOKEN_RUN_LIMIT = 150_000
GROQ_PACKET_MINUTE_LIMIT = 5


def guarded_token_estimate(wire_bytes, output_tokens):
    return 2 * wire_bytes + output_tokens + 2048


def gemini_model_allowed(model, through=None):
    if not isinstance(model, str) or model in GEMINI_RETIRED or model.endswith("-latest"):
        return False
    if model != GEMINI_25_FLASH:
        return True
    return (datetime.now(timezone.utc) if through is None else through) < GEMINI_25_FLASH_CUTOFF
