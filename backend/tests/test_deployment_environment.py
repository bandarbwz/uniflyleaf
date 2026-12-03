import pytest
from university_api.deployment_environment import validate_environment

@pytest.fixture
def staging(monkeypatch):
    settings={'UNIFLYLEAF_ENVIRONMENT':'staging','UNIFLYLEAF_STAGING_PROJECT_REF':'abcdefghijklmnopqrst','SUPABASE_URL':'https://abcdefghijklmnopqrst.supabase.co','SUPABASE_PUBLISHABLE_KEY':'sb_publishable_SYNTHETIC_STAGE_KEY','UNIFLYLEAF_STAGING_SITE_ORIGIN':'https://stage.example.test','ACCOUNT_DELETION_ORIGINS':'https://stage.example.test','GUEST_ALLOWED_ORIGINS':'https://stage.example.test'}
    for k,v in settings.items():monkeypatch.setenv(k,v)
    return monkeypatch

def test_valid_staging_configuration(staging):validate_environment()

@pytest.mark.parametrize('key,value',[('SUPABASE_URL','https://qxowsytjuqrlwxdlkexk.supabase.co'),('UNIFLYLEAF_STAGING_PROJECT_REF','qxowsytjuqrlwxdlkexk'),('UNIFLYLEAF_STAGING_SITE_ORIGIN','https://uniflyleaf.vercel.app'),('ACCOUNT_DELETION_ORIGINS','https://uniflyleaf.vercel.app'),('GUEST_ALLOWED_ORIGINS','*'),('SUPABASE_PUBLISHABLE_KEY','sb_secret_NOT_ALLOWED'),('UNIFLYLEAF_STAGING_PROJECT_REF','<PROJECT>')])
def test_mixed_or_unresolved_staging_rejected(staging,key,value):
    staging.setenv(key,value)
    with pytest.raises(RuntimeError):validate_environment()

def test_production_behavior_unchanged(monkeypatch):
    monkeypatch.delenv('UNIFLYLEAF_ENVIRONMENT',raising=False)
    validate_environment()


@pytest.fixture
def hosted(staging):
    settings = {
        "PILOT_HOSTED_ENABLED": "true", "PILOT_HOSTED_ORIGIN": "https://stage.example.test",
        "PILOT_SUPABASE_PROJECT_REF": "abcdefghijklmnopqrst", "PILOT_RUNTIME_MODE": "application",
        "PILOT_TENANT_CHAT_ENABLED": "true", "PILOT_MEMBERSHIPS_ENABLED": "true",
        "PILOT_PUBLICATIONS_ENABLED": "true",
    }
    for key, value in settings.items():
        staging.setenv(key, value)
    return staging


def test_hosted_default_disabled_and_production_project_fence(monkeypatch):
    from university_api.deployment_environment import hosted_pilot_config
    monkeypatch.delenv("PILOT_HOSTED_ENABLED", raising=False)
    assert hosted_pilot_config() is None
    for key, value in {
        "PILOT_HOSTED_ENABLED": "true", "PILOT_HOSTED_ORIGIN": "https://uniflyleaf.vercel.app",
        "PILOT_SUPABASE_PROJECT_REF": "abcdefghijklmnopqrst", "PILOT_RUNTIME_MODE": "application",
        "SUPABASE_URL": "https://abcdefghijklmnopqrst.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_SYNTHETIC_KEY",
        "UNIFLYLEAF_ENVIRONMENT": "production",
        "PILOT_TENANT_CHAT_ENABLED": "true", "PILOT_MEMBERSHIPS_ENABLED": "true",
        "PILOT_PUBLICATIONS_ENABLED": "true",
    }.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError, match="production identity"):
        hosted_pilot_config()


