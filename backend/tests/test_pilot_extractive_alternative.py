"""Same-language recovery uses only returned, privately screened quotes and one independent review."""

import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from university_api import pilot_chat
from university_api.pilot_question_intent import review_aspects
from university_api.gemini_review import GeminiReview
from university_api.pilot_grounding import extractive_alternative
from university_api.stage_timing import capture
from university_api.tenant_corpus import Chunk

QUOTES = {
    "a": "The total credit hours for full-time students are between 12 to 18 credit hours.",
    "b": "Students are allowed to register for more credit hours in a semester, subject to approval from the Dean.",
}
PARAPHRASES = {
    "a": "Full-time students normally take 12 to 18 credit hours.",
    "b": "You may register for more credit hours in a semester.",
}
CANDIDATE = {"claims": [
    {"source_id": key, "quote": quote, "text": PARAPHRASES[key]} for key, quote in QUOTES.items()
]}


def alternate(candidate=CANDIDATE, language="en", reason="draft_policy_qualifier"):
    return extractive_alternative(candidate, QUOTES, language, reason)


def test_only_model_returned_exact_same_language_quotes_enter_alternative():
    assert alternate() == tuple({"source_id": key, "text": quote} for key, quote in QUOTES.items())
    assert not alternate(language="ar")
    for reason in ("draft_quantity", "draft_quote_binding", "draft_valid", "draft_count"):
        assert not alternate(reason=reason)


@pytest.mark.parametrize("change", [
    {"text": "Students may take 40 credit hours per semester."},
    {"source_id": "b"}, {"quote": QUOTES["a"] + " "}, {"text": "Contact pat@example.test for course limits."},
    {"text": "يجب على الطلبة التقديم للعميد."}, {"text": "Alex Smith registers for 12 to 18 credit hours."},
])
def test_first_missing_qualifier_cannot_hide_later_forged_changed_or_private_candidate(change):
    value = deepcopy(CANDIDATE)
    value["claims"].reverse()
    value["claims"][1].update(change)
    assert not alternate(value)


def test_standard_and_compact_format_cannot_be_confused():
    value = deepcopy(CANDIDATE)
    del value["claims"][1]["quote"]
    assert not alternate(value)
    value = deepcopy(CANDIDATE)
    value["claims"][1]["text"] = QUOTES["b"]
    assert not alternate(value)


