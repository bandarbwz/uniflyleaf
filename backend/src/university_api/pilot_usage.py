"""Pilot quota RPC client. Authorization remains tied to the student's JWT."""

from datetime import datetime, timezone
from contextlib import nullcontext
from hashlib import sha256
import json
import os
import time
from uuid import UUID

from university_api.gemini_review import GeminiReview, PilotGroq, ProviderFailure, exact_mock
from university_api.pilot_provider_policy import guarded_token_estimate
from university_api.pilot_access import PilotError
from university_api.private_chats import AccountError

ERRORS = {
    "local_guidance_unavailable": (404, "That official contact field is unavailable."),
    "university_credits_exhausted": (409, "This university has no AI credits available. Your history and references are still available."),
    "subscription_changed": (409, "The university subscription changed during this request. Start a new question when access is available."),
    "invalid_input": (400, "Invalid pilot usage request."),
    "forbidden": (403, "University or operator access is unavailable."),
    "idempotency_conflict": (409, "This idempotency key was already used for different request content."),
    "source_changed": (409, "Handbook sources changed. Start a new request."),
    "conversation_changed": (409, "Conversation changed. Refresh before sending another question."),
    "in_progress": (409, "This request is still in progress."),
    "reservation_expired": (409, "This request has expired. Start a new request."),
    "dispatch_conflict": (409, "This provider attempt is already recorded."),
    "limit_request_pending": (409, "This university already has a pending limit request."),
    "question_quota": (429, "Your student question limit has been reached."),
    "conversation_quota": (429, "Your new conversation limit has been reached. You can continue a conversation already counted in this period."),
    "conversation_unavailable": (404, "This conversation is unavailable."),
    "student_quota": (429, "Your daily allowance for successful answers is used or reserved."),
    "university_quota": (429, "Your university's daily pilot attempt limit has been reached."),
    "university_rolling_quota": (429, "Your university's rolling pilot attempt limit has been reached."),
    "platform_quota": (429, "The pilot's daily attempt limit has been reached."),
    "platform_rolling_quota": (429, "The pilot's rolling attempt limit has been reached."),
    "groq_budget": (429, "The draft provider's budget is temporarily unavailable."),
    "gemini_budget": (429, "The review provider's budget is temporarily unavailable."),
    "dispatch_rate": (429, "The pilot is starting requests too quickly. Please try again later."),
    "request_key_limit": (429, "Too many distinct pilot requests today."),
    "capacity_busy": (503, "The pilot is busy. Please try again shortly."),
    "inference_disabled": (503, "Pilot generation is paused."),
    "provider_disclosure_withheld": (503, "The university privacy checks withheld the evidence from the AI service."),
    "candidate_disclosure_withheld": (503, "The generated draft could not be sent for privacy-safe verification."),
    "inference_failed": (503, "This request could not be completed."),
    "provider_timeout": (504, "The AI provider timed out before an answer could be verified."),
    "required_review_unavailable": (503, "The answer verification service could not complete its review."),
    "provider_unavailable": (503, "The AI service could not be reached."),
    "provider_input_limit": (503, "The authorized evidence could not be sent within the provider request budget."),
    "provider_output": (503, "The AI service returned an unusable response."),
    "provider_configuration": (503, "The AI service configuration is unavailable."),
}


class UsageError(PilotError):
    def __init__(self, code, retry_after=None):
        status, message = ERRORS.get(code, ERRORS["inference_failed"])
        super().__init__(status, code if code in ERRORS else "inference_failed", message)
        self.retry_after = retry_after if type(retry_after) is int and 1 <= retry_after <= 2678400 else None


def usage_rpc(store, action, **payload):
    try:
        result = store.request("POST", "/rest/v1/rpc/pilot_usage_" + action, json=payload)
    except AccountError as exc:
        if exc.status == 409:
            raise UsageError("conversation_changed") from None
        # A rejected worker capability can arrive as HTTP 401/403. Auth was
        # already validated by the route, so redact the internal configuration.
        if exc.status in {401, 403}:
            raise UsageError("forbidden") from None
        raise UsageError("inference_failed") from None
    if not isinstance(result, dict) or not result:
        raise UsageError("inference_failed")
    code = result.get("error")
    if code:
        raise UsageError(code if isinstance(code, str) else "inference_failed", result.get("retry_after"))
    return result


