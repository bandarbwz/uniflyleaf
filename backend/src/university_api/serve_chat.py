"""Local conversation API for the passage-grounded handbook assistant."""

import argparse
import json
import logging
import os
import re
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
from university_api.pilot_access import UNIVERSITIES_PATH, pilot_request
from university_api.pilot_chat import is_local_configuration, route_pilot_chat
from university_api.personal_export import ExportLimiter, export_request
from university_api.account_deletion import deletion_request, allowed_origin
from university_api.deployment_environment import (
    descriptor, hosted_database_ready, hosted_pilot_config, hosted_pilot_request_allowed, validate_environment,
)
from university_api.stage_timing import capture, stage
from university_api.pilot_runtime import ApplicationRuntime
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

    def __init__(self, port=8082, host="127.0.0.1", *, pilot_only=False):
        validate_environment()
        self.pilot_hosted_config = hosted_pilot_config()
        self._hosted_probe_lock = Lock()
        self._hosted_probe = None
        self.pilot_application_runtime = ApplicationRuntime.from_environment()
        self.pilot_index_warmup = None
        if pilot_only and self.pilot_hosted_config and self.pilot_application_runtime is not None:
            from university_api.pilot_index_warmup import PilotIndexWarmup

            self.pilot_index_warmup = PilotIndexWarmup()
        self.accounts = bool(os.getenv("SUPABASE_URL") or os.getenv("SUPABASE_PUBLISHABLE_KEY"))
        if self.accounts and not all(os.getenv(k) for k in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")):
            raise RuntimeError("Both Supabase settings are required.")
        if self.pilot_application_runtime is not None and not pilot_only:
            # The legacy chat adapter must never spend the application's live
            # provider keys outside Pilot's authorization and budget ledger.
            raise RuntimeError("The real Pilot application requires --pilot-only.")
        if not self.pilot_hosted_config and self.pilot_application_runtime is not None and host not in {"127.0.0.1", "::1"}:
            raise RuntimeError("Use loopback unless hosted Pilot is explicitly enabled.")
        if self.pilot_hosted_config and self.pilot_application_runtime is None:
            raise RuntimeError("Hosted Pilot requires a valid application runtime.")
        super().__init__((host, port), PilotOnlyHandler if pilot_only else ChatHandler)
        if pilot_only:
            return
        self.turn_lock = Lock()
        self.capacity = BoundedSemaphore(3)
        self.sessions = {}
        self.retriever = SharedRetrieval()
        self.guests = GuestSessions(self)
        self.export_limiter = ExportLimiter()
        self.export_capacity = BoundedSemaphore(1)
        self.deletion_limiter = ExportLimiter()
        self.deletion_capacity = BoundedSemaphore(2)


    def hosted_schema_ready(self):
        if self.pilot_hosted_config is None:
            return False
        with self._hosted_probe_lock:
            if self._hosted_probe is None or time.monotonic() - self._hosted_probe[0] >= 20:
                result = hosted_database_ready(self.pilot_hosted_config)
                self._hosted_probe = (time.monotonic(), result)
            return self._hosted_probe[1]


class PilotHTTPGuard:
    """Route the same Pilot handlers behind a strict optional hosted boundary."""

    _UNCOMMISSIONED = re.compile(
        r"/api/pilot/universities/[0-9a-fA-F-]+/(?:invitations|"
        r"admin/(?:students|settings)/invitations(?:/[^/]+)?|onboarding/(?:domains|preview(?:/.*)?))"
    )

    def route_pilot_request(self):
        path, _, query = self.path.partition("?")
        if not path.startswith("/api/pilot/"):
            return False
        config = self.server.pilot_hosted_config
        if config is not None:
            if any(path == prefix or path.startswith(prefix+"/") for prefix in (
                "/api/pilot/local", "/api/pilot/local-auth", "/api/pilot/dev"
            )):
                self.send_json(404, {"code": "not_found", "error": "Route not found."})
                return True
            if not hosted_pilot_request_allowed(self):
                self.send_json(403, {"code": "origin_denied", "error": "This browser origin is unavailable."})
                return True
            if path == "/api/pilot/hosted-config" and self.command == "GET" and not query:
                if not self.server.hosted_schema_ready():
                    self.send_json(503, {"code":"not_ready","error":"University authentication is unavailable."})
                else:
                    self.send_json(200, config.browser_config(), headers={"Referrer-Policy": "no-referrer"})
                return True
            if path == "/api/pilot/applications" or (self._UNCOMMISSIONED.fullmatch(path) and self.command == "POST"):
                # Never emit local invitation codes or accept synthetic DNS
                # proofs from hosted requests. Existing invites can be accepted.
                self.send_json(503, {"code": "onboarding_not_configured",
                                     "error": "This hosted onboarding operation is not commissioned."})
                return True
        if path == "/api/pilot/hosted-config":
            self.send_json(404, {"code": "not_found", "error": "Route not found."})
            return True
        if route_pilot_chat(self):
            return True
        if path == UNIVERSITIES_PATH or path.startswith(UNIVERSITIES_PATH + "/"):
            if not is_local_configuration(self) and not hosted_pilot_request_allowed(self):
                self.send_json(503, {"code": "local_only", "error": "Pilot access is unavailable for this deployment."})
            else:
                pilot_request(self)
            return True
        return False


class PilotOnlyHandler(PilotHTTPGuard, ClassificationHandler):
    """Dedicated listener for the owner-managed system. No legacy retrieval routes."""

    def handle_pilot(self):
        if self.command == "GET" and self.path == "/health":
            return self.send_json(200, {"status": "alive", "service": "pilot"})
        if self.command == "GET" and self.path == "/ready":
            config = self.server.pilot_hosted_config
            if config is None:
                return self.send_json(404, {"code": "not_found", "error": "Route not found."})
            if not self.server.hosted_schema_ready():
                return self.send_json(503, {"status": "not_ready", "service": "pilot"})
            return self.send_json(200, {"status": "ready", "service": "pilot"})
        if self.route_pilot_request():
            return
        self.send_error(404)

    do_GET = do_POST = do_HEAD = handle_pilot


class ChatHandler(PilotHTTPGuard, ClassificationHandler):
    service_name = "Handbook chat"

    def end_headers(self):
        if self.path.startswith("/api/account/delete/"):
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Pragma", "no-cache")
        if getattr(self, "guest_cookie", None):
            self.send_header("Set-Cookie", self.guest_cookie)
            self.guest_cookie = None
        super().end_headers()

    def do_HEAD(self):
        if not self.route_pilot_request():
            self.send_error(501)

    def do_GET(self):
        if self.route_pilot_request():
            return
        if self.path == "/api/deployment":
            return self.send_json(200, descriptor())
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
        if self.route_pilot_request():
            return
        if self.path in ("/api/account/delete/start", "/api/account/delete/confirm", "/api/account/delete/resume", "/api/account/delete/status"):
            return self.delete_account()
        if self.path in ("/api/account/export/start", "/api/account/export", "/api/account/export/part", "/api/account/export/manifest"):
            return self.personal_export()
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

    def delete_account(self):
        # Bearer-only plus exact Origin and JSON; no cookie-only authorization or CORS grants.
        if not allowed_origin(self.headers.get("Origin")):
            return self.send_json(403, {"error":"Deletion requires an approved website origin."})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error":"Use application/json."})
        if self.headers.get("Transfer-Encoding"):
            return self.send_json(400, {"error":"Unsupported transfer encoding."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                return self.send_json(413, {"error":"Invalid deletion request size."})
            body = json.loads(self.rfile.read(size))
            if not self.server.deletion_capacity.acquire(blocking=False):
                return self.send_json(503, {"error":"Deletion busy. Preserve your recovery state and retry later."})
            try:
                result = deletion_request(self.headers.get("Authorization"), self.path, body,
                                          self.server.deletion_limiter, self.client_address[0])
            finally:
                self.server.deletion_capacity.release()
            status = 202 if result.get("status") == "pending" else 409 if result.get("status") == "blocked" else 200
            return self.send_json(status, result)
        except AccountError as exc:
            return self.send_json(exc.status, {"error":str(exc)})
        except (ValueError, UnicodeError, RecursionError):
            return self.send_json(400, {"error":"Invalid deletion request."})
        except Exception:
            return self.send_json(503, {"error":"Deletion could not be verified. Preserve your recovery state."})

    def personal_export(self):
        if not self.server.accounts:
            return self.send_json(503, {"error":"Account export is unavailable."})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error":"Use application/json."})
        if self.headers.get("Transfer-Encoding"):
            return self.send_json(400, {"error":"Unsupported transfer encoding."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                return self.send_json(413, {"error":"Invalid export request size."})
            body = json.loads(self.rfile.read(size))
            if not self.server.export_capacity.acquire(blocking=False):
                return self.send_json(503, {"error":"Export is busy. No file was created. Try again shortly."})
            try:
                data = export_request(self.headers.get("Authorization"), self.path, body, self.server.export_limiter)
                # Serialize completely before sending headers; no partial JSON download.
                raw = json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
            finally:
                self.server.export_capacity.release()
        except AccountError as exc:
            return self.send_json(exc.status, {"error":str(exc)})
        except (ValueError, UnicodeError, RecursionError):
            return self.send_json(400, {"error":"Invalid export request."})
        except Exception:
            # No exception text, body, credentials or exported content is logged.
            return self.send_json(503, {"error":"Export is unavailable. No file was created."})
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(raw)))
        if self.path == "/api/account/export":
            self.send_header("Content-Disposition", 'attachment; filename="uniflyleaf-my-data.json"')
        self.end_headers()
        self.wfile.write(raw)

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
    parser.add_argument("--pilot-only", action="store_true", help="disable legacy routes on this Pilot listener")
    args = parser.parse_args()
    with ChatServer(args.port, args.host, pilot_only=args.pilot_only) as server:
        target = "/health" if args.pilot_only else "/api/chat"
        print(f"UniFlyleaf: http://{args.host}:{server.server_port}{target}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