@pytest.mark.parametrize("review_mode", ["approve", "partial", "insufficient", "correction", "all_withheld", "forged_draft", "forged_review", "private_final"])
def test_scoped_claims_and_independently_verified_correction(monkeypatch, review_mode):
    monkeypatch.setenv("PILOT_PROVIDER_MODE", "live")
    events, saves = [], []
    evidence = {**QUOTES, "nearby": "University workshops require a separate reservation."}
    chunks = tuple(Chunk("uni", "doc", 1, key, 4, "Rules", "managed:doc", key,
                         "deadline", (quote,) * 4, "managed_pdf", False, i)
                   for i, (key, quote) in enumerate(evidence.items()))
    package = [{"source_id": c.id, "pdf_page": c.page, "text": c.wording("en")} for c in chunks]
    store = SimpleNamespace(university="uni", owner_publications_only=lambda: True,
                            _versions=lambda _owner: ["version"], _registrations=lambda *_: {},
                            authorize_current=lambda *_: events.append("authorize"), managed_material=lambda *_: {},
                            rpc=lambda *_: {"state": "confirmed"})
    def finish(**kw):
        saves.append(kw)
        return {"revision": 1}

    def dispatch(name, provider, payload, ids):
        events.append(name)
        assert ids == list(evidence)
        return provider(payload)

    usage = SimpleNamespace(bound_conversation="c", commercial=True, dispatch=dispatch, finish=finish)
    monkeypatch.setattr(pilot_chat, "select_evidence", lambda *_a, **_k: chunks)
    monkeypatch.setattr(pilot_chat, "approved_live_input", lambda *_a, **_k: (package, "credit load | Requirement. Quantity. terms[credit] | if Full-time. | if overload."))
    monkeypatch.setattr(pilot_chat, "current_answer", lambda _store, status, _lang, cited, *_a, **_k:
                        {"status": status, "sources": [c.id for c in cited]})

    paraphrase = "You must obtain approval from the Dean to register for more credit hours."
    erroneous = "You may register for more credit hours in a semester."
    generated = [{"sources": ["s1"], "text": PARAPHRASES["a"]},
                 {"sources": ["s2"], "text": erroneous if review_mode in ("correction", "partial") else paraphrase}]

    if review_mode == "all_withheld":
        generated = [{"text": "Email alice@example.invalid for credit details.", "sources": ["s1"]}]

    if review_mode == "forged_draft":
        generated = [{"text": "This claim used an unknown source.", "sources": ["outside"]}]

    def generator(payload):
        assert payload["semantic_answer"] is True
        assert [row["text"] for row in payload["evidence"]] == list(evidence.values())
        return {"claims": deepcopy(generated)}

    def reviewer(payload):
        assert payload["semantic_answer"] is True and payload["question"] == "credit load | Requirement. Quantity. terms[credit] | if Full-time. | if overload."
        assert [row["text"] for row in payload["evidence"]] == list(evidence.values())
        if review_mode in {"all_withheld", "forged_draft"}:
            assert "outside" not in json.dumps(payload)
            assert not payload["candidate_claims"]
            assert "alice@example.invalid" not in json.dumps(payload)
        aspects = review_aspects(payload["question"])
        assert len(aspects) >= 2
        spans = {row["source_id"]: row["span_id"] for row in payload["evidence"]}
        rows = []
        for index, aspect in enumerate(aspects):
            if review_mode == "insufficient" or (index and review_mode == "partial"):
                rows.append({"id": aspect, "state": "unconfirmed", "text": "", "citations": []})
                continue
            citation = "s1" if index == 0 else "s2"
            text = PARAPHRASES["a"] if index == 0 else paraphrase
            if index and review_mode == "private_final":
                text = "Email alice@example.invalid."
            rows.append({"id": aspect, "state": "supported", "text": text,
                         "citations": ["p000000000000" if index and review_mode == "forged_review" else spans[citation]]})
        return {"aspects": rows}

    with capture() as timing:
        result = pilot_chat.ask(store, usage, "How many credit hours can I take?", "en",
                                providers=(generator, reviewer),
                                live_run=SimpleNamespace(manifest_format=2, models={"groq": "openai/gpt-oss-120b"}))
    assert [e for e in events if e in {"groq", "gemini"}] == ["groq", "gemini"]
    assert events[events.index("gemini")-1] == "authorize"
    assert events.count("authorize") >= 4
    assert "generation_validation" in timing and "grounding_validation" in timing
    if review_mode == "insufficient":
        assert saves[0]["p_status"] == "missing_evidence"
        assert saves[0]["final_answer"] is None and result["sources"] == []
    else:
        assert result["status"] == saves[0]["p_status"] == "answered"
        assert result["text"] == saves[0]["final_answer"]
        assert PARAPHRASES["a"] + " [1]" in result["text"]
        assert "alice@example.invalid" not in result["text"]
        if review_mode in {"partial", "forged_review"}:
            assert result["sources"] == saves[0]["p_citations"] == ["a"]
            assert "Student Services" in result["text"]
        elif review_mode == "private_final":
            # The private draft is dropped. A cited original can still be
            # used verbatim if the policy-delivery verifier admits it.
            assert result["sources"] == saves[0]["p_citations"] == ["a", "b"]
            assert QUOTES["b"] + " [2]" in result["text"]
        else:
            assert result["sources"] == saves[0]["p_citations"] == ["a", "b"]
            assert paraphrase + " [2]" in result["text"]


def test_real_adapter_requests_collective_responsiveness_without_transmitting_internal_mode(monkeypatch):
    monkeypatch.setenv("PILOT_GEMINI_MODEL", "gemini-2.5-flash")
    sent = []
    class Sink:
        def open(self, request, *, timeout):
            sent.append(json.loads(request.data))
            raise RuntimeError("intercepted locally")
    with pytest.raises(RuntimeError, match="intercepted locally"):
        GeminiReview(500, 2, grounded=True, api_key="synthetic", opener=Sink())({
            "extractive_review": True, "language": "en", "topics": ["credit load | Requirement. Quantity. terms[credit] | if Full-time. | if overload."],
            "candidate_claims": alternate(), "evidence": [{"source_id": key, "text": quote} for key, quote in QUOTES.items()],
        })
    assert "must directly answer every part" in sent[0]["systemInstruction"]["parts"][0]["text"]
    assert "extractive_review" not in sent[0]["contents"][0]["parts"][0]["text"]
