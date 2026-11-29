"""No topic registration is needed to answer from freshly published instructions."""

from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from university_api.gemini_review import DisclosureWithheld, approved_live_input, prepare_answer_evidence
from university_api.pilot_claims import statement_units
from university_api.pilot_intent import academic_intents
from university_api.pilot_knowledge_review import publication_units
from university_api.pilot_question_intent import published_intent, review_aspects, source_question
from university_api.tenant_corpus import scoped_chunks, select_evidence


TITLE = "Media Equipment Guide and Procedures"
DOC = "00000000-0000-0000-0000-000000000101"
RULE = "Students must complete safety orientation before reserving equipment in the media laboratory."
EXCEPTION = ("However, students with an approved safety certificate may reserve the media laboratory equipment "
             "without completing safety orientation.")
EXACT = "Must I complete safety orientation before reserving equipment in the media laboratory?"
VARIANT = "Do I need safety training before I book the media lab equipment?"


def publication(body, *, title=TITLE):
    draft = {"id": DOC, "revision": 4, "kind": "instruction", "body": body}
    units = statement_units(publication_units(draft), draft)
    manifest = json.dumps({"title": title, "kind": "instruction", "chunks": units})
    version = {"university_id": "campus", "document_id": DOC, "version": 1, "effective_at": "current",
               "bundle_sha256": sha256(manifest.encode()).hexdigest()}
    registry = {row["id"]: {"university_id": "campus", "document_id": DOC, "version": 1,
                           "pdf_page": row["page"]} for row in units}
    return version, registry, {(DOC, 1): manifest}


def retrieve(query, versions, registry, material, *, reverse=False):
    chunks = scoped_chunks("campus", versions, registry, (), material, owner_publications_only=True)

    def rank(question, expansion, *, limit, exclude_candidates=()):
        ids = list(chunks)
        return [{"id": uid} for uid in (ids[::-1] if reverse else ids) if uid not in exclude_candidates]

    return select_evidence("campus", versions, registry, query, "", set(), owner_publications_only=True,
                           prepared=(chunks, SimpleNamespace(rank=rank)))


@pytest.mark.parametrize("variant", [
    EXACT,
    VARIANT,
    "Do I have to finish safety training before I book the media lab equipment?",
    VARIANT + " Please cite the source and explain any exception.",
    VARIANT + f" Please cite the page in the {TITLE} and explain the applicable exceptions.",
])
def test_freshly_published_instruction_uses_current_source_and_preserves_clauses(variant):
    assert not academic_intents(variant)
    assert retrieve(variant, (), {}, {}) == ()
    version, registry, manifests = publication(RULE + " " + EXCEPTION)
    result = retrieve(variant, [version], registry, manifests, reverse=True)
    assert [r.wording("en") for r in result] == [RULE, EXCEPTION]
    wanted = {row.id for row in result}
    store = SimpleNamespace(university="campus", university_display_name="Example University")
    runtime = SimpleNamespace(authorize_evidence=lambda _, ids: set(ids) == wanted)
    wire, intent = approved_live_input("campus", result, "en", None, question=variant,
                                        store=store, application_runtime=runtime)
    assert "before " in intent and "safety" in intent and "orientation" in intent
    assert all(word not in intent for word in ("training", "book ", "Media Equipment Guide"))
    if "exception" in variant:
        assert any("exceptions" in aspect for aspect in review_aspects(intent).values())
    draft_rows, review, bindings = prepare_answer_evidence(
        wire, intent, "en", 768, "openai/gpt-oss-120b", {row.id: (DOC, 1) for row in result},
    )
    assert {r["text"] for r in review} == {RULE, EXCEPTION}
    assert {r["pdf_page"] for r in draft_rows} == {1}
    assert {uid for aliases in bindings.values() for uid in aliases} == wanted


@pytest.mark.parametrize(("rule", "question", "witness"), [
    ("Students must submit the studio access form to the academic office before entering the studio.",
     "Where do I hand in the studio access form?", "submit"),
    ("Students may collect loan equipment from the laboratory after the registration office opens.",
     "Where can I pick up loan equipment?", "collect"),
    ("Students must register for the campus photography workshop before collecting equipment.",
     "Do I need to sign up for the campus photography workshop?", "register"),
])
def test_unregistered_instruction_topic_uses_general_operations(rule, question, witness):
    assert not academic_intents(question)
    version, registry, manifests = publication(rule, title="Activities Office Instructions")
    rows = retrieve(question, [version], registry, manifests)
    assert [r.wording("en") for r in rows] == [rule]
    desc = published_intent(question, [rule])
    assert desc and witness in desc


def test_title_resolution_and_question_meaning_still_fail_closed():
    assert source_question(
        VARIANT + " Please cite the page in the Private Staff Manual and describe any exception.", [TITLE],
    ) == ("", None)
    assert source_question(
        VARIANT + f" Please cite the page in the {TITLE}. Can I book the equipment without orientation?", [TITLE],
    )[1] == TITLE.casefold()
    assert published_intent("Do I need first aid training before I book the media lab equipment?", [RULE]) is None
    assert published_intent("Do I need safety training before Jane Doe lets me use the media lab equipment?", [RULE]) is None
    assert published_intent("Can I book the media lab equipment for 81 hours?", [RULE]) is None
    desc = published_intent(VARIANT, [RULE])
    reverse = published_intent(VARIANT.replace(" before ", " after "), [RULE])
    assert desc and reverse and desc != reverse
    assert "after " in reverse


