"""Whole-page retrieval respects original text and a deterministic size budget."""

from types import SimpleNamespace

from university_api.page_evidence import PageEvidence


def test_all_pages_indexed_and_kept_intact():
    pages = [{"text": f"University source policy number {i} visa renewal attendance."}
             for i in range(59)]
    reader = PageEvidence(SimpleNamespace(source={"pages": pages}))
    result = reader.read(["visa renewal"], [{"pdf_page": 18}], budget=400)
    assert reader.matrix.shape[0] == 59
    assert result[0]["pdf_page"] == 18
    assert sum(len(p["quote"]) for p in result) <= 400
    for p in result:
        assert p["quote"] == pages[p["pdf_page"] - 1]["text"]


def test_oversize_page_never_silently_truncated():
    reader = PageEvidence(SimpleNamespace(source={"pages": [{"text": "visa " * 100}]}))
    assert reader.read(["visa"], [{"pdf_page": 1}], budget=20) == []
