"""One public, immutable semantic check before releasing a new verifier to student traffic."""

import os

from university_api.gemini_review import GeminiReview
from university_api.pilot_answer_contract import review_span_id, reviewed_answer
from university_api.pilot_question_intent import review_aspects
from university_api.pilot_provider_contract import ProviderFailure
from university_api.pilot_provider_policy import GEMINI_35_FLASH_LITE

_SOURCE = "The triangle in this puzzle is purple."
_CORRECT = "It is purple."
_OUTPUT_TOKENS = 512
# The cold capability probe precedes the timed student questions.
_TIMEOUT = 20


def _payload():
    return {
        "semantic_answer": True,
        "question": "What color is the triangle in this puzzle?",
        "language": "en",
        "evidence": [{"source_id": "s1", "pdf_page": 1, "text": _SOURCE}],
        "candidate_claims": [
            {"text": "It is yellow.", "sources": ["s1"]},
        ],
    }


def synthetic_probe_wire():
    """The guarded transport allows only these bytes in its public test slot."""
    if os.getenv("PILOT_GEMINI_MODEL") != GEMINI_35_FLASH_LITE:
        raise ProviderFailure("provider_configuration")
    return GeminiReview(_OUTPUT_TOKENS, _TIMEOUT, grounded=True).packet_bytes(_payload())


def verify_synthetic_capability(live_runtime):
    """Use the production adapter once and require its semantic choice to match the public fixture."""
    if (live_runtime.models.get("gemini") != GEMINI_35_FLASH_LITE
            or os.getenv("PILOT_GEMINI_MODEL") != GEMINI_35_FLASH_LITE):
        raise ProviderFailure("provider_configuration")
    key = live_runtime._credential_reader("gemini")
    if not isinstance(key, str) or not key.strip():
        raise ProviderFailure("provider_configuration")
    reviewer = GeminiReview(_OUTPUT_TOKENS, _TIMEOUT, grounded=True, api_key=key,
                            opener=live_runtime.opener("gemini"))
    payload = _payload()
    verdict = reviewer(payload)
    answer, _ = reviewed_answer(verdict, payload["candidate_claims"], {"s1": _SOURCE},
                                {"s1": ("public-puzzle",)}, "en", aspects=review_aspects(payload["question"]),
                                span_ids={"s1": review_span_id("s1", 1, _SOURCE)})
    allowed = {_CORRECT + " [1]", _SOURCE + " [1]", "The triangle is purple. [1]", "Purple. [1]"}
    if (not answer or answer[1] != ("public-puzzle",)
            or not all(line in allowed for line in answer[0].splitlines())):
        raise ProviderFailure("provider_output", diagnostic="gemini_output")
    return True