def request_key(value):
    try:
        return str(UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise UsageError("invalid_input") from None


def fingerprint(question, language, conversation):
    canonical = json.dumps([question, language, conversation], ensure_ascii=False, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


class PilotUsage:
    def __init__(self, store, *, application_runtime=None):
        self.store = store.store
        self.application_runtime = application_runtime
        self.university = store.university
        self.worker = (os.getenv("PILOT_USAGE_WORKER_SECRET", "") if application_runtime is None
                       else application_runtime._worker)
        if not 32 <= len(self.worker) <= 256:
            raise UsageError("inference_disabled")
        self.reservation = None
        self.bound_conversation = None
        self.commercial = False

    def call(self, action, **fields):
        return usage_rpc(self.store, action, p_university=self.university, p_worker=self.worker, **fields)

    def reserve(self, key, content_hash, conversation=None):
        response = self.call("reserve_chat", p_key=key, p_fingerprint=content_hash, p_conversation=conversation)
        if response.get("state") == "replay":
            return response
        self.commercial = response.get("commercial") is True
        self.reservation = response["id"]
        self.bound_conversation = response["conversation_id"]
        deadline = time.monotonic() + 16
        if response.get("state") == "queued":
            # No transaction, provider call or local inference is held while waiting.
            while time.monotonic() < deadline:
                time.sleep(0.25)
                try:
                    response = self.call("dispatch", p_id=self.reservation, p_provider=None,
                                         p_evidence=[], p_tokens=None)
                except UsageError as exc:
                    if exc.code == "reservation_expired":
                        raise UsageError("capacity_busy", 1) from None
                    raise
                if response.get("state") == "active":
                    return None
                if response.get("state") != "queued":
                    raise UsageError("inference_failed")
            raise UsageError("capacity_busy", 1)
        if response.get("state") != "active":
            raise UsageError("inference_failed")
        return None

    def dispatch(self, name, provider, payload, evidence):
        output_limit = getattr(provider, "tokens", 768)
        if type(output_limit) is not int or not 1 <= output_limit <= 2048:
            raise ProviderFailure("provider_configuration")
        runtime = self.application_runtime
        grounded = isinstance(provider, (PilotGroq, GeminiReview)) and provider.grounded
        if runtime is not None and (not grounded or name not in runtime.models or payload.get("semantic_answer") is not True):
            raise ProviderFailure("provider_configuration")
        # Reserve against the same UTF-8 body sent by the adapter and verified by the opener.
        packet = provider.packet_bytes(payload) if grounded else json.dumps(payload, ensure_ascii=True).encode()
        estimate = guarded_token_estimate(len(packet), output_limit)
        action = "dispatch" if runtime is None else "dispatch_application"
        application = {} if runtime is None else {"p_model": runtime.models[name], "p_keyset": runtime.keyset_digest}
        response = self.call(action, p_id=self.reservation, p_provider=name,
                             p_evidence=evidence, p_tokens=estimate, **application)
        if response.get("state") != "dispatched":
            raise UsageError("inference_failed")
        try:
            deadline = datetime.fromisoformat(response["not_after"])
            if deadline.tzinfo is None:
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise UsageError("inference_failed") from None
        if datetime.now(timezone.utc) >= deadline:
            raise UsageError("reservation_expired")
        try:
            with (nullcontext() if runtime is None else runtime.permit_dispatch(name, packet, deadline, estimate)):
                result = provider(payload)
        except ProviderFailure:
            # Some failures happen after the provider accepts the request. Unknown
            # usage stays charged at the dispatch estimate even if the student is refunded.
            self.record(name, getattr(provider, "last_usage", None))
            raise
        actual = getattr(provider, "last_usage", None)
        if provider is exact_mock:
            actual = 0  # Deterministic mock dispatch used no external tokens.
        self.record(name, actual)
        return result

    def record(self, name, actual):
        known = actual if type(actual) is int and 0 <= actual <= 10000000 else None
        self.call("provider_result", p_id=self.reservation, p_provider=name, p_actual=known)

    def finish(self, *, no_eligible_knowledge=False, final_answer=None, clarification_reason=None,
               clarification_origin_turn=None, **fields):
        action = "finish"
        if clarification_reason is not None or clarification_origin_turn is not None:
            action = "finish_context"
            fields.update(p_final_answer=final_answer, p_reason=clarification_reason, p_origin_turn=clarification_origin_turn,
                          p_no_eligible_knowledge=no_eligible_knowledge)
        elif final_answer is not None:
            action = "finish_with_answer"
            fields["p_final_answer"] = final_answer
        elif no_eligible_knowledge:
            action = "finish_without_knowledge"
            fields = {key: fields[key] for key in (
                "p_conversation", "p_expected", "p_question", "p_language"
            )}
        result = self.call(action, p_id=self.reservation, **fields)
        self.reservation = None
        return result

    def finish_local_publication(self, *, conversation, cursor, question, language, chunk, field):
        result = self.call("finish_local_publication", p_id=self.reservation, p_conversation=conversation,
                           p_expected=cursor, p_question=question, p_language=language, p_source=chunk.id,
                           p_field=field)
        self.reservation = None
        return result

    def finish_local_evidence(self, *, conversation, cursor, question, language, chunks):
        result = self.call("finish_local_evidence", p_id=self.reservation, p_conversation=conversation,
                           p_expected=cursor, p_question=question, p_language=language,
                           p_sources=[chunk.id for chunk in chunks])
        self.reservation = None
        return result

    def fail(self, code):
        if self.reservation is not None:
            try:
                self.call("fail", p_id=self.reservation, p_code=code)
            except UsageError:
                # Expiration recovers the student credit. Any committed dispatch
                # remains in the protective provider ledger.
                pass
