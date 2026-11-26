from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest

from university_api import pilot_chat
from university_api.pilot_access import PilotError
from university_api.pilot_index_warmup import PilotIndexWarmup


def await_index(warmup, scope):
    end = monotonic() + 2
    while monotonic() < end:
        state, value = warmup.prepare(scope, lambda: pytest.fail("miss after prior build"))
        if state != "preparing":
            return state, value
        sleep(.005)
    pytest.fail("background preparation did not finish")


def test_one_preparer_reuses_unchanged_scope_without_blocking_or_crossing_scope():
    warmup = PilotIndexWarmup()
    started, release = Event(), Event()
    original, calls = object(), []

    def build():
        calls.append("a")
        started.set()
        assert release.wait(2)
        return original

    assert warmup.prepare(("city", "published-v1", "international"), build) == ("preparing", None)
    assert started.wait(1)
    for scope in (("city", "published-v1", "international"),
                  ("city", "published-v1", "local"), ("other", "published-v1", "international")):
        assert warmup.prepare(scope, lambda: pytest.fail("only one encoder can run")) == ("preparing", None)
    release.set()
    assert await_index(warmup, ("city", "published-v1", "international")) == ("ready", original)
    assert calls == ["a"]
    assert warmup.prepare(("city", "published-v2", "international"), lambda: "new") == ("preparing", None)
    assert await_index(warmup, ("city", "published-v2", "international")) == ("ready", "new")
    assert await_index(warmup, ("city", "published-v1", "international")) == ("ready", original)


def test_failed_preparation_reports_unavailable_then_can_be_rebuilt():
    ticks = [1]
    warmup = PilotIndexWarmup(clock=lambda: ticks[0], retry_seconds=2)
    def fail():
        raise ValueError("internal details must not escape the worker")
    assert warmup.prepare("a", fail) == ("preparing", None)
    assert await_index(warmup, "a") == ("unavailable", None)
    ticks[0] = 5
    assert warmup.prepare("a", lambda: "recovered") == ("preparing", None)
    assert await_index(warmup, "a") == ("ready", "recovered")


@pytest.mark.parametrize("state,code", [("preparing","index_preparing"),("unavailable","index_unavailable")])
def test_cold_hosted_chat_does_not_reserve_or_call_a_provider(monkeypatch, state, code):
    handler = SimpleNamespace(headers={"Idempotency-Key": str(uuid4())}, server=SimpleNamespace(
        pilot_application_runtime=object(), pilot_index_warmup=object()))
    monkeypatch.setattr(pilot_chat, "body_json", lambda _: {"question": "How do I withdraw from university?"})
    monkeypatch.setattr(pilot_chat, "hosted_index_snapshot", lambda server, store: (state, None))
    monkeypatch.setattr(pilot_chat, "PilotUsage", lambda *a, **k: pytest.fail("must precede reservation"))
    with pytest.raises(PilotError) as raised:
        pilot_chat.handle_post(handler, object(), "chat")
    assert raised.value.code == code


def test_preparation_cannot_read_sources_for_a_non_student():
    class Store:
        university = "city"
        def require_student(self, _):
            raise PilotError(403, "forbidden", "Forbidden")
        def owner_publications_only(self):
            pytest.fail("must not inspect source metadata")
    with pytest.raises(PilotError) as raised:
        pilot_chat.hosted_index_snapshot(SimpleNamespace(pilot_index_warmup=PilotIndexWarmup()), Store())
    assert raised.value.code == "forbidden"


def test_hot_hosted_chat_passes_prepared_snapshot_into_existing_answer_path(monkeypatch):
    work = SimpleNamespace(reserve=lambda *a: None, fail=lambda _: pytest.fail("unexpected failure"))
    runtime = object()
    handler = SimpleNamespace(headers={"Idempotency-Key": str(uuid4())}, server=SimpleNamespace(
        pilot_application_runtime=runtime, pilot_index_warmup=object()),
        send_json=lambda status, result, **opts: (status, result))
    store = SimpleNamespace(university="city", require_student=lambda _: True)
    snapshot = (["versions"], {"bound": "eligible"}, ({"scope": "city"}, object()))
    monkeypatch.setattr(pilot_chat, "body_json", lambda _: {"question": "How do I withdraw from university?"})
    monkeypatch.setattr(pilot_chat, "hosted_index_snapshot", lambda server, auth: ("ready", snapshot))
    monkeypatch.setattr(pilot_chat, "PilotUsage", lambda auth, **opts: work)
    def answer(auth, usage, question, *args, **kwargs):
        assert (auth, usage, kwargs["application_runtime"], kwargs["hosted_snapshot"]) == (
            store, work, runtime, snapshot)
        return {"status": "answered", "sources": [{"pdf_page": 19}]}
    monkeypatch.setattr(pilot_chat, "ask", answer)
    assert pilot_chat.handle_post(handler, store, "chat") == (
        200, {"status": "answered", "sources": [{"pdf_page": 19}]})


def test_prepared_and_first_use_managed_search_choose_same_sources(monkeypatch):
    from university_api import tenant_corpus as tc

    chunk = tc.Chunk("city", "school-manual", 1, "id", 19, "International Student Handbook",
                     "managed:school-manual", "id", "deadline",
                     ("Students who wish to withdraw must submit a written request.",) * len(tc.LANGUAGES),
                     "managed_pdf", False)
    chunks = {chunk.id: chunk}
    def rank(*args, **kwargs):
        assert kwargs["limit"] == 32
        return [{"id": chunk.id}]
    index = SimpleNamespace(rank=rank)
    monkeypatch.setattr(tc, "tenant_index", lambda *a: index)
    monkeypatch.setattr(tc, "scoped_chunks", lambda *a, **kw: chunks)
    version = [{"document_id": "school-manual", "version": 1, "bundle_sha256": "digest"}]
    q = "I want to withdraw. Do students submit a written request?"
    first_use = tc.select_evidence("city", version, {}, q, "", (), managed=True, owner_publications_only=True)
    prepared = tc.select_evidence("city", version, {}, q, "", (),
                                  prepared=(chunks, index), owner_publications_only=True)
    assert first_use == prepared == (chunk,)
