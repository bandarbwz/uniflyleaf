"""Small Groq transport: environment-only credentials, bounded calls, no retries."""

import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from university_api.pilot_provider_policy import GROQ_GPT_OSS_120B
from university_api.request_budget import RequestBudget, retry_seconds

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
APPLICATION_USER_AGENT = "UniversityStudentAssistant/0.1"
DEFAULT_MODEL = "openai/gpt-oss-120b"


def configured_model():
    return os.environ.get("GROQ_MODEL", DEFAULT_MODEL)



VALIDATION_RULES = {
    "Unrecognized response.": "contract_fields",
    "Invalid answer limitation.": "limitation_enum",
    "Invalid selection.": "selection_shape",
    "Unverified passage selection.": "source_membership",
    "Invalid passage answers.": "answer_alignment_or_size",
    "Invalid request coverage.": "coverage_shape",
    "Invalid policy applicability.": "applicability_shape",
    "Missing or unexpected source.": "status_source_consistency",
    "Invalid conversational field type.": "conversational_field_type",
    "Missing or oversized conversational text.": "conversational_field_size",
    "Expected one clarifying question.": "clarification_question_count",
}


class GroqError(RuntimeError):
    """Safe user-facing failure; never include provider bodies or credentials."""


    def __init__(self, message, category="answer_service", detail="", rule="", field=""):
        super().__init__(message)
        self.category = category
        self.candidate = None
        allowed_rules = set(VALIDATION_RULES.values()) | {
            "schema_type", "schema_enum", "schema_required", "schema_extra",
            "schema_json", "schema_missing_generation", "schema_generation_valid",
            "schema_diagnostic_limit", "answers_type", "answers_count",
            "answer_item_type", "answer_item_size",
        }
        self.rule = rule if rule in allowed_rules else VALIDATION_RULES.get(message, "")
        self.field = field if field in {
            "root", "status", "selections", "answers", "responses", "responses.source", "responses.text", "coverage", "coverage.request",
            "coverage.kind", "coverage.supported", "coverage.evidence",
            "coverage.application", "coverage.application.status",
            "coverage.application.circumstances", "coverage.application.conditions",
            "unresolved", "limit", "question", "search_query", "query",
        } else ""
        self.detail = detail if detail in {
            "truncated", "empty_content", "invalid_envelope", "invalid_json",
            "invalid_contract", "provider_schema", "response_too_large", "model_identity",
        } else ""


