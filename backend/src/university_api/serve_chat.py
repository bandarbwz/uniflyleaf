"""Local conversation API for the passage-grounded handbook assistant."""

import argparse
import json
import logging
import os
import resource
import secrets
import sys
import time
from http.server import ThreadingHTTPServer
from threading import BoundedSemaphore, Lock

from university_api.groq_client import GroqError, configured_model
from university_api.grounded_chat import GroundedChat
from university_api.hybrid_retrieval import RERANK_CANDIDATES, HybridRetriever
from university_api.guest_trials import GuestSessions, LIMIT_TEXT
from university_api.private_chats import AccountError, StudentChats
from university_api.stage_timing import capture, stage
from university_api.student_features import read_profile, write_feature
from university_api.transport import MAX_BODY, ClassificationHandler
from university_api.university_requests import universities

SOURCE = "131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf"


class SharedRetrieval:
    """Load the verified index once, when a turn first needs source evidence."""

    def __init__(self):
        self.index = None

    def _load(self):
        if self.index is None:
            with stage("index_load"):
                self.index = HybridRetriever()
        return self.index

    @property
    def by_id(self):
        return self._load().by_id

    def select(self, *args):
        return self._load().select(*args)


class ChatServer(ThreadingHTTPServer):
    """Serial processing preserves turn order and keeps local inference memory bounded."""

    def __init__(self, port=8082, host="127.0.0.1"):
        super().__init__((host, port), ChatHandler)
        self.turn_lock = Lock()
        self.capacity = BoundedSemaphore(3)
        self.accounts = bool(os.getenv("SUPABASE_URL") or os.getenv("SUPABASE_PUBLISHABLE_KEY"))
        if self.accounts and not all(os.getenv(k) for k in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")):
            raise RuntimeError("Both Supabase settings are required.")
        self.sessions = {}
        self.retriever = SharedRetrieval()
        self.guests = GuestSessions(self)


class ChatHandler(ClassificationHandler):
    service_name = "Handbook chat"

    def end_headers(self):
        if getattr(self, "guest_cookie", None):
            self.send_header("Set-Cookie", self.guest_cookie)
            self.guest_cookie = None
        super().end_headers()

    def do_GET(self):
        if self.path == "/api/guest/status":
            try:
                store = self.server.guests.load(self)
                return self.send_json(200, {"guest":True, **store.status()})
            except AccountError as exc:
                return self.send_json(exc.status, {"error":str(exc)})
        if self.path == "/api/chat/options":
            return self.send_json(200, {"model": configured_model(), "universities": universities()})
        if self.path == "/health":
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            divisor = 1048576 if sys.platform == "darwin" else 1024
            return self.send_json(200, {"status": "alive", "rerank_candidates": RERANK_CANDIDATES, "process_peak_mib": round(peak / divisor, 1)})
        if self.server.accounts and (self.path in ("/api/quota", "/api/conversations", "/api/profile") or self.path.startswith("/api/conversations/")):
            try:
                store = StudentChats(self.headers.get("Authorization"))
                if self.path == "/api/profile":
                    return self.send_json(200, read_profile(store))
                if self.path == "/api/quota":
                    return self.send_json(200, {"quota": store.quota()})
                if self.path == "/api/conversations":
                    return self.send_json(200, {"conversations": store.chats()})
                row = store.conversation(self.path.removeprefix("/api/conversations/"))
                return self.send_json(200, {"conversation": row, "turns": store.turns(row["id"])})
            except AccountError as exc:
                return self.send_json(exc.status, {"error": str(exc)})
        self.send_json(404, {"error": "Route not found."})

    def do_POST(self):
        guest = self.path in ("/api/guest/session", "/api/guest/chat")
        feature = self.path in ("/api/profile", "/api/feedback", "/api/university-requests") and self.server.accounts
        management = self.server.accounts and self.path.startswith("/api/conversations/") and self.path.endswith("/manage")
        if self.path != "/api/chat" and not feature and not management and not guest:
            return self.send_json(404, {"error": "Route not found."})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error": "Use application/json."})
        if self.headers.get("Transfer-Encoding"):
            return self.send_json(400, {"error": "Unsupported transfer encoding."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        limit = {"/api/profile": 710000, "/api/university-requests": 7000000}.get(self.path, MAX_BODY)
        if not 0 < size <= limit:
            return self.send_json(413 if size > limit else 400, {"error": "Invalid body size."})
        if self.path == "/api/guest/session":
            try:
                body = json.loads(self.rfile.read(size))
                if body != {}:
                    return self.send_json(400, {"error":"No session fields are accepted."})
                store = self.server.guests.load(self, create=True)
                return self.send_json(200, {"guest":True, **store.status()})
            except AccountError as exc:
                return self.send_json(exc.status, {"error":str(exc)})
            except (ValueError, UnicodeError, RecursionError):
                return self.send_json(400, {"error":"Invalid JSON."})
        if management:
            try:
                store = StudentChats(self.headers.get("Authorization"))
                body = json.loads(self.rfile.read(size))
                cid = self.path.removeprefix("/api/conversations/").removesuffix("/manage")
                return self.send_json(200, store.manage(cid, body))
            except AccountError as exc:
                return self.send_json(exc.status, {"error": str(exc)})
            except (ValueError, UnicodeError, RecursionError):
                return self.send_json(400, {"error": "Invalid JSON."})
        if feature:
            try:
                store = StudentChats(self.headers.get("Authorization"))
                body = json.loads(self.rfile.read(size))
                return self.send_json(*write_feature(store, self.path, body))
            except AccountError as exc:
                return self.send_json(exc.status, {"error": str(exc)})
            except (ValueError, UnicodeError, RecursionError):
                return self.send_json(400, {"error": "Invalid JSON."})
        try:
            body = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError, RecursionError):
            return self.send_json(400, {"error": "Invalid JSON."})
        if not isinstance(body, dict) or set(body) - {"question", "conversation_id", "model", "university_id"}:
            return self.send_json(400, {"error": "Unsupported chat request fields."})
        # The current retriever has exactly one indexed handbook. Reject stale selections.
        if ("model" in body and body["model"] != configured_model()) or (
            "university_id" in body and body["university_id"] != universities()[0]["id"]
        ):
            return self.send_json(400, {"error": "Selected model or handbook is unavailable."})
        question = body.get("question")
        if (
            not isinstance(question, str)
            or not 1 <= len(question.strip()) <= 1000
            or len(question) > 1000
        ):
            return self.send_json(400, {"error": "Provide a question of 1 to 1000 characters."})

        if guest and "conversation_id" in body:
            return self.send_json(400, {"error":"Guest trials cannot create or open other conversations."})
        try:
            if guest:
                store = self.server.guests.load(self)
                self.server.guests.limiter.check(self.client_address[0], "chat", 6, 60)
            else:
                store = StudentChats(self.headers.get("Authorization")) if self.server.accounts else None
        except AccountError as exc:
            return self.send_json(exc.status, {"error": str(exc)})

        # Queue at most three students. Health probes never wait behind model inference.
        if not self.server.capacity.acquire(blocking=False):
            return self.send_json(503, {"error": "Chat busy. Please try again shortly."})
        try:
            with capture() as totals:
                with stage("queue"):
                    self.server.turn_lock.acquire()
                try:
                    return self.process_turn(body, question, totals, store)
                except AccountError as exc:
                    return self.send_json(exc.status, {"error": str(exc)})
                finally:
                    self.server.turn_lock.release()
        finally:
            self.server.capacity.release()

    def process_turn(self, body, question, totals, store):
        # Expired IDs cannot silently create a different conversation.
        sessions = self.server.sessions
        now = time.monotonic()
        for key in [key for key, (_, seen) in sessions.items() if now - seen >= 1800]:
            del sessions[key]
        if store:
            quota = store.quota()
            if quota["remaining"] == 0 and getattr(store,"is_guest",False):
                return self.send_json(403,{"error":"guest_limit","text":LIMIT_TEXT,"quota":quota})
            if quota["remaining"] == 0:
                return self.send_json(429, {"error": "Daily message limit reached.", "quota": quota})
            chat = GroundedChat(retriever=self.server.retriever)
            cid, revision = store.restore(chat, body.get("conversation_id"))
        elif "conversation_id" in body:
            cid = body["conversation_id"]
            if not isinstance(cid, str) or not cid:
                return self.send_json(400, {"error": "Invalid conversation_id."})
            if cid not in sessions:
                return self.send_json(404, {"error": "Conversation unknown or expired."})
            chat = sessions[cid][0]
        else:
            if len(sessions) >= 64:
                return self.send_json(503, {"error": "Local conversation capacity reached."})
            cid = secrets.token_urlsafe(24)
            chat = GroundedChat(retriever=self.server.retriever)
        try:
            with stage("other"):
                result = chat.ask(question.strip())
            payload = {
                **result,
                "sources": [{**item, "document": SOURCE} for item in result["sources"]],
            }
            status = 200
        except GroqError as exc:
            failures = {
                "provider_auth": (503, "The answer provider is not configured for access."),
                "rate_limit": (429, "The answer service is temporarily rate limited. Please try later."),
                "provider_timeout": (504, "The answer provider took too long to respond."),
                "provider_network": (503, "The answer provider could not be reached."),
                "provider_http": (502, "The answer provider rejected or failed the request."),
                "provider_request": (502, "The provider could not process the answer request."),
                "request_budget": (503, "The request exceeds the service budget."),
                "provider_output": (502, "The answer provider returned an unreadable response."),
                "model_validation": (502, "The generated answer could not be verified."),
            }
            category = exc.category if exc.category in failures else "answer_service"
            status, message = failures.get(category, (503, "The answer service could not complete this turn."))
            logging.getLogger(__name__).warning(
                "chat failure category=%s detail=%s rule=%s field=%s",
                category, exc.detail or "unspecified", exc.rule or "unspecified",
                exc.field or "unspecified",
            )
            payload = {
                "status": "unavailable",
                "text": message,
                "reason": category,
                "sources": [],
                "error": "answer_unavailable",
            }
        except Exception:  # noqa: BLE001 -- keep internal errors out of the HTTP response.
            logging.getLogger(__name__).error("chat failure category=internal")
            status = 500
            payload = {
                "status": "unavailable",
                "text": "The turn could not be processed.",
                "sources": [],
                "error": "processing_failed",
            }
        finally:
            # Evaluation traces contain prompts and excerpts. Dialogue uses bounded history.
            chat.last_trace.clear()
            if not store:
                sessions[cid] = (chat, time.monotonic())
        if store and status == 200:
            try:
                quota = store.save(cid, revision, question.strip(), payload, chat.last_query)
            except AccountError as exc:
                if exc.status != 429:
                    raise
                return self.send_json(429, {"error": str(exc), "quota": store.quota()})
        if store and getattr(store,"is_guest",False) and status != 200:
            # Failed generation does not consume the guest's message. The SQL attempt cap
            # and HTTP limiter still bound provider requests, including failed attempts.
            store.release()
        if store:
            payload["quota"] = quota
        payload["timing_ms"] = {key: round(value * 1000, 1) for key, value in totals.items()}
        self.send_json(status, {"conversation_id": cid, **payload})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8082"))
    # The preview stays on loopback unless the host explicitly opts into public binding.
    parser.add_argument("--host", default=os.environ.get("CHAT_HOST", "127.0.0.1"))
    args = parser.parse_args()
    with ChatServer(args.port, args.host) as server:
        print(f"Handbook chat: http://{args.host}:{server.server_port}/api/chat", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
