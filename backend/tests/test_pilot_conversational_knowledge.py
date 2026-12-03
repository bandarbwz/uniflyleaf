"""The same chat path must work for new sources and follow-up wording."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from test_pilot_published_instruction_flow import publication, retrieve
from university_api import pilot_chat
from university_api.gemini_review import approved_live_input
from university_api.pilot_evidence_recovery import complete_passage_context
from university_api.pilot_disclosure_privacy import bound_passages_clear
from university_api.pilot_question_intent import (
    is_conversational_followup, published_intent, resolve_verified_followup, source_question,
)
from university_api.tenant_corpus import Chunk, LANGUAGES, scoped_chunks


def chunk(id, text, *, doc="guide", version=1, page=3, title="Student Guide",
          kind="managed_pdf", position=1, restricted=False):
    return Chunk("campus", doc, version, id, page, title, "", id, "policy",
                 (text,) * len(LANGUAGES), kind, restricted, position)


@pytest.mark.parametrize(("body", "query", "needed"), [
    ("Students submit a campus poster printing request to the academic office. "
     "Color poster requests are processed within 3 working days. "
     "However, students must submit urgent color poster requests in person.",
     "How many working days does it take to get a color poster printed on campus? "
     "Please cite the Knowledge Base instruction you used.", "3 working days"),
    ("Students must submit the recording studio access form to the academic office.",
     "Where do I hand in the recording studio access form? Please cite the Knowledge Base source.", "academic office"),
    ("Students must register for the campus photography workshop before collecting equipment.",
     "Do I need to sign up for the campus photography workshop? "
     "Please cite the Knowledge Base reference for this answer.", "before collecting equipment"),
])
def test_new_instruction_with_citation_requirement(body, query, needed):
    v, registry, material = publication(body, title="Campus Service Instructions")
    chunks = scoped_chunks("campus", [v], registry, (), material, owner_publications_only=True)
    ranked = retrieve(query, [v], registry, material)
    packet = complete_passage_context(query, ranked, chunks.values(), "en") or ranked
    assert packet
    store = SimpleNamespace(university="campus", university_display_name="Example University")
    runtime = SimpleNamespace(authorize_evidence=lambda _, ids: all(id in registry for id in ids))
    wire, intent = approved_live_input("campus", packet, "en", None, question=query,
                                        store=store, application_runtime=runtime)
    assert any(needed in row["text"] for row in wire)
    assert "knowledge base" not in intent.lower()
    if "urgent" in body:
        assert any("urgent" in row["text"] for row in wire)


def test_reference_request_is_not_a_request_for_a_different_document():
    assert source_question("How can I print? Please cite the Knowledge Base instruction you used.",
                           ["Print Guide"]) == ("How can I print", None)
    assert source_question("How can I print? Please cite the Secret Print Guide.",
                           ["Print Guide"]) == ("", None)


@pytest.mark.parametrize("text", [
    "Alex Smith requests are processed within 3 working days.",
    "Color poster requests are processed within 3 working days. Email person@example.test.",
    "Internal student records requests are processed within 3 working days.",
])
def test_passive_timing_shape_does_not_allow_private_material(text):
    assert not bound_passages_clear((chunk("private", text, kind="managed_instruction"),), "en")


def test_minutes_are_supported_only_by_the_exact_published_quantity():
    wording = "Students may enter the examination hall within the first 30 minutes."
    assert published_intent("Can I enter the examination hall 30 minutes late?", [wording])
    assert not published_intent("Can I enter the examination hall 31 minutes late?", [wording])


AWARD = chunk("award", "1. Scholarship by Country Terms and conditions: ● This scholarship only covers "
              "tuition fee and does not include registration fee ● The student must maintain at least 3.20 GPA "
              "for each semester.")
ANNUAL = chunk("annual", "The student must apply for the scholarship on a year-to-year basis.")
FIRST = "Does the Scholarship by Country cover registration fees, or only tuition?"
NEXT = "so how can i register for it?"


@pytest.mark.parametrize(("question", "previous", "evidence", "subject"), [
    (NEXT, FIRST, AWARD, "scholarship by country"),
    ("Where do I submit it?", "Do I need the studio access form?",
     chunk("form", "Students must submit the studio access form before entering."), "studio access form"),
    ("How long?", "Where is the chemistry laboratory?",
     chunk("room", "The chemistry laboratory opens daily at the published time."), "chemistry laboratory"),
])
def test_verified_followup_can_resolve_referent_for_distinct_topics(question, previous, evidence, subject):
    rewritten, anchor = resolve_verified_followup(question, previous, [evidence])
    assert anchor == evidence.id and subject in rewritten.lower()


def test_followup_recovery_can_add_current_heading_or_prior_same_page_anchor():
    query, anchor = resolve_verified_followup(NEXT, FIRST, [AWARD])
    assert not published_intent(query, [ANNUAL.wording("en")])
    assert not complete_passage_context(query, (ANNUAL,), (replace(AWARD, page=4), ANNUAL), "en", anchor=anchor)
    assert not complete_passage_context(query, (ANNUAL,), (replace(AWARD, external_restricted=True), ANNUAL),
                                        "en", anchor=anchor)
    assert complete_passage_context(query, (ANNUAL,), (AWARD, ANNUAL), "en", anchor=anchor) == (ANNUAL, AWARD)


class Store:
    university = "campus"
    university_display_name = "Example University"

    def __init__(self, turns, references, *, chunks=(AWARD, ANNUAL)):
        self.recent = turns
        self.references = references
        self.chunks = {row.id: row for row in chunks}
        self.archives = 0

    def conversation(self, conversation):
        assert conversation == "owned"
        return {"revision": self.recent[0]["turn"]}

    def turns(self, conversation, *, limit):
        return self.recent[:limit]

    def rpc(self, name, university, **kwargs):
        assert name == "pilot_knowledge_archive"
        assert university == self.university and kwargs["p_conversation"] == "owned"
        self.archives += 1
        return {"references": [row for row in self.references if row["turn"] in kwargs["p_turns"]]}

    def authorize_current(self, versions, registrations):
        assert registrations.keys() == self.chunks.keys()


def ref(c, turn, **updates):
    return {"id": c.id, "document_id": c.document_id, "version": c.version, "page": c.page,
            "turn": turn, "historical": False, "kind": "pdf", "title": c.title, "text": c.wording("en"),
            "allow_download": True, **updates}


def turn(id, q, count=1):
    return {"turn": id, "question": q, "status": "answered", "citation_count": count, "language": "en"}


class Usage:
    commercial = True
    bound_conversation = "owned"

    def __init__(self):
        self.calls = []

    def finish(self, **fields):
        self.fields = fields
        return {"revision": fields["p_expected"] + 1,
                "references": [ref(ANNUAL, fields["p_expected"] + 1)] if fields["p_citations"] else []}

    def dispatch(self, name, provider, payload, ids):
        self.calls.append((name, payload))
        if name == "groq":
            return {"claims": []}
        # Simulate only the independent review decision; no live calls are made.
        annual = next(row for row in payload["evidence"] if "year-to-year" in row["text"])
        return {"aspects": [{"id": key, "state": "partial", "text": annual["text"],
                             "citations": [annual["span_id"]]} for key in
                            pilot_chat.review_aspects(payload["question"])]}


def test_owned_chat_rewrites_for_search_preserves_student_text_and_cites_new_passage(monkeypatch):
    store = Store([turn(1, FIRST)], [ref(AWARD, 1)])
    usage = Usage()
    local_queries = []
    monkeypatch.setattr(pilot_chat, "select_evidence",
                        lambda uni, vs, regs, q, *a, **kw: local_queries.append(q) or (ANNUAL,))
    monkeypatch.setattr(pilot_chat, "configured_providers", lambda **kw: (None, None))
    runtime = SimpleNamespace(models={"groq": "openai/gpt-oss-120b"},
                              public_mode=lambda _: "live", authorize_evidence=lambda _, ids: set(ids) <= set(store.chunks))
    answer = pilot_chat.ask(store, usage, NEXT, conversation="owned", application_runtime=runtime,
                            hosted_snapshot=([1], store.chunks, (store.chunks, None)))
    assert answer["status"] == "answered"
    assert answer["sources"][0]["id"] == ANNUAL.id
    assert "year-to-year" in answer["text"] and "Student Services" in answer["text"]
    assert store.archives == 1
    assert len(local_queries) == 1 and "apply for the scholarship by country" in local_queries[0]
    assert usage.fields["p_question"] == NEXT
    assert [call[0] for call in usage.calls] == ["groq", "gemini"]
    assert all(NEXT not in repr(payload) and FIRST not in repr(payload) for _, payload in usage.calls)


@pytest.mark.parametrize(("references", "expected"), [
    ([ref(AWARD, 1), ref(ANNUAL, 2)], True),
    ([ref(AWARD, 1), ref(ANNUAL, 2, historical=True)], False),
    ([ref(AWARD, 1), ref(ANNUAL, 2, version=2)], False),
    ([ref(AWARD, 1), ref(ANNUAL, 2, document_id="other")], False),
])
def test_followup_chain_uses_only_current_citations_owned_by_same_chat(references, expected):
    store = Store([turn(2, NEXT), turn(1, FIRST)], references)
    resolved, anchor = pilot_chat.verified_conversation_query(
        store, "owned", "And what is its deadline?", store.recent, store.chunks)
    assert bool(anchor) is expected
    if expected:
        assert "scholarship by country" in resolved


def test_unknown_followup_asks_one_question_without_search_or_provider(monkeypatch):
    store = Store([turn(1, FIRST)], [ref(AWARD, 1, historical=True)])
    monkeypatch.setattr(pilot_chat, "select_evidence", lambda *a, **kw: pytest.fail("unsafe fallback search"))
    answer = pilot_chat.ask(store, Usage(), NEXT, conversation="owned",
                            hosted_snapshot=([1], store.chunks, (store.chunks, None)))
    assert answer["status"] == "missing_evidence"
    assert answer["sources"] == []
    assert answer["text"].startswith("Which policy or service")
    assert answer["verification"]["reason"] == "followup_referent_unresolved"


def test_new_topic_in_same_handbook_cannot_borrow_an_older_subject():
    recent = [turn(2, "What is a good way to pay?"), turn(1, FIRST)]
    store = Store(recent, [ref(ANNUAL, 2), ref(AWARD, 1)])
    query = "How do I apply for it?"
    assert pilot_chat.verified_conversation_query(store, "owned", query, recent, store.chunks) == (query, None)
    assert not is_conversational_followup("Is it possible to register for chemistry?")


@pytest.mark.parametrize("question", [
    "And the deadline?", "Where do I go?", "What about the required documents?",
    "And for international students?", "And how do I apply?", "طيب الرسوم؟",
    "Bagaimana dengan tarikh akhir?", "那需要什么材料呢？",
])
def test_followups_bind_after_social_and_unanswered_context(question):
    turns = [{**turn(3, "Thank you!", 0), "status": "missing_evidence"},
             {**turn(2, "Where do I go?", 0), "status": "unverified"}, turn(1, FIRST)]
    store = Store(turns, [ref(AWARD, 1)])
    rewritten, anchor = pilot_chat.verified_conversation_query(store, "owned", question, turns, store.chunks)
    assert anchor == AWARD.id and "scholarship by country" in rewritten.lower()
    assert store.archives == 1


def test_followup_anchors_two_documents_only_if_both_support_the_same_subject():
    matching = replace(AWARD, id="managed_notice", document_id="notice")
    extra = replace(matching, translations=("Students must bring a laptop.",) * len(LANGUAGES))
    for item, expected in ((matching, True), (extra, False)):
        row = turn(1, FIRST, count=2)
        store = Store([row], [ref(AWARD, 1), ref(item, 1)], chunks=(AWARD, item))
        result = pilot_chat.verified_conversation_query(store, "owned", NEXT, [row], store.chunks)
        assert bool(result[1]) == expected


def test_standalone_failed_topic_is_not_skipped_to_an_earlier_policy():
    latest = {**turn(2, "How do I get a campus parking sticker?", 0), "status": "missing_evidence"}
    turns = [latest, turn(1, FIRST)]
    store = Store(turns, [ref(AWARD, 1)])
    assert pilot_chat.verified_conversation_query(store, "owned", NEXT, turns, store.chunks) == (NEXT, None)
    assert store.archives == 0


@pytest.mark.parametrize(("question", "language", "opening"), [
    ("how are you ?", "en", "I’m doing well"),
    ("كيف حالك؟", "ar", "بخير"),
    ("Terima kasih", "ms", "Sama-sama"),
    ("你好", "zh", "你好"),
])
def test_social_reply_needs_no_retrieval_or_provider(monkeypatch, question, language, opening):
    store = Store([], [])
    usage = Usage()
    monkeypatch.setattr(pilot_chat, "select_evidence", lambda *a, **kw: pytest.fail("unexpected search"))
    reply = pilot_chat.ask(store, usage, question, language=language,
                          hosted_snapshot=([1], store.chunks, (store.chunks, None)))
    assert reply["text"].startswith(opening) and reply["sources"] == []
    assert usage.calls == []
    assert usage.fields["p_question"] == question


def test_greeting_does_not_hide_substantive_question(monkeypatch):
    store = Store([], [])
    searched = []
    monkeypatch.setattr(pilot_chat, "select_evidence", lambda uni, vs, regs, q, *a, **kw: searched.append(q) or ())
    result = pilot_chat.ask(store, Usage(), "Hi there! When is the final exam?",
                            hosted_snapshot=([1], store.chunks, (store.chunks, None)))
    assert searched == ["When is the final exam?"]
    assert "exam timetable" in result["text"] and not result["sources"]


def test_policy_paraphrases_are_bound_to_source_vocabulary():
    from university_api.pilot_question_intent import policy_operation_view

    passage = "Students must pay outstanding tuition fees in equal monthly instalments if a loan does not cover tuition."
    for ask in ("Can I divide my tuition fee?", "Can I split the tuition fees?", "Can I pay my tuition in parts?"):
        assert "instalment" in policy_operation_view(ask.lower())
        assert "instalment" in published_intent(ask, [passage]).casefold()
    assert not published_intent("Can I split the tuition fees?", ["Students must pay tuition on time."])


@pytest.mark.parametrize(("subject", "topic", "subquestion"), [
    ("recording studio access form", "The recording studio access form is available at the media desk.",
     "Can I download it?"),
    ("visitor parking permit", "Students can collect the visitor parking permit at the visitor office.",
     "And the fees?"),
    ("laboratory locker rental", "Requirements for laboratory locker rental appear on the campus portal.",
     "What about the required documents?"),
])
def test_topic_is_cited_in_followup_for_unseen_publications(subject, topic, subquestion):
    source = chunk("new", topic, title="Updated Campus Instructions")
    root = turn(1, f"Hi, tell me about the {subject}.")
    turns = [turn(3, "Hi, how do I apply?"),
             {**turn(2, "Thanks so much", 0), "status": "missing_evidence"}, root]
    store = Store(turns, [ref(source, 3), ref(source, 1)], chunks=(source,))
    rewritten, anchor = pilot_chat.verified_conversation_query(store, "owned", subquestion, turns, store.chunks)
    assert anchor == source.id and subject in rewritten.lower()


def test_new_chat_with_unbound_ellipsis_asks_for_a_topic(monkeypatch):
    store = Store([], [])
    monkeypatch.setattr(pilot_chat, "select_evidence", lambda *a, **kw: pytest.fail("unbound search"))
    result = pilot_chat.ask(store, Usage(), "Where do I go?",
                            hosted_snapshot=([1], store.chunks, (store.chunks, None)))
    assert result["text"].startswith("Which policy or service")
    assert not result["sources"]


@pytest.mark.parametrize(("prior", "passage", "resolved_subject"), [
    ("How do I renew my visa?", "Renewal of a student pass requires a current passport.", "student pass"),
    ("Who can take a course overload?", "Students who need approval for additional credit hours must contact the Registrar.",
     "credit hours"),
    ("Can I get a bursary?", "A student must meet the financial aid requirements before applying.", "financial aid"),
])
def test_common_terminology_resolves_to_the_unique_topic_in_the_citation(prior, passage, resolved_subject):
    evidence = chunk("policy", passage)
    question, anchor = resolve_verified_followup("And the deadline?", prior, [evidence])
    assert anchor == evidence.id and resolved_subject in question.lower()
