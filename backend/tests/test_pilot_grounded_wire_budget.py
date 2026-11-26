"""Database admission and provider admission must budget the identical grounded message."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from types import SimpleNamespace

import pytest

from university_api.gemini_review import GeminiReview, PilotGroq
from university_api.pilot_provider_policy import GEMINI_25_FLASH, GROQ_GPT_OSS_120B, guarded_token_estimate
from university_api.pilot_usage import PilotUsage


@pytest.mark.parametrize("provider_name,compact", [("groq", False), ("groq", True), ("gemini", False)])
def test_sql_counts_the_complete_utf8_wire_without_double_escaping(monkeypatch, provider_name, compact):
    monkeypatch.setenv("PILOT_USAGE_WORKER_SECRET", "x" * 40)
    monkeypatch.setenv("PILOT_GROQ_MODEL", GROQ_GPT_OSS_120B)
    monkeypatch.setenv("PILOT_GEMINI_MODEL", GEMINI_25_FLASH)
    observed = []
    class Transport:
        def open(self, request, *, timeout):
            observed.append(request.data)
            output = '{"claims":[]}' if provider_name == "groq" else '{"verdicts":[]}'
            groq = {"model": GROQ_GPT_OSS_120B, "choices": [{"finish_reason": "stop", "message": {"content": output}}],
                    "usage": {"total_tokens": 80}}
            gemini = {"modelVersion": GEMINI_25_FLASH, "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": output}]}}],
                "usageMetadata": {"totalTokenCount": 80}}
            body = BytesIO(json.dumps(groq if provider_name == "groq" else gemini).encode())
            body.headers = {}
            return body

    source = {"source_id": "s1", "pdf_page": 2, "text": "Students must reserve study rooms before using them."}
    if provider_name == "groq":
        adapter = PilotGroq(768, 4, grounded=True, opener=Transport(), api_key="gsk_LocalOnly")
        payload = {"question": "Study room booking.", "evidence": [source], "language": "ar", "compact": compact}
    else:
        adapter = GeminiReview(768, 4, grounded=True, opener=Transport(), api_key="local-only")
        text = "يجب حجز قاعة الدراسة قبل استخدامها. " * 40
        payload = {"language": "ar", "evidence": [source], "topics": ["Study room booking."],
                   "candidate_claims": [{"source_id": "s1", "text": text}]}
        assert guarded_token_estimate(len(json.dumps(payload, ensure_ascii=True).encode()), 768) > 16384

    charges = []
    usage = PilotUsage(SimpleNamespace(store=None, university="synthetic"))
    usage.reservation = "r"
    def rpc(action, **fields):
        charges.append((action, fields))
        return {"state": "dispatched", "not_after": (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat()}
    monkeypatch.setattr(usage, "call", rpc)
    usage.dispatch(provider_name, adapter, payload, ["s1"])
    assert len(observed) == 1
    assert charges[0][0] == "dispatch"
    assert charges[0][1]["p_tokens"] == guarded_token_estimate(len(observed[0]), 768)
    assert charges[0][1]["p_tokens"] <= (6500 if provider_name == "groq" else 16384)
    assert charges[1] == ("provider_result", {"p_id": "r", "p_provider": provider_name, "p_actual": 80})
