"""Keep editorial review complete and enforce fresh scope on reused plans."""

from threading import Event

import numpy as np
import pytest
from university_api import pilot_knowledge_review as review
from university_api import onnx_retrieval
from university_api.pilot_claims import semantic_pairs


class Editor:
    university = "tenant-a"

    def __init__(self):
        self.targets = ["faculty-a"]
        self.calls = 0

    def rpc(self, name, university, **payload):
        assert name == "pilot_academic_comparison" and university == self.university
        self.calls += 1
        return {"draft": self.targets, "published": [], "entities": {}}


def test_hosted_review_is_bounded_side_effect_free_and_rechecks_scope(monkeypatch):
    monkeypatch.setattr(review, "_REVIEW_JOB", None)
    entered, finish = Event(), Event()
    operations = []

    def compare(ctx, draft, *, scope, bounded):
        assert vars(ctx) == {"university": "tenant-a"}
        operations.append((tuple(scope["draft"]), bounded))
        entered.set()
        assert finish.wait(2)
        return tuple(scope["draft"])

    monkeypatch.setattr(review, "publication_plan", compare)
    store = Editor()
    draft = {"status":"approved", "id":"draft", "revision":3, "snapshot":"registry-a"}
    assert review.hosted_review(store, draft) is None
    assert entered.wait(1)
    assert review.hosted_review(store, draft) is None
    changed = dict(draft, snapshot="registry-b")
    assert review.hosted_review(store, changed) is None  # No unbounded queue.
    first = review._REVIEW_JOB[1]
    finish.set()
    assert first.result(timeout=2) == ("faculty-a",)
    assert review.hosted_review(store, draft) == ("faculty-a",)
    store.targets = ["faculty-b"]
    assert review.hosted_review(store, draft) is None
    assert review._REVIEW_JOB[1].result(timeout=2) == ("faculty-b",)
    assert review.hosted_review(store, draft) == ("faculty-b",)
    assert store.calls == 6
    assert operations == [(("faculty-a",), True), (("faculty-b",), True)]


def test_bounded_model_batches_include_entire_authorized_corpus(monkeypatch):
    seen = []
    def vectorize(tenant, entries):
        assert len(entries) <= 2 and tenant == "tenant"
        seen.extend([item[0] for item in entries])
        return np.asarray([[1., 0.] if text == "target" else [0., 1.] for _, text in entries])
    monkeypatch.setattr(onnx_retrieval, "_owner_batch", vectorize)
    draft = [{"id":"p", "text":"target"}]
    corpus = [{"id":str(i),"text":"unrelated"} for i in range(139)] + [{"id":"last","text":"target"}]
    assert semantic_pairs("tenant", draft, corpus, bounded=True) == {(0,139):1.0}
    assert seen == ["p", *(str(i) for i in range(139)), "last"]


def test_conflict_flags_cannot_overflow_review_capacity(monkeypatch):
    monkeypatch.setattr(onnx_retrieval, "publication_vectors",
                        lambda _, entries: np.tile([1.,0.], (len(entries),1)))
    corpus = [{"id":str(i), "text":"shared"} for i in range(400)]
    assert len(semantic_pairs("tenant", [{"id":"p","text":"shared"}], corpus, bounded=True)) == 71