@pytest.mark.parametrize("key,value", [
    ("PILOT_HOSTED_ENABLED", "1"), ("PILOT_RUNTIME_MODE", "mock"), ("PILOT_PUBLICATIONS_ENABLED", ""),
    ("PILOT_HOSTED_ORIGIN", "https://stage.example.test.evil.test"),
    ("PILOT_HOSTED_ORIGIN", "https://user@stage.example.test"),
    ("PILOT_HOSTED_ORIGIN", "http://stage.example.test"), ("PILOT_SUPABASE_PROJECT_REF", "bbbbbbbbbbbbbbbbbbbb"),
    ("SUPABASE_PUBLISHABLE_KEY", "sb_secret_never_public"),
    ("SUPABASE_URL", "https://abcdefghijklmnopqrst.supabase.co.evil.test"),
])
def test_hosted_refuses_uncertain_mix(hosted, key, value):
    from university_api.deployment_environment import hosted_pilot_config
    hosted.setenv(key, value)
    with pytest.raises(RuntimeError):
        hosted_pilot_config()


def test_http_boundary_dispatches_only_same_origin_and_has_no_local_onboarding(hosted, monkeypatch):
    from email.message import Message
    from types import SimpleNamespace
    from university_api import serve_chat
    from university_api.deployment_environment import hosted_pilot_config

    config = hosted_pilot_config()
    assert config.browser_config()["project_ref"] == "abcdefghijklmnopqrst"
    server = SimpleNamespace(pilot_hosted_config=config, hosted_schema_ready=lambda: True)
    calls = []

    def capture_route(handler):
        calls.append(handler.path)
        handler.send_json(200, {"routed": True})
        return True

    monkeypatch.setattr(serve_chat, "route_pilot_chat", capture_route)

    class Handler(serve_chat.PilotHTTPGuard):
        def send_json(self, status, body, **_):
            self.result = (status, body)

    def invoke(path, method="GET", origin=None, fetch_site="same-origin", marker=config.origin, duplicate=None):
        handler = Handler()
        handler.server, handler.path, handler.command, handler.headers = server, path, method, Message()
        for header, value in [("X-UniFlyleaf-Site-Origin", marker), ("Origin", origin), ("Sec-Fetch-Site", fetch_site)]:
            if value is not None:
                handler.headers[header] = value
        if duplicate is not None:
            handler.headers["X-UniFlyleaf-Site-Origin"] = duplicate
        assert handler.route_pilot_request()
        return handler.result

    for where in ("/api/pilot/local/dns", "/api/pilot/dev", "/api/pilot/local-auth/logout"):
        assert invoke(where)[0] == 404
    assert invoke("/api/pilot/hosted-config")[1] == config.browser_config()
    assert invoke("/api/pilot/hosted-config", marker=None)[0] == 403
    assert invoke("/api/pilot/hosted-config", fetch_site="same-site")[0] == 403
    assert invoke("/api/pilot/hosted-config", origin="https://other.example.test")[0] == 403
    assert invoke("/api/pilot/hosted-config", duplicate="https://other.example.test")[0] == 403
    assert invoke("/api/pilot/applications", "POST", origin=config.origin)[0] == 503
    assert invoke("/api/pilot/universities/abc-123/admin/students/invitations/bulk", "POST", origin=config.origin)[0] == 503
    assert invoke("/api/pilot/universities/abc-123/admin/settings/invitations", "POST", origin=config.origin)[0] == 503
    assert invoke("/api/pilot/context", "POST", origin="https://other.example.test")[0] == 403
    assert invoke("/api/pilot/context", "POST")[0] == 403
    assert invoke("/api/pilot/context", "POST", origin=config.origin) == (200, {"routed": True})
    assert invoke("/api/pilot/contexts") == (200, {"routed": True})
    assert calls == ["/api/pilot/context", "/api/pilot/contexts"]


def test_hosted_readiness_uses_only_owned_schema_origin_and_public_key(hosted, monkeypatch):
    from university_api import deployment_environment as deployment
    calls = []

    class Response:
        def __init__(self, code=200, pieces=(b'{"schema":"pilot-', b'0211"}')):
            self.status_code, self.pieces = code, pieces

        def iter_content(self, *, chunk_size):
            yield from self.pieces

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    responses = iter([Response(), Response(403), Response(pieces=(b"0" * 161,))])
    def post(url, **options):
        calls.append((url, options))
        return next(responses)

    monkeypatch.setattr(deployment.requests, "post", post)
    config = deployment.hosted_pilot_config()
    assert deployment.hosted_database_ready(config) is True
    assert deployment.hosted_database_ready(config) is False
    assert deployment.hosted_database_ready(config) is False
    for url, call in calls:
        assert url == config.supabase_url + "/rest/v1/rpc/pilot_hosted_schema_ready"
        assert call["headers"] == {"apikey": config.publishable_key}
        assert call["json"] == {} and call["allow_redirects"] is False