class NoRedirect(HTTPRedirectHandler):
    """Prevent forwarding the authorization header to a redirected destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def groq_request_bytes(model, messages, max_tokens, json_schema, grounded):
    """Serialize exactly the body that the local guard will admit and send."""
    payload = {"model": model, "messages": messages,
               "max_completion_tokens": max_tokens}
    if json_schema is not None:
        payload["response_format"] = {"type": "json_schema", "json_schema": json_schema}
    if grounded and model == GROQ_GPT_OSS_120B:
        payload.update(reasoning_effort="low", include_reasoning=False)
    return json.dumps(payload, ensure_ascii=False,
                      separators=(",", ":") if grounded else None).encode()


class GroqClient:
    """Read the exported key from this process, not files or shell history."""

    request_timeout = 30

    def __init__(self, *, api_key=None):
        self.key = (os.environ.get("GROQ_API_KEY", "") if api_key is None else api_key).strip()
        if not re.fullmatch(r"gsk_[A-Za-z0-9]+", self.key):
            raise GroqError("Missing or malformed GROQ_API_KEY in this terminal.", "provider_auth")
        self.model = configured_model()
        self.require_exact_response_model = False
        self.pilot_grounded_protocol = False
        self.opener = build_opener(NoRedirect())
        self.budget = RequestBudget()

    def complete(self, messages, max_tokens=512, json_schema=None):
        """Make one bounded request; fail visibly instead of switching providers."""
        if not isinstance(messages, list) or not 1 <= len(messages) <= 12:
            raise GroqError("Provide 1 to 12 messages.")
        for message in messages:
            if (
                not isinstance(message, dict)
                or set(message) != {"role", "content"}
                or message["role"] not in {"system", "user", "assistant"}
                or not isinstance(message["content"], str)
                or not message["content"].strip()
            ):
                raise GroqError("Invalid message format.")
        if sum(len(m["content"]) for m in messages) > 24000:
            raise GroqError("Conversation exceeds the local input limit.")
        if type(max_tokens) is not int or not 1 <= max_tokens <= 2048:
            raise GroqError("Output limit must be between 1 and 2048 tokens.")
        body = groq_request_bytes(self.model, messages, max_tokens, json_schema, self.pilot_grounded_protocol)
        try:
            self.budget.reserve(len(body) + max_tokens + 256)
        except ValueError as error:
            raise GroqError(str(error), "rate_limit" if str(error).startswith("Please wait") else "request_budget") from None
        request = Request(ENDPOINT, data=body, headers={
            "Authorization": "Bearer " + self.key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": APPLICATION_USER_AGENT,
        })
        try:
            with self.opener.open(request, timeout=self.request_timeout) as response:
                raw = response.read(262145)
            if len(raw) > 262144:
                raise GroqError("Provider response exceeded the local limit.", "provider_output", "response_too_large")
            result = json.loads(raw)
            if self.require_exact_response_model and (not isinstance(result, dict) or result.get("model") != self.model):
                raise GroqError("Groq returned an unapproved model identity.", "provider_output", "model_identity")
            choice = result["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") != "stop":
                detail = "truncated" if choice.get("finish_reason") == "length" else "invalid_envelope"
                raise GroqError("Provider returned an incomplete answer. No answer accepted.", "provider_output", detail)
            if not isinstance(content, str) or not content.strip():
                raise GroqError("Provider returned no readable answer.", "provider_output", "empty_content")
            return content.strip()
        except HTTPError as error:
            if error.code == 429:
                delay = retry_seconds((error.headers or {}).get("retry-after"))
                self.budget.cooldown(delay if delay is not None else 60)
                if delay is not None:
                    raise GroqError(f"Groq rate limit: wait {delay} seconds before retrying. "
                                    "No automatic retry made.", "rate_limit") from None
                raise GroqError("Groq rate limit; retry time not provided. Local requests paused "
                                "for 60 seconds; check Usage for daily limits if it persists.", "rate_limit") from None
            # Inspect bounded error data, but print only our own allowlisted descriptions.
            detail = ""
            try:
                raw_error = error.read(8192)
                if raw_error.strip() == b"error code: 1010":
                    detail = "Request client signature rejected by the gateway (1010)."
                else:
                    code = json.loads(raw_error).get("error", {}).get("code")
                    detail = {
                        "model_permission_blocked_org": "Model blocked in Groq organization settings.",
                        "model_permission_blocked_project": "Model blocked in Groq project settings.",
                    }.get(code, "")
            except (ValueError, AttributeError, TypeError, OSError):
                pass
            explanations = {401: "Key rejected; check the replacement key.",
                            403: "Access refused (HTTP 403); cause not identified.",
                            429: "Free quota or rate limit reached; try later. No retry made."}
            raise GroqError(detail or explanations.get(error.code,
                            f"Groq request failed (HTTP {error.code})."),
                            "provider_auth" if error.code in (401,403) else "provider_http") from None
        except TimeoutError:
            raise GroqError("Groq timed out.", "provider_timeout") from None
        except (URLError, OSError) as exc:
            raise GroqError("Could not reach Groq securely within the timeout.",
                            "provider_timeout" if isinstance(getattr(exc, "reason", None), TimeoutError) else "provider_network") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise GroqError("Groq returned an unexpected response format.", "provider_output", "invalid_envelope") from None


def main():
    """Credential/connectivity smoke test, not a handbook-answer quality test."""
    try:
        client = GroqClient()
        client.complete([{"role": "user", "content": "Reply with OK only."}], max_tokens=512)
    except GroqError as error:
        print(f"Connection test failed: {error}")
        return 1
    print("Groq connection OK. Key accepted and a completion received.")
    print("This does not verify RAG, citations, answer quality or your billing plan.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
