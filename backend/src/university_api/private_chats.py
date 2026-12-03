"""Access private conversations using the student's Supabase session and row policies."""

import os
import unicodedata
from uuid import UUID, uuid4

import requests


# Keep TLS connections warm between authorization and storage RPCs. A fresh
# Session builds each request, so neither cookies nor student auth are pooled.
_hosted_transport = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=16, max_retries=0)


def _hosted_request(method, url, **kwargs):
    client = requests.Session()
    client.mount("https://", _hosted_transport)
    # The shared adapter owns its sockets. Closing the disposable Session
    # would close that pool for every other in-flight student request.
    return client.request(method, url, **kwargs)


class AccountError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class StudentChats:
    def __init__(self, authorization, *, allow_guest=False):
        if not authorization or not authorization.startswith("Bearer ") or len(authorization) > 16384:
            raise AccountError(401, "Sign in to use your conversations.")
        self.base = os.environ["SUPABASE_URL"].rstrip("/")
        self.headers = {"apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"], "Authorization": authorization}
        # Supabase validates expiry, issuer and signature before returning this user.
        user = self.request("GET", "/auth/v1/user")
        self.is_guest = user.get("is_anonymous") is True
        if self.is_guest and not allow_guest:
            raise AccountError(403, "Sign in with a student account to use this feature.")
        self.user_id = user.get("id")
        if not self.user_id:
            raise AccountError(401, "Sign in again.")

    def request(self, method, path, **kwargs):
        try:
            fetch = (_hosted_request if self.base.startswith("https://")
                     and os.getenv("PILOT_HOSTED_ENABLED") == "true" else requests.request)
            response = fetch(method, self.base + path, headers=kwargs.pop("headers", self.headers),
                             timeout=12, allow_redirects=False, **kwargs)
            if response.status_code in (401, 403):
                raise AccountError(401, "Sign in again.")
            if response.status_code == 429 and response.json().get("code") == "PT429":
                raise AccountError(429, "Daily message limit reached.")
            if response.status_code == 404 and path.endswith("/manage_handbook_chat"):
                raise AccountError(404, "Conversation unavailable.")
            if response.status_code == 409:
                raise AccountError(409, "Refresh this conversation before sending another question.")
            if not 200 <= response.status_code < 300:
                raise AccountError(503, "Conversation storage is unavailable.")
            return response.json() if response.content.strip() else None
        except (requests.RequestException, ValueError) as exc:
            raise AccountError(503, "Conversation storage is unavailable.") from exc

    def quota(self):
        return self.request("POST", "/rest/v1/rpc/handbook_quota", json={})

    def chats(self):
        return self.request("GET", "/rest/v1/handbook_chats", params={
            "select": "id,title,updated_at,revision,pinned,title_custom", "order": "pinned.desc,updated_at.desc,id.asc", "limit": "100"})

    def conversation(self, cid):
        try:
            cid = str(UUID(str(cid)))
        except ValueError as exc:
            raise AccountError(400, "Invalid conversation ID.") from exc
        rows = self.request("GET", "/rest/v1/handbook_chats", params={"id": "eq."+cid})
        if not rows:
            raise AccountError(404, "Conversation unavailable.")
        return rows[0]

    def turns(self, cid, recent=False):
        params = {"chat_id": "eq."+cid, "order": "turn.desc" if recent else "turn.asc"}
        if recent:
            params["limit"] = "4"
        return self.request("GET", "/rest/v1/handbook_turns", params=params)

    def restore(self, chat, cid):
        if cid is None:
            return str(uuid4()), 0
        row = self.conversation(cid)
        for turn in reversed(self.turns(row["id"], recent=True)):
            chat.history.extend([{"role": "user", "content": turn["question"]},
                                 {"role": "assistant", "content": turn["answer"]["text"]}])
            chat.last_query = turn["last_query"]
        return row["id"], row["revision"]

    def save(self, cid, revision, question, answer, last_query):
        return self.request("POST", "/rest/v1/rpc/save_handbook_turn", json={
            "cid": cid, "expected": revision, "question": question, "answer": answer,
            "last_query": last_query})

    def manage(self, cid, body):
        """Manage only an authenticated student's chat; the RPC repeats the ownership check."""
        if not isinstance(body, dict) or set(body) - {"action", "title"}:
            raise AccountError(400, "Invalid conversation action.")
        action = body.get("action")
        if not isinstance(action, str) or action not in {"pin", "unpin", "rename", "delete"}:
            raise AccountError(400, "Invalid conversation action.")
        title = body.get("title")
        if action == "rename":
            if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80 or any(unicodedata.category(c) == "Cc" for c in title):
                raise AccountError(400, "Use a title between 1 and 80 characters.")
            title = title.strip()
        elif "title" in body:
            raise AccountError(400, "A title is only accepted when renaming.")
        # GET is protected by RLS. Missing and other-owner IDs have the same response.
        row = self.conversation(cid)
        return self.request("POST", "/rest/v1/rpc/manage_handbook_chat", json={
            "cid": row["id"], "action": action, "new_title": title})
