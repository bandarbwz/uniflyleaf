"""Local HTTP pilot contracts with synthetic Supabase Auth and PostgREST responses."""

from http.client import HTTPConnection
import json
from threading import Thread
from types import SimpleNamespace

import pytest

from university_api.pilot_access import PilotAccess, PilotError
from university_api.serve_chat import ChatServer


CITY = "10000000-0000-4000-8000-000000000001"
OTHER = "10000000-0000-4000-8000-000000000002"
USER = "20000000-0000-4000-8000-000000000003"
INVITATION = "30000000-0000-4000-8000-000000000001"
TOKEN = "f" * 64
BASE = "/api/pilot/universities"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "synthetic-key")
    monkeypatch.setenv("PILOT_MEMBERSHIPS_ENABLED", "true")
    calls = []

    def mock_request(method, url, *, headers, **kwargs):
        assert url.startswith("http://127.0.0.1:9/")
        path = url.removeprefix("http://127.0.0.1:9")
        authorization = headers["Authorization"]
        calls.append((method, path, kwargs))
        status = 200
        if path == "/auth/v1/user":
            status = 401 if authorization == "Bearer invalid" else 200
            data = {"id": USER, "is_anonymous": authorization == "Bearer guest"}
        elif path == "/rest/v1/pilot_memberships":
            data = [] if kwargs["params"].get("university_id") == "eq." + OTHER else [
                {"university_id": CITY, "role": "university_admin" if authorization == "Bearer owner" else "student",
                 "pilot_universities": {"slug": "city-test", "display_name": "City Test"}}]
        elif path.endswith("/pilot_accept_invitation"):
            data = {"university_id": CITY, "role": "student"}
        elif path.endswith("/pilot_invite_student"):
            data = {"error": "seat_limit"}
        elif path.endswith("/pilot_admin_access"):
            data = {"owner": authorization == "Bearer owner", "permissions": []}
        elif path.endswith("/pilot_seat_capacity"):
            data = {"error": "synthetic private provider detail"}
        elif path.endswith("/pilot_revoke_invitation") or path.endswith("/pilot_revoke_student"):
            data = {"status": "revoked"}
        else:
            raise AssertionError("Unexpected request " + path)
        return SimpleNamespace(status_code=status, json=lambda: data, content=json.dumps(data).encode())

    monkeypatch.setattr("university_api.private_chats.requests.request", mock_request)
    with ChatServer(0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def send(path, *, method="GET", auth="Bearer student", body=None):
            headers = {"Content-Type": "application/json"}
            if auth is not None:
                headers["Authorization"] = auth
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request(method, path, None if body is None else json.dumps(body), headers)
                response = connection.getresponse()
                return response.status, json.loads(response.read()), response.getheader("Cache-Control")
            finally:
                connection.close()

        try:
            yield send, calls
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_default_off_and_existing_public_routes(client, monkeypatch):
    send, calls = client
    monkeypatch.delenv("PILOT_MEMBERSHIPS_ENABLED")
    assert send(BASE)[0] == 404
    assert send("/health")[0] == 200
    assert send("/api/chat/options")[0] == 200
    assert not calls


@pytest.mark.parametrize("bearer,status,code", [
    (None, 401, "sign_in_required"), ("Bearer invalid", 401, "sign_in_required"),
    ("Bearer guest", 403, "forbidden"),
])
def test_guests_and_invalid_sessions_cannot_access_pilot(client, bearer, status, code):
    send, calls = client
    actual, payload, cache = send(BASE, auth=bearer)
    assert actual == status and payload["code"] == code and cache == "no-store"
    assert all(call[1] == "/auth/v1/user" for call in calls)


def test_selector_is_only_an_rls_filter_and_student_cannot_be_admin(client):
    send, calls = client
    assert send(BASE)[1]["memberships"][0]["university_id"] == CITY
    assert send(f"{BASE}/{OTHER}")[0] == 403
    assert calls[-1][2]["params"]["university_id"] == "eq." + OTHER
    assert send(f"{BASE}/{CITY}")[1]["role"] == "student"
    assert PilotAccess("Bearer student").require_student(CITY)["role"] == "student"
    with pytest.raises(PilotError, match="University access"):
        PilotAccess("Bearer student").require_admin(CITY)
    assert send(f"{BASE}/invalid")[0] == 400


def test_invitation_route_rejects_client_identity_and_token_is_post_only(client):
    send, calls = client
    path = f"{BASE}/{CITY}/invitations/accept"
    assert send(path, method="POST", body={"token": TOKEN, "user_id": USER})[0] == 400
    assert send(path + "?token=" + TOKEN)[0] == 404
    assert all(call[1] == "/auth/v1/user" for call in calls)
    status, result, cache = send(path, method="POST", body={"token": TOKEN})
    assert status == 200 and result == {"university_id": CITY, "role": "student"} and cache == "no-store"
    assert calls[-1][2]["json"] == {"p_university": CITY, "p_token": TOKEN}


def test_revoke_routes_pass_target_but_never_acting_identity(client):
    send, calls = client
    for action, field, target, parameter in (
        ("invitations/revoke", "invitation_id", INVITATION, "p_invitation"),
        ("students/revoke", "user_id", USER, "p_student"),
    ):
        assert send(f"{BASE}/{CITY}/{action}", method="POST", body={field: target})[0] == 200
        assert calls[-1][2]["json"] == {"p_university": CITY, parameter: target}


def test_known_conflict_is_structured_and_unknown_error_is_redacted(client):
    send, _ = client
    status, payload, _ = send(f"{BASE}/{CITY}/invitations", method="POST",
                              body={"email": "student@example.invalid"})
    assert status == 409 and payload["code"] == "seat_limit"
    assert send(f"{BASE}/{CITY}/capacity")[0] == 403
    status, payload, _ = send(f"{BASE}/{CITY}/capacity", auth="Bearer owner")
    assert status == 503 and payload["code"] == "unavailable"
    assert "synthetic private" not in str(payload)