def test_application_server_cannot_open_legacy_routes_or_bind_public_without_hosted_gate(monkeypatch):
    from university_api import serve_chat

    def no_socket(*args, **kwargs):
        pytest.fail("unsafe server reached socket activation")

    monkeypatch.delenv("PILOT_HOSTED_ENABLED", raising=False)
    monkeypatch.setattr(serve_chat.ApplicationRuntime, "from_environment", lambda: object())
    monkeypatch.setattr(serve_chat.ThreadingHTTPServer, "__init__", no_socket)
    with pytest.raises(RuntimeError, match="--pilot-only"):
        serve_chat.ChatServer()
    with pytest.raises(RuntimeError, match="explicitly enabled"):
        serve_chat.ChatServer(host="0.0.0.0", pilot_only=True)


def test_local_http_exercises_hosted_guard_and_supabase_session_handoff(hosted, monkeypatch):
    import json
    from http.client import HTTPConnection
    from threading import Thread
    from types import SimpleNamespace
    from university_api import private_chats, serve_chat

    replies = {"contexts": [{"role":"student"}], "restrictions":[]}
    outbound = []
    probe_count = []

    def synthetic_supabase(method, url, *, headers, **options):
        assert url.startswith("https://abcdefghijklmnopqrst.supabase.co/")
        assert headers["Authorization"] == "Bearer hosted-session-fixture"
        assert options["allow_redirects"] is False
        outbound.append((method, url.rsplit("/",1)[-1]))
        value = {"id":"40000000-0000-4000-8000-000000000001", "is_anonymous":False}
        if url.endswith("/rest/v1/rpc/pilot_contexts"):
            value = replies
        return SimpleNamespace(status_code=200, json=lambda: value, content=b"{}")

    monkeypatch.setattr(private_chats.requests, "request", synthetic_supabase)
    monkeypatch.setattr(serve_chat.ApplicationRuntime, "from_environment", lambda: object())
    def ready(config):
        probe_count.append(config.project_ref)
        return True
    monkeypatch.setattr(serve_chat, "hosted_database_ready", ready)
    headers = {"X-UniFlyleaf-Site-Origin":"https://stage.example.test","Sec-Fetch-Site":"same-origin"}
    with serve_chat.ChatServer(0, "127.0.0.1", pilot_only=True) as backend:
        runner = Thread(target=backend.serve_forever, daemon=True)
        runner.start()
        try:
            def get(path, headers=None):
                conn = HTTPConnection("127.0.0.1", backend.server_port, timeout=3)
                try:
                    conn.request("GET", path, headers=headers or {})
                    response = conn.getresponse()
                    return (response.status, json.loads(response.read())
                            if response.getheader("Content-Type").startswith("application/json") else None)
                finally:
                    conn.close()
            assert get("/health")[0] == 200
            assert get("/ready") == (200, {"status":"ready","service":"pilot"})
            assert get("/api/pilot/hosted-config", headers)[0] == 200
            assert get("/api/pilot/contexts", headers)[0] == 401
            assert get("/api/pilot/contexts", {**headers,"Origin":"https://untrusted.example.test"})[0] == 403
            assert get("/api/pilot/local/inbox", headers)[0] == 404
            assert get("/api/chat/options", headers)[0] == 404
            assert not outbound
            assert get("/api/pilot/contexts", {**headers,"Authorization":"Bearer hosted-session-fixture"}) == (200,replies)
            assert outbound == [("GET", "user"), ("POST", "pilot_contexts")]
            assert len(probe_count) == 1
        finally:
            backend.shutdown()
            runner.join(timeout=3)
