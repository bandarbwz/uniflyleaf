"""Owner-managed retrieval evaluates a lending rule in its own financial context."""

import pytest

from university_api import tenant_corpus as corpus
from university_api.hybrid_retrieval import HybridRetriever


def unit(identifier, text, *, document="one", page=15, version=2, kind="managed_pdf"):
    return corpus.Chunk("synthetic", document, version, identifier, page, "Handbook",
                        "managed:" + document, identifier, "deadline", (text,) * 4, kind)


def pack(*items):
    return {item.id: item for item in items}


def fixtures():
    heading = unit("heading", "Library fines: lending materials is subject to the published due period.")
    restriction = unit("restriction", "Borrowing privileges are suspended for students with overdue charges of SGD24 or more.")
    explanation = unit("explanation", "The block of SGD24 includes unpaid bills and overdue items.")
    cost_only = unit("cost-only", "Borrowers must pay an outstanding fine to replace a damaged item.")
    unneeded = unit("irrelevant", "Library service hours apply from noon to midnight.")
    return heading, restriction, explanation, cost_only, unneeded


@pytest.mark.parametrize("question", [
    "Will outstanding library fines block me from borrowing books?",
    "Can I check out library materials with an unpaid charge?",
    "Do I lose library lending privileges because of unpaid bills?",
])
def test_library_financial_access_concept_handles_inflection(question):
    assert corpus.borrowing_condition(question) == frozenset()
    heading, rule, follow_up, cost_only, other = fixtures()
    assert corpus.borrowing_evidence(pack(heading, rule, follow_up, cost_only, other), frozenset()) == {
        rule.id: (heading, rule, follow_up),
    }


def test_do_not_apply_library_fines_to_parking_or_unrelated_fee_rules():
    heading, rule, follow_up, cost_only, _ = fixtures()
    condition = corpus.borrowing_condition("May I borrow books at the library if I owe parking fines?")
    assert condition == frozenset({"parking"})
    assert not corpus.borrowing_evidence(pack(heading, rule, follow_up, cost_only), condition)
    explicitly_linked = unit("parking-rule", "The library may still lend books to students with unpaid parking fees.")
    assert corpus.borrowing_evidence(pack(heading, rule, follow_up, explicitly_linked), condition) == {
        explicitly_linked.id: (explicitly_linked,),
    }


def test_never_get_scope_from_other_version_or_page_or_an_unmanaged_heading():
    heading, rule, _, _, _ = fixtures()
    for inadmissible in (unit("foreign", heading.wording("en"), document="different"),
                         unit("page", heading.wording("en"), page=13),
                         unit("version", heading.wording("en"), version=3),
                         unit("legacy", heading.wording("en"), kind="handbook")):
        assert not corpus.borrowing_evidence(pack(inadmissible, rule), frozenset())


def test_no_false_qualification_using_another_amount_unpaid_rule_or_plain_replacement_charge():
    heading, rule, _, cost_only, _ = fixtures()
    second_rule = unit("unrelated", "The hall access block of LKR 200 includes unpaid dues.")
    assert corpus.borrowing_evidence(pack(heading, rule, second_rule, cost_only), frozenset()) == {
        rule.id: (heading, rule),
    }
    # An explicitly scoped cost is not a rule that prevents borrowing.
    assert not corpus.borrowing_evidence(pack(heading, cost_only), frozenset())


def test_conditional_selector_reranks_only_authorized_candidates_and_returns_original_passages(monkeypatch):
    heading, rule, follow_up, cost_only, unneeded = fixtures()
    items = pack(heading, rule, follow_up, cost_only, unneeded)
    monkeypatch.setattr(corpus, "scoped_chunks", lambda *_args, **_kwargs: items)
    monkeypatch.setattr(corpus, "revision_key", lambda *_args: ("synthetic", ()))
    seen = []

    class FakeIndex:
        def rank(self, question, previous, limit, *, policy_candidates):
            seen.append(policy_candidates)
            return [{"id": unneeded.id}, {"id": rule.id}]

    monkeypatch.setattr(corpus, "tenant_index", lambda *_args: FakeIndex())
    request = "Can I borrow library books while overdue fines are outstanding?"
    assert corpus.select_evidence("synthetic", [True], {}, request, "", set(), managed={True: True},
                                  owner_publications_only=True) == (heading, rule, follow_up)
    assert not corpus.select_evidence("synthetic", [True], {}, "Can I borrow library books despite my parking fines?",
                                     "", set(), managed={True: True}, owner_publications_only=True)
    assert seen == [(rule.id,)]


def test_rank_never_accepts_a_priority_id_outside_its_source_index():
    invalid = HybridRetriever.__new__(HybridRetriever)
    invalid.by_id = {"current": {}}
    with pytest.raises(ValueError, match="present in this verified index"):
        invalid.rank("Can I borrow some books?", policy_candidates=("other-tenant",))
