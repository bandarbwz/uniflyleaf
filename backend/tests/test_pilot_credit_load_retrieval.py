"""Relation-complete course load selection, no per-question or numeric source routing."""

import pytest

from university_api import tenant_corpus as corpus


def unit(identifier, wording, *, document="managed-doc", version=3, page=25):
    return corpus.Chunk("synthetic", document, version, identifier, page, "Registration rules",
                        "managed:" + document, identifier, "deadline", (wording,) * 4, "managed_pdf")


def pack(*chunks):
    return {c.id: c for c in chunks}


FULL = unit("full", "The standard course load is between 13 and 19 credit hours for full-time students.")
OVER = unit("over", "Students may register for more credit hours in a term after obtaining faculty approval.")
PART = unit("part", "The usual part-time course load is between 4 and 8 credit hours per semester.")
FEE = unit("fee", "Tuition refund is capped at 13 academic credits in one semester.")
CREDIT_TRANSFER = unit("transfer", "A full-time credit transfer has a maximum of 19 credit hours.")
SYNTHETIC_QUESTION = "How many credits do I normally take as a full-time learner, and may I take extra?"


def test_preserves_range_and_distinct_overload_qualification_without_wrong_load_or_fee():
    condition = corpus.credit_load_condition(SYNTHETIC_QUESTION)
    assert condition == (frozenset({"full"}), True)
    assert corpus.credit_load_evidence(pack(FEE, FULL, OVER, PART, CREDIT_TRANSFER), condition) == {
        FULL.id: (FULL, OVER),
    }


def test_requires_actual_same_page_version_and_source_for_overload():
    for qualifier in (unit("other-doc", OVER.wording("en"), document="different"),
                      unit("other-version", OVER.wording("en"), version=4),
                      unit("other-page", OVER.wording("en"), page=26)):
        assert not corpus.credit_load_evidence(pack(FULL, qualifier), (frozenset({"full"}), True))
    assert not corpus.credit_load_evidence(pack(FULL), (frozenset({"full"}), True))


@pytest.mark.parametrize("question", [
    "What is my credit card limit as a full-time student?",
    "How many credits can I transfer using a credit transfer?",
    "How many credits are required for a full-time scholarship?",
    "How many course credits must I have for graduation?",
])
def test_payment_transfer_final_graduation_and_scholarship_do_not_use_semester_limits(question):
    assert corpus.credit_load_condition(question) is None


def test_restricted_enrollment_status_gives_only_its_applicable_evidence():
    condition = corpus.credit_load_condition("What is the usual credit limit as a part-time student?")
    assert condition == (frozenset({"part"}), False)
    assert corpus.credit_load_evidence(pack(FULL, OVER, PART), condition) == {PART.id: (PART,)}


def test_pipeline_relates_only_registered_grounded_group_and_leaves_quotes_unmodified(monkeypatch):
    monkeypatch.setattr(corpus, "scoped_chunks", lambda *_a, **_kw: pack(FULL, OVER, PART, FEE))
    monkeypatch.setattr(corpus, "revision_key", lambda *_a: ("synthetic", ()))

    class Index:
        def rank(self, question, previous, *, limit, policy_candidates):
            assert policy_candidates == (FULL.id,)
            assert "academic credit" in previous
            return [{"id": FEE.id}, {"id": FULL.id}]

    monkeypatch.setattr(corpus, "tenant_index", lambda *_a: Index())
    actual = corpus.select_evidence("synthetic", [True], {}, SYNTHETIC_QUESTION, "", set(), managed={True: True},
                                    owner_publications_only=True)
    assert actual == (FULL, OVER)
