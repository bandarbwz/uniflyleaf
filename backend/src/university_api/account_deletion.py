"""Operation-scoped self-deletion. No administrative client is used by chat paths."""
import json
import os
import re
from uuid import UUID

import requests
from university_api.private_chats import AccountError, StudentChats

SAFE_ERROR = "Deletion could not be verified. Keep the recovery state and retry this operation."


def enabled():
    return os.getenv("ACCOUNT_DELETION_ENABLED") == "true" and bool(os.getenv("SUPABASE_DELETION_ADMIN_KEY"))


def allowed_origin(origin):
    origins = os.getenv("ACCOUNT_DELETION_ORIGINS", "https://uniflyleaf.vercel.app,https://university-student-assistant.vercel.app").split(",")
    return bool(origin and origin in {item.strip() for item in origins})


class DeletionAdmin:
    """Private credentials used only after a scoped, confirmed deletion claim."""
    def __init__(self):
        self.base = os.environ["SUPABASE_URL"].rstrip("/")
        secret = os.environ["SUPABASE_DELETION_ADMIN_KEY"]
        self.headers = {"apikey":secret, "Authorization":"Bearer "+secret}

    def call(self, method, path, body=None):
        # No redirects, retries, raw error propagation or user-content logging.
        try:
            with requests.request(method, self.base+path, headers=self.headers, json=body,
                                  timeout=12, allow_redirects=False, stream=True) as response:
                raw = bytearray()
                for chunk in response.iter_content(8192):
                    raw.extend(chunk)
                    if len(raw)>65536:
                        raise AccountError(503, SAFE_ERROR)
                data = json.loads(raw) if raw else {}
                return response.status_code, data
        except (requests.RequestException, ValueError, UnicodeError):
            raise AccountError(503, SAFE_ERROR) from None

    def rpc(self, name, body):
        code, data = self.call("POST", "/rest/v1/rpc/"+name, body)
        if code not in range(200,300) or not isinstance(data,dict):
            raise AccountError(code if code in (400,401,403,409,429) else 503, SAFE_ERROR)
        return data

    def absent(self, uid):
        code, data = self.call("GET", "/auth/v1/admin/users/"+uid)
        if code == 404 and isinstance(data,dict) and (data.get("code") == "user_not_found" or data.get("error_code") == "user_not_found"):
            return True
        if code == 200 and isinstance(data,dict) and data.get("id") == uid:
            return False
        raise AccountError(503, SAFE_ERROR)

    def resume(self, operation, receipt):
        args = {"operation_id":operation,"receipt":receipt}
        claim = self.rpc("claim_account_deletion",args)
        if claim.get("status") in ("pending","completed"):
            return {"status":claim["status"]}
        if claim.get("status") == "blocked" and claim.get("reason") in ("storage_blocked","dependency_blocked"):
            return {"status":"blocked","reason":claim["reason"]}
        if claim.get("status") != "claimed":
            raise AccountError(503, SAFE_ERROR)
        try:
            uid, fence = str(UUID(claim["owner_id"])), str(UUID(claim["lease_id"]))
        except (ValueError,KeyError,TypeError,AttributeError):
            raise AccountError(503, SAFE_ERROR) from None
        finish = {**args,"fence":fence}
        try:
            # Reconcile first: an earlier HTTP timeout may have occurred after Auth committed.
            if not self.absent(uid):
                code, data = self.call("DELETE", "/auth/v1/admin/users/"+uid, {"should_soft_delete":False})
                if code not in range(200,300):
                    raise AccountError(503, SAFE_ERROR)
            if not self.absent(uid):
                raise AccountError(503, SAFE_ERROR)
        except AccountError:
            # Explicit user retry only; a failed finish call leaves a durable lease, not success.
            try:
                self.rpc("finish_account_deletion",{**finish,"failed":True})
            except AccountError:
                pass
            return {"status":"pending","reason":"retry"}
        result = self.rpc("finish_account_deletion",finish)
        if result.get("status") not in ("pending","completed"):
            raise AccountError(503, SAFE_ERROR)
        return {"status":result["status"]}


def user_rpc(store, name, body):
    try:
        return store.request("POST", "/rest/v1/rpc/"+name, json=body)
    except AccountError as exc:
        messages = {401:"Sign in again to verify account deletion.",
                    409:"Deletion is pending or verification changed. Resume the existing operation or start verification again.",
                    429:"Deletion verification limit reached. Try again later."}
        raise AccountError(exc.status, messages.get(exc.status, SAFE_ERROR)) from None


def deletion_request(authorization, path, body, limiter, peer):
    # An emergency stop blocks initiation/execution, never the read-only status capability.
    if path.endswith("/status"):
        if not os.getenv("SUPABASE_DELETION_ADMIN_KEY"):
            raise AccountError(503,"Deletion status is unavailable on this server.")
    elif not enabled():
        raise AccountError(503,"Account deletion is not enabled on this server.")
    if not isinstance(body,dict):
        raise AccountError(400,"Invalid deletion request.")
    if path.endswith("/start"):
        if body:
            raise AccountError(400,"No target identity fields are accepted.")
        store = StudentChats(authorization)
        limiter.check(store.user_id)
        data = user_rpc(store,"begin_account_deletion",{})
        if not isinstance(data,dict) or set(data)!={"operation_id","expires_at","methods"}:
            raise AccountError(503,SAFE_ERROR)
        return data
    expected = {"operation_id","receipt"} | ({"confirmation"} if path.endswith("/confirm") else set())
    if set(body)!=expected or not isinstance(body.get("receipt"),str) or not re.fullmatch("[0-9a-f]{64}",body["receipt"]):
        raise AccountError(400,"Only a scoped deletion operation and receipt are accepted.")
    try:
        operation = str(UUID(body["operation_id"]))
    except (ValueError,TypeError,AttributeError):
        raise AccountError(400,"Invalid deletion operation.") from None
    if path.endswith("/confirm"):
        if body["confirmation"] != "DELETE":
            raise AccountError(400,"Type DELETE to confirm irreversible account deletion.")
        store = StudentChats(authorization)
        limiter.check(store.user_id)
        # Narrow user RPC independently checks fresh session, AMR, scope and one-use challenge.
        user_rpc(store,"confirm_account_deletion",{**body,"operation_id":operation})
    else:
        # The random receipt can resume only this already-authorized operation after Auth is gone.
        limiter.check(peer)
    admin = DeletionAdmin()
    if path.endswith("/status"):
        result = admin.rpc("account_deletion_status", {"operation_id":operation,"receipt":body["receipt"]})
        if result.get("status") not in ("pending","completed"):
            raise AccountError(503, SAFE_ERROR)
        return {"status":result["status"]}
    return admin.resume(operation,body["receipt"])
