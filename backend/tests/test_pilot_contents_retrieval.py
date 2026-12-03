"""Navigation exclusions are structural, optional, and leave originals unchanged."""

from dataclasses import replace

import numpy as np
import pytest

from university_api import onnx_retrieval, tenant_corpus as corpus
from university_api.hybrid_retrieval import HybridRetriever


CONTENTS = ("CONTENTS NO CONTENT PAGE 1. Library loans 3 2. Tuition refunds 4 "
            "3. Assessment appeals 5 4. Timetable adjustments 6 5. Evening classes 8 "
            "6. Campus facilities 8 7. Orientation bookings 9 8. Graduate registration 11")
POLICY = "Students may submit assessment appeals within five working days and must keep the receipt."
OTHER = "Students may submit assessment appeals within seven working days if the evidence arrived late."


def chunk(ident, text=CONTENTS):
    return corpus.Chunk("synthetic-campus", "edition-2", 2, ident, 7, "Generic Handbook", "managed",
                        ident, "deadline", (text,), "managed_pdf", False)


@pytest.mark.parametrize("text", [
    CONTENTS.replace("CONTENTS NO CONTENT PAGE ", ""),  # No invented continuation decision.
    CONTENTS.replace("5. Evening classes 8", "5. Evening classes 80-100 A 4.00"),
    CONTENTS.replace("3. Assessment appeals 5", "3. Assessment appeals RM 150"),
    CONTENTS.replace("4. Timetable adjustments 6", "4. Timetable adjustments from 50%"),
    CONTENTS + " Students must retain the receipt.",
    CONTENTS + " Applications within seven days remain eligible.",
    CONTENTS.replace("6. Campus facilities 8", "6. Submit the documentation 8"),
    CONTENTS.replace("7. Orientation bookings 9", "7. Orientation bookings 2"),
    "Table of contents 1. Fees 2 2. Grades 3",
])
def test_ambiguous_and_operational_material_is_never_filtered(text):
    assert not corpus.unambiguous_contents(chunk("ordinary", text))


def test_an_explicit_dense_ordinal_page_index_is_detected_without_document_identity():
    assert corpus.unambiguous_contents(chunk("navigation"))
    assert not corpus.unambiguous_contents(replace(chunk("navigation"), kind="managed_instruction"))


def test_only_policy_mode_suppresses_explicit_contents_and_keeps_all_substantive_competitors(monkeypatch):
    index_heading, rules1, rules2 = chunk("directory"), chunk("rule1", POLICY), chunk("rule2", OTHER)
    data = {row.id: row for row in [index_heading, rules1, rules2]}
    monkeypatch.setattr(corpus, "scoped_chunks", lambda *_a, **_kw: data)
    monkeypatch.setattr(corpus, "revision_key", lambda *_a: ("synthetic-campus", (1,)))
    calls = []

    class Index:
        def rank(self, question, previous="", limit=16, *, exclude_candidates=()):
            calls.append(exclude_candidates)
            return [{"id": key} for key in data if key not in exclude_candidates]

    monkeypatch.setattr(corpus, "tenant_index", lambda *_a, **_kw: Index())
    def get(question, owner_only=True):
        return corpus.select_evidence("synthetic-campus", [True], {}, question, "", set(), managed={True: True},
                                      owner_publications_only=owner_only)

    assert get("How do assessment appeals work?") == (rules1, rules2)
    assert index_heading in get("Which page describes assessment appeals?")
    assert index_heading in get("Where is the assessment appeals section?")
    assert index_heading in get("How do assessment appeals work?", owner_only=False)
    assert calls == [("directory",), (), (), ()]
    assert corpus._DIRECTORY_QUESTION.search(corpus.normalize("في أي صفحة يوجد قسم الاعتراض؟"))
    assert data["directory"] is index_heading and data["directory"].wording("en") == CONTENTS


def test_rank_exclusion_applies_before_retrieval_caps_and_cannot_remove_pinned_rule(monkeypatch):
    idx = HybridRetriever.__new__(HybridRetriever)
    labels = ["contents"]*61 + ["substantive"]
    idx.views = [{"unit": ident, "text": ident} for ident in labels]
    idx.by_id = {ident: {"id": ident, "pdf_page": page} for page, ident in enumerate(labels, 1)}
    idx.views_by_unit = {"contents": ["index text"], "substantive": ["operative text"]}
    idx.vectors = np.array([[2.0]]*61+[[1.0]])
    monkeypatch.setenv("HANDBOOK_RUNTIME", "onnx")
    monkeypatch.setattr(onnx_retrieval, "query_vectors", lambda values: np.ones((len(values), 1)))
    seen = []
    def rerank(pairs):
        seen.extend(value for _, value in pairs)
        return np.ones(len(pairs))
    monkeypatch.setattr(onnx_retrieval, "pair_scores", rerank)
    monkeypatch.setattr(idx, "bm25", lambda *_: idx.vectors[:,0])

    assert idx.rank("payment") == [idx.by_id["contents"]]
    seen.clear()
    assert idx.rank("payment", exclude_candidates=("contents",)) == [idx.by_id["substantive"]]
    assert seen == ["operative text"]
    with pytest.raises(ValueError):
        idx.rank("payment", policy_candidates=("contents",), exclude_candidates=("contents",))
    with pytest.raises(ValueError):
        idx.rank("payment", exclude_candidates=("other tenant",))
