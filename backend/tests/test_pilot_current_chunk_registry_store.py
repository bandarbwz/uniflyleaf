"""Managed registry routing and fail-closed response contracts without I/O."""
from types import SimpleNamespace
from uuid import UUID

import pytest

from university_api.pilot_access import PilotError
from university_api.pilot_chat import PilotChatStore

CITY, FOREIGN, DOC, CHUNK, ANOTHER = (str(UUID(int=i)) for i in range(1, 6))
VERSION = {
    "university_id": CITY, "document_id": DOC, "version": 1, "effective_at": "2026-11-25T00:00:00Z",
    "bundle_sha256": "1"*64,
}
ROW = {"id": CHUNK, "university_id": CITY, "document_id": DOC, "version": 1, "pdf_page": 3}


def managed_store(data):
    def forbidden(*_args, **_kwargs):
        pytest.fail("managed registry must not access the legacy table path")

    calls = []
    store = PilotChatStore.__new__(PilotChatStore)
    store.university, store.rows = CITY, forbidden

    def rpc(*args):
        calls.append(args)
        return data

    store.rpc = rpc
    return store, calls


def test_managed_registry_filters_new_or_unrequested_versions_without_legacy_table():
    current = {**ROW, "version": 2, "id": ANOTHER}
    store, calls = managed_store({"chunks": [ROW, current]})
    assert store._registrations([VERSION], True) == {CHUNK: ROW}
    assert calls == [("pilot_current_chunk_registry", CITY)]


def test_empty_managed_snapshot_never_loads_any_registry():
    store, calls = managed_store({"chunks": [ROW]})
    assert store._registrations([], True) == {}
    assert store._registrations([{**VERSION, "effective_at": None}], True) == {}
    assert not calls


@pytest.mark.parametrize("payload", [
    {},
    {"chunks": None},
    {"chunks": [ROW, ROW]},
    {"chunks": [{**ROW, "university_id": FOREIGN}]},
    {"chunks": [{**ROW, "id": "invalid"}]},
    {"chunks": [{**ROW, "version": True}]},
    {"chunks": [{**ROW, "pdf_page": 0}]},
    {"chunks": [{**ROW, "text": "metadata-only route must not include source text"}]},
])
def test_inconsistent_managed_registry_fails_closed(payload):
    store, _ = managed_store(payload)
    with pytest.raises(PilotError) as failure:
        store._registrations([VERSION], True)
    assert (failure.value.status, failure.value.code) == (503, "unavailable")


def test_foreign_snapshot_is_rejected_before_rpc():
    store, calls = managed_store({"chunks": [ROW]})
    with pytest.raises(PilotError) as failure:
        store._registrations([{**VERSION, "university_id": FOREIGN}], True)
    assert failure.value.code == "unavailable" and not calls


def test_managed_rpc_unavailable_propagates_without_legacy_fallback():
    store, _ = managed_store({})

    def missing(*args):
        raise PilotError(503, "unavailable", "Pilot registry is unavailable.")

    store.rpc = missing
    with pytest.raises(PilotError, match="registry is unavailable"):
        store._registrations([VERSION], True)


def test_legacy_registry_uses_original_source_chunks_path():
    def forbidden(*args):
        pytest.fail("legacy path must not query the managed RPC")

    calls = []

    def rows(*args, **kwargs):
        calls.append((args, kwargs))
        return [ROW]

    store = SimpleNamespace(rows=rows, rpc=forbidden)
    assert PilotChatStore._registrations(store, (), False) == {CHUNK: ROW}
    assert calls == [(("source_chunks", "id,university_id,document_id,version,pdf_page"), {"order": "id"})]


def test_reauthorization_rejects_removed_registration_before_answer_release():
    data = {"chunks": [ROW]}
    store, _ = managed_store(data)
    store.require_membership = lambda university: None
    store.owner_publications_only = lambda: True
    store._versions = lambda owner_only: [VERSION]
    registry = store._registrations([VERSION], True)
    store.authorize_current([VERSION], registry)
    data["chunks"] = []
    with pytest.raises(PilotError) as failure:
        store.authorize_current([VERSION], registry)
    assert (failure.value.status, failure.value.code) == (409, "source_changed")
