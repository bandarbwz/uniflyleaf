"""The local publication privacy verdict caches no manifest text."""

from hashlib import sha256
import json

import pytest

from university_api import pilot_disclosure_privacy as privacy, tenant_corpus as corpus
from university_api.pilot_access import PilotError


SAFE = {"id": "safe-chunk", "page": 4, "text": "Students must submit the application before the effective deadline."}
PUBLIC = {"id": "public-chunk", "page": 3, "text": "Students may submit a request using the official form."}
RESTRICTED = {"id": "restricted-chunk", "page": 1, "text": "Strictly confidential: internal use only."}


def raw(*items, title="University academic rules"):
    return json.dumps({"title": title, "kind": "pdf", "chunks": items}, separators=(",", ":"))


def digest(text):
    return sha256(text.encode()).hexdigest()


def registry(manifest, *, tenant="tenant-one", source="document-one", version=1):
    return {"university_id": tenant, "document_id": source, "version": version, "bundle_sha256": digest(manifest)}


def project(reg, *parts):
    result = raw(*parts)
    return reg["bundle_sha256"], result, digest(result)


def read(reg, payload):
    return corpus.managed_units(reg["university_id"], reg, payload)


@pytest.fixture(autouse=True)
def clean_memo():
    corpus._document_classification.clear()
    yield
    corpus._document_classification.clear()


def test_projection_that_omits_restriction_is_still_local_before_and_after_full_verdict():
    full = raw(RESTRICTED, SAFE)
    reg = registry(full)
    projected = project(reg, SAFE)
    unknown = read(reg, projected)[0]
    assert unknown.external_restricted is True and not corpus._document_classification
    assert all(chunk.external_restricted for chunk in read(reg, full))
    known = read(reg, projected)[0]
    assert known.external_restricted is True
    assert known.citation() == unknown.citation()
    assert known.wording("en") == SAFE["text"]


def test_known_complete_positive_result_allows_only_its_bound_projection(monkeypatch):
    full = raw(PUBLIC, SAFE)
    reg = registry(full)
    projected = project(reg, SAFE)
    classify = privacy.restricted_document
    calls = []

    def count(*args):
        calls.append(1)
        return classify(*args)

    monkeypatch.setattr(privacy, "restricted_document", count)
    cold = read(reg, projected)[0]
    assert cold.external_restricted and not calls
    original = read(reg, full)
    assert all(not chunk.external_restricted for chunk in original)
    clear = read(reg, projected)[0]
    assert not clear.external_restricted and clear.citation() == cold.citation()
    assert clear.wording("en") == cold.wording("en")
    assert read(reg, full) == original and calls == [1]
    # The binding folds authorisation metadata into an opaque digest, not a
    # cache entry with title, UUID, source bytes or passages embedded.
    assert list(corpus._document_classification.values()) == [False]
    assert all(type(k) is bytes and len(k) == 32 for k in corpus._document_classification)
    for changed in ({**reg, "university_id": "tenant-two"}, {**reg, "document_id": "other-document"},
                    {**reg, "version": 2}, {**reg, "bundle_sha256": digest(raw(SAFE))}):
        assert read(changed, project(changed, SAFE))[0].external_restricted
    with pytest.raises(PilotError, match="sources are unavailable"):
        corpus.managed_units("tenant-two", reg, full)
    assert calls == [1]


def test_retrieval_validation_stays_before_cache_and_invalid_input_cannot_seed_it():
    raw_duplicate = raw(SAFE, SAFE)
    reg = registry(raw_duplicate)
    with pytest.raises(PilotError, match="sources are unavailable"):
        read(reg, raw_duplicate)
    assert not corpus._document_classification
    full = raw(SAFE, PUBLIC)
    reg = registry(full)
    assert not read(reg, full)[0].external_restricted
    with pytest.raises(PilotError, match="sources are unavailable"):
        read(reg, (reg["bundle_sha256"], raw(SAFE), "0" * 64))
    with pytest.raises(PilotError, match="sources are unavailable"):
        read(reg, raw(PUBLIC))
    assert list(corpus._document_classification.values()) == [False]


def test_evicted_full_verdict_fails_closed_and_equal_digest_tuple_does_not_warm(monkeypatch):
    monkeypatch.setattr(corpus, "DOCUMENT_CLASSIFICATION_LIMIT", 1)
    first = raw(PUBLIC, SAFE)
    reg = registry(first)
    assert read(reg, (digest(first), first, digest(first)))[0].external_restricted
    assert not corpus._document_classification
    assert not read(reg, first)[0].external_restricted
    second = raw(PUBLIC)
    assert not read(registry(second, source="another"), second)[0].external_restricted
    assert len(corpus._document_classification) == 1
    assert read(reg, project(reg, SAFE))[0].external_restricted
