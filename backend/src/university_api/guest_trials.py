"""One-use anonymous trials. Supabase validates identity; PostgreSQL owns the allowance."""
import base64
import json
import logging
import os
import time
from collections import OrderedDict
from http.cookies import SimpleCookie, CookieError
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4

import requests
from university_api.private_chats import AccountError, StudentChats

COOKIE = "uf_guest"
LIMIT_TEXT = "You've used your free message. Sign up or sign in to continue chatting, start new conversations, and access your chat history."

class GuestLimiter:
    """Bounded, supplementary peer-IP protection; durable global limits live in PostgreSQL."""
    def __init__(self):
        self.lock = Lock()
        self.entries = OrderedDict()

    def check(self, peer, action, limit, period):
        now = time.monotonic()
        key = (peer, action)
        with self.lock:
            times = [t for t in self.entries.pop(key, []) if now-t < period]
            if len(times) >= limit:
                self.entries[key] = times
                raise AccountError(429, "Guest requests are temporarily rate limited. Please sign in or try later.")
            self.entries[key] = times + [now]
            while len(self.entries) > 4096:
                self.entries.popitem(last=False)

class GuestStore(StudentChats):
    def __init__(self, tokens):
        super().__init__("Bearer " + tokens["access_token"], allow_guest=True)
        if not self.is_guest:
            raise AccountError(403, "Use your signed-in student chat instead.")
        self.request_id = None

    def status(self):
        return self.request("POST", "/rest/v1/rpc/guest_trial_status", json={})

    def quota(self):
        status = self.status()
        return {key:status[key] for key in ("limit", "used", "remaining")} | {"resets_at":""}

    def restore(self, chat, cid):
        if cid is not None:
            raise AccountError(400, "Guest trials cannot open another conversation.")
        self.request_id = str(uuid4())
        try:
            self.request("POST", "/rest/v1/rpc/claim_guest_trial", json={"request_id": self.request_id})
        except AccountError as error:
            if error.status == 409:
                raise AccountError(409, "A trial request is already in progress. Please wait and try again.") from error
            if error.status == 429:
                raise AccountError(403, LIMIT_TEXT) from error
            self.release()
            if error.status == 503:
                raise AccountError(503, "The free trial is temporarily unavailable. Please try later or sign in.") from error
            raise
        return "guest", 0

    def save(self, cid, revision, question, answer, last_query):
        try:
            self.request("POST", "/rest/v1/rpc/finish_guest_trial", json={
                "question": question, "answer": answer, "request_id": self.request_id})
        except AccountError:
            self.release()
            raise
        return self.quota()

    def release(self):
        """Release only this request's lease. A crashed request also expires in SQL."""
        if self.request_id is None:
            return
        try:
            self.request("POST", "/rest/v1/rpc/release_guest_trial", json={"request_id": self.request_id})
        except AccountError:
            logging.getLogger(__name__).warning("guest lease release unavailable")

class GuestSessions:
    def __init__(self, server):
        self.server = server
        self.limiter = GuestLimiter()

    def enabled(self):
        return self.server.accounts and os.getenv("GUEST_TRIAL_ENABLED") == "true"

    def origin(self, handler):
        origin = handler.headers.get("Origin", "")
        if not origin and handler.command == "GET":
            ref = urlsplit(handler.headers.get("Referer", ""))
            origin = ref.scheme + "://" + ref.netloc if ref.netloc else ""
        allowed = {item.strip() for item in os.getenv("GUEST_ALLOWED_ORIGINS", "").split(",") if item.strip()}
        if self.server.server_address[0] in ("127.0.0.1", "::1", "localhost"):
            allowed.add("http://127.0.0.1:" + str(self.server.server_port))
            allowed.add("http://localhost:" + str(self.server.server_port))
        if origin not in allowed or handler.headers.get("Sec-Fetch-Site") == "cross-site":
            raise AccountError(403, "Open the trial from the UniFlyleaf website.")

    def auth(self, path, body):
        try:
            response = requests.post(os.environ["SUPABASE_URL"].rstrip("/")+"/auth/v1/"+path,
                headers={"apikey":os.environ["SUPABASE_PUBLISHABLE_KEY"]}, json=body, timeout=12, allow_redirects=False)
            if response.status_code == 429:
                raise AccountError(429, "Guest sign-in is temporarily rate limited.")
            if not response.ok:
                raise AccountError(503, "The free trial is unavailable. Please sign in to continue.")
            data = response.json()
            if not isinstance(data,dict) or not all(isinstance(data.get(key),str) and 1 <= len(data[key]) <= 8000 for key in ("access_token","refresh_token")):
                raise ValueError()
            return {key:data[key] for key in ("access_token","refresh_token")}
        except (requests.RequestException, ValueError) as error:
            raise AccountError(503, "The free trial is unavailable. Please sign in to continue.") from error

    def load(self, handler, create=False):
        if not self.enabled():
            raise AccountError(503, "The free trial is not available yet. You can sign up or sign in to chat.")
        self.origin(handler)
        cookie = SimpleCookie()
        try:
            raw = handler.headers.get("Cookie", "")
            if len(raw) > 16384:
                raise ValueError()
            cookie.load(raw)
            value = cookie.get(COOKIE)
            if value:
                tokens = json.loads(base64.urlsafe_b64decode(value.value + "="*(-len(value.value)%4)))
                if not isinstance(tokens,dict) or set(tokens) != {"access_token","refresh_token"} or not all(isinstance(t,str) and 1<=len(t)<=8000 for t in tokens.values()):
                    raise ValueError()
            elif create:
                self.limiter.check(handler.client_address[0], "create", 5, 3600)
                tokens = self.auth("signup", {"data":{}})
            else:
                raise AccountError(401, "Start your free trial from the landing page.")
        except (ValueError, TypeError, UnicodeError, CookieError) as error:
            raise AccountError(401, "Trial session unavailable. Please sign in to continue.") from error
        try:
            store = GuestStore(tokens)
        except AccountError as error:
            if error.status != 401:
                raise
            tokens = self.auth("token?grant_type=refresh_token", {"refresh_token":tokens["refresh_token"]})
            store = GuestStore(tokens)
        # Tokens never enter JSON responses or browser storage. Production cookies are Secure.
        data = base64.urlsafe_b64encode(json.dumps(tokens,separators=(",",":")).encode()).decode().rstrip("=")
        if len(data)>3800:
            raise AccountError(503, "Trial session unavailable. Please sign in to continue.")
        local = self.server.server_address[0] in ("127.0.0.1","::1","localhost") and urlsplit(handler.headers.get("Origin","")).hostname in ("127.0.0.1","localhost","::1")
        handler.guest_cookie = COOKIE+"="+data+"; HttpOnly; SameSite=Strict; Path=/api/guest; Max-Age=2592000"+("" if local else "; Secure")
        return store
