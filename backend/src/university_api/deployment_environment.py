"""Fail-closed optional staging isolation. Production startup keeps its existing behavior."""
import base64
from dataclasses import dataclass
import os
import hashlib
import json
import re
from urllib.parse import urlsplit

import requests

PRODUCTION_KEY_DIGEST="2845a1fb7c79150870dbf62aa4479561eb618fb79b5fc1d2dae9c0f924ecb3f5"
PRODUCTION_REF="qxowsytjuqrlwxdlkexk"
PRODUCTION_ORIGINS={"https://uniflyleaf.vercel.app","https://university-student-assistant.vercel.app","https://university-handbook-pilot.onrender.com"}

def validate_environment():
    mode=os.getenv("UNIFLYLEAF_ENVIRONMENT","production")
    if mode=="production":return
    if mode!="staging":raise RuntimeError("Unknown deployment environment.")
    ref=os.getenv("UNIFLYLEAF_STAGING_PROJECT_REF","")
    url=os.getenv("SUPABASE_URL","")
    site=os.getenv("UNIFLYLEAF_STAGING_SITE_ORIGIN","")
    parsed=urlsplit(site)
    if not re.fullmatch("[a-z0-9]{20}",ref) or ref==PRODUCTION_REF or url!="https://"+ref+".supabase.co":
        raise RuntimeError("Mixed or unresolved staging Supabase configuration.")
    if site in PRODUCTION_ORIGINS or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or not parsed.netloc or not (parsed.scheme=="https" or parsed.scheme=="http" and parsed.hostname in ("localhost","127.0.0.1","::1")):
        raise RuntimeError("Invalid staging site origin.")
    if not re.fullmatch("sb_publishable_[A-Za-z0-9_-]{10,}",os.getenv("SUPABASE_PUBLISHABLE_KEY","")) or hashlib.sha256(os.getenv("SUPABASE_PUBLISHABLE_KEY","").encode()).hexdigest()==PRODUCTION_KEY_DIGEST:
        raise RuntimeError("Staging requires its own public publishable key.")
    if any(os.getenv(name,"")!=site for name in ("ACCOUNT_DELETION_ORIGINS","GUEST_ALLOWED_ORIGINS")):
        raise RuntimeError("Staging origins must match only the staging site.")


def descriptor():
    # Public configuration identity only, never keys, URLs with credentials or account data.
    host=urlsplit(os.getenv("SUPABASE_URL","")).hostname or ""
    match=re.fullmatch(r"([a-z0-9]{20})\.supabase\.co",host)
    return {"environment":os.getenv("UNIFLYLEAF_ENVIRONMENT","production"),"project_ref":match[1] if match else None}

@dataclass(frozen=True, repr=False)
class HostedPilotConfig:
    environment: str
    project_ref: str
    supabase_url: str
    origin: str
    publishable_key: str

    def browser_config(self):
        # This is the public Supabase browser key, never an inference or worker secret.
        return {"environment": self.environment, "project_ref": self.project_ref,
                "supabase_url": self.supabase_url, "origin": self.origin,
                "publishable_key": self.publishable_key}


def _public_project_key(key, ref):
    if not isinstance(key, str) or len(key) > 4096:
        return False
    if re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{10,}", key):
        return True
    # Older Supabase projects may still expose an anon JWT. Its claims only
    # identify it as a publishable key; Supabase verifies the signature.
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", key):
            return False
        body = key.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return claims.get("role") == "anon" and claims.get("ref") == ref
    except (ValueError, AttributeError, TypeError, RecursionError):
        return False


def _https_origin(value):
    try:
        parsed = urlsplit(value)
        return (parsed.scheme == "https" and bool(parsed.hostname) and parsed.port is None
                and parsed.netloc == parsed.hostname and value == "https://" + parsed.hostname
                and bool(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", parsed.hostname))
                and parsed.hostname not in {"localhost", "127.0.0.1"})
    except (ValueError, TypeError):
        return False


def hosted_pilot_config():
    enabled = os.getenv("PILOT_HOSTED_ENABLED", "false")
    if enabled == "false":
        return None
    if enabled != "true":
        raise RuntimeError("Invalid hosted Pilot configuration.")
    mode = os.getenv("UNIFLYLEAF_ENVIRONMENT", "production")
    origin = os.getenv("PILOT_HOSTED_ORIGIN", "")
    ref = os.getenv("PILOT_SUPABASE_PROJECT_REF", "")
    base = os.getenv("SUPABASE_URL", "")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    if (os.getenv("PILOT_RUNTIME_MODE") != "application"
            or any(os.getenv(flag) != "true" for flag in ("PILOT_TENANT_CHAT_ENABLED",
                   "PILOT_MEMBERSHIPS_ENABLED", "PILOT_PUBLICATIONS_ENABLED"))
            or not re.fullmatch("[a-z0-9]{20}", ref)
            or base != f"https://{ref}.supabase.co"
            or not _public_project_key(key, ref) or not _https_origin(origin)):
        raise RuntimeError("Hosted Pilot requires an enabled application runtime, a pinned HTTPS project and an explicit site origin.")
    if mode == "production":
        if ref != PRODUCTION_REF or origin not in PRODUCTION_ORIGINS - {"https://university-handbook-pilot.onrender.com"}:
            raise RuntimeError("Hosted Pilot production identity does not match the existing deployment.")
    elif mode == "staging":
        validate_environment()
        if (ref != os.getenv("UNIFLYLEAF_STAGING_PROJECT_REF")
                or origin != os.getenv("UNIFLYLEAF_STAGING_SITE_ORIGIN")):
            raise RuntimeError("Hosted Pilot staging identity does not match the configured project and site.")
    else:
        raise RuntimeError("Unknown hosted Pilot environment.")
    return HostedPilotConfig(mode, ref, base, origin, key)


def hosted_pilot_request_allowed(handler):
    config = getattr(handler.server, "pilot_hosted_config", None)
    if config is None:
        return False
    # The same-origin proxy is the only browser integration; there is no CORS
    # grant or credentials by cookie. Origin is an additional gate, not auth.
    for key in ("X-UniFlyleaf-Site-Origin", "Origin", "Sec-Fetch-Site"):
        if len(handler.headers.get_all(key) or ()) > 1:
            return False
    marker = handler.headers.get("X-UniFlyleaf-Site-Origin")
    origin = handler.headers.get("Origin")
    fetch_site = handler.headers.get("Sec-Fetch-Site")
    if marker != config.origin or fetch_site not in (None, "same-origin"):
        return False
    if origin is not None:
        return origin == config.origin
    return handler.command in {"GET", "HEAD"} and fetch_site == "same-origin"


def hosted_database_ready(config):
    # No admin/worker tokens, user identity, or inference credentials enter
    # this bounded read-only query, and redirects to other hosts are forbidden.
    try:
        response = requests.post(config.supabase_url + "/rest/v1/rpc/pilot_hosted_schema_ready",
                                 headers={"apikey": config.publishable_key}, json={},
                                 timeout=(2, 3), allow_redirects=False, stream=True)
        with response:
            if response.status_code != 200:
                return False
            data = bytearray()
            for chunk in response.iter_content(chunk_size=160):
                data.extend(chunk)
                if len(data) > 160:
                    return False
            return json.loads(data) == {"schema": "pilot-0211"}
    except (requests.RequestException, ValueError, RecursionError):
        return False