def test_scope_cannot_be_created_by_a_qualifier_from_another_edition():
    from university_api.pilot_evidence_recovery import recover_published_passages

    version, registry, manifests = publication(RULE + " " + EXCEPTION)
    rows = retrieve(VARIANT, [version], registry, manifests)
    first, qualifier = rows
    foreign = replace(qualifier, id="foreign", document_id="other", university_id="other")
    assert recover_published_passages(VARIANT, [first], [first, foreign], "en") in ((), (first,))
    assert recover_published_passages(VARIANT, [qualifier], [qualifier, foreign], "en") == ()


def test_review_and_publish_activate_real_manifest_in_isolated_lifecycle(monkeypatch):
    from university_api import pilot_knowledge_review
    from university_api.pilot_answer_contract import reviewed_answer

    class RegistryFixture:
        university = "campus"
        draft = {"id": DOC, "source_id": DOC, "revision": 4, "kind": "instruction",
                 "body": RULE + " " + EXCEPTION, "title": TITLE, "snapshot": "signed-fixture",
                 "corpus": [], "status": "in_review"}
        registered = None

        def rpc(self, name, university, **kwargs):
            assert university == self.university
            if name == "pilot_knowledge_workflow":
                if kwargs["p_id"] is None:
                    return {"permissions": {"knowledge_publish": True}}
                return self.draft
            if name == "pilot_academic_comparison":
                return {"draft": [], "published": [], "entities": []}
            assert name == "pilot_knowledge_publish"
            assert kwargs["p_id"] == DOC and kwargs["p_snapshot"] == self.draft["snapshot"]
            manifest = kwargs["p_manifest"]
            self.registered = manifest
            return {"id": DOC, "version": 1}

        def sources(self, authorized):
            if not authorized or self.registered is None:
                return [], {}, {}
            version = {"university_id": self.university, "document_id": DOC, "version": 1,
                       "effective_at": "current", "bundle_sha256": sha256(self.registered.encode()).hexdigest()}
            allowed = {row["id"]: {"university_id": self.university, "document_id": DOC,
                                    "version": 1, "pdf_page": row["page"]}
                       for row in json.loads(self.registered)["chunks"]}
            return [version], allowed, {(DOC, 1): self.registered}

    store = RegistryFixture()
    built = []
    monkeypatch.setenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", "test-only-publish-workflow-fixture")
    monkeypatch.setattr(pilot_knowledge_review.HybridRetriever, "from_units",
                        lambda rows, owner_tenant: built.extend(rows))
    _, fingerprint, flags, _, _ = pilot_knowledge_review.publication_plan(store, store.draft)
    assert flags == [] and retrieve(VARIANT, *store.sources(True)) == ()
    request = {"revision": 4, "effective": None, "expires": None, "fingerprint": fingerprint,
               "override_reason": None, "confirm": True}
    with pytest.raises(pilot_knowledge_review.PilotError, match="Approve the current draft"):
        pilot_knowledge_review.publish(store, DOC, request)
    store.draft = dict(store.draft, status="approved")
    assert pilot_knowledge_review.publish(store, DOC, request) == {"id": DOC, "version": 1}
    assert [row["quote"] for row in built] == [RULE, EXCEPTION]
    assert retrieve(VARIANT, *store.sources(False)) == ()
    rows = retrieve(VARIANT, *store.sources(True))
    expected = {row.id for row in rows}
    runtime = SimpleNamespace(authorize_evidence=lambda _, ids: set(ids) == expected)
    scope = SimpleNamespace(university=store.university)
    with pytest.raises(DisclosureWithheld):
        approved_live_input("campus", rows, "en", None, question=VARIANT,
                            store=scope, application_runtime=SimpleNamespace(authorize_evidence=lambda *_: False))
    wire, intent = approved_live_input("campus", rows, "en", None, question=VARIANT,
                                       store=scope, application_runtime=runtime)
    _, packed, bindings = prepare_answer_evidence(
        wire, intent, "en", 768, "openai/gpt-oss-120b", {row.id: (DOC, 1) for row in rows},
    )
    evidence = {row["source_id"]: row["text"] for row in packed}
    spans = {row["source_id"]: row["span_id"] for row in packed}
    simulated = {"aspects": [{"id": "a1", "state": "supported",
                               "text": "Students must complete safety orientation before reserving equipment. "
                                       "Students with an approved safety certificate may reserve the equipment "
                                       "without completing safety orientation.",
                               "citations": list(spans.values())}]}
    result, failure = reviewed_answer(simulated, [], evidence, bindings, "en",
                                      aspects={"a1": "Explain the requirements."}, span_ids=spans)
    assert failure == () and result is not None and set(result[1]) == expected
