"""Bilingual relation-complete attendance retrieval and immutable scope."""

from dataclasses import replace
from hashlib import sha256
import json

import pytest

from university_api import tenant_corpus as corpus
from university_api.pilot_attendance import attendance_evidence, attendance_relation
from university_api.pilot_intent import academic_intent


def managed_chunk(identifier, text, *, position=1, document="calendar", version=3, page=22, tenant="current"):
    return corpus.Chunk(tenant, document, version, identifier, page, "Attendance procedures",
                        "managed:" + document, identifier, "deadline", (text,) * 4,
                        "managed_pdf", False, position)


def pack(*chunks):
    return {part.id: part for part in chunks}


MINIMUM = managed_chunk("attendance", "Learners must attend at least 73% of laboratory classes.")
PROOF = managed_chunk("absence", "Students must submit supporting documentation for absence.", position=2)
EXAM = managed_chunk("exam", "Students absent from an examination must submit a medical certificate.", position=2)
OPTIONAL = managed_chunk("optional", "A supporting document is not required for absence.", position=2)
INSURANCE = managed_chunk("insurance", "Students absent from class must submit proof for insurance.", position=2)
QUESTION = "What is the minimum percentage of classes I must attend, and do I need a doctor's note if I miss one?"


@pytest.mark.parametrize("question", [
    QUESTION,
    "How many lectures must I attend, and is evidence required if I'm sick and miss a lecture?",
    "ما أقل نسبة للحضور إذا مرضت، وهل يلزم تقديم وثيقة تثبت سبب الغياب؟",
    "فاتتني بعض الدروس بسبب المرض، كم نسبة المواظبة المطلوبة مني وهل أقدم تقريرا طبيا؟",
])
def test_bilingual_questions_name_the_same_two_facets(question):
    assert attendance_relation(question) == "requirements"
    assert academic_intent(question).key == "attendance"
    assert attendance_evidence(pack(MINIMUM, PROOF)) == {MINIMUM.id: (MINIMUM, PROOF)}


@pytest.mark.parametrize("question", [
    "Can a medical certificate waive required class attendance if I have been absent with an illness?",
    "إذا غبت عن المحاضرات بسبب المرض، هل شهادة الطبيب تعفيني من الحد الأدنى للحضور؟",
    "Does class absence paperwork guarantee immigration approval despite low attendance?",
    "ما أقل نسبة حضور المحاضرات وهل يعوض التقرير الطبي عن الغياب؟",
    "How many classes must I attend and can I show proof of illness for an exam absence?",
])
def test_waiver_foreign_approval_and_mixed_exam_requests_do_not_get_a_positive_policy_packet(question, monkeypatch):
    assert attendance_relation(question) == "exception"
    monkeypatch.setattr(corpus, "scoped_chunks", lambda *_a, **_kw: pack(MINIMUM, PROOF))
    def never_rank(*args):
        raise AssertionError("Unrelated or unsupported request reached the ranking fallback")
    monkeypatch.setattr(corpus, "tenant_index", never_rank)
    assert corpus.select_evidence("current", (True,), {}, question, "", set(), managed={True: True},
                                  owner_publications_only=True) == ()


@pytest.mark.parametrize("wrong_proof", [
    EXAM, OPTIONAL, INSURANCE,
    replace(PROOF, university_id="foreign"),
    replace(PROOF, document_id="other"),
    replace(PROOF, version=5),
    replace(PROOF, page=23),
    replace(PROOF, full_manifest_position=4),  # Superseded/filtered paragraph between the clauses.
    replace(PROOF, full_manifest_position=None),  # Projected immutable document, chronology unavailable.
])
def test_absence_proof_must_be_applicable_and_adjacency_verifiable(wrong_proof):
    assert attendance_evidence(pack(MINIMUM, wrong_proof)) == {}


def test_unchanged_combined_bilingual_source_is_sufficient_and_preserves_each_phrase():
    arabic = (
        "يجب حضور ٧٣٪ على الأقل من المحاضرات. "
        "يتعين تقديم مستند يثبت سبب الغياب."
    )
    combined = replace(MINIMUM, translations=(arabic,) * 4, full_manifest_position=None)
    assert attendance_evidence(pack(combined)) == {combined.id: (combined,)}
    assert combined.wording("ar") == arabic


def test_current_registered_full_manifest_and_positional_context(monkeypatch):
    material = json.dumps({"title": "Class procedures", "kind": "pdf", "chunks": [
        {"id": c.id, "page": c.page, "text": c.wording("en")} for c in (MINIMUM, PROOF)
    ]})
    version = {"university_id": "current", "document_id": MINIMUM.document_id,
               "version": MINIMUM.version, "effective_at": "2026-01-01",
               "bundle_sha256": sha256(material.encode()).hexdigest()}
    registry = {c.id: {**version, "pdf_page": c.page} for c in (MINIMUM, PROOF)}
    materials = {(MINIMUM.document_id, MINIMUM.version): material}

    class Ranking:
        def rank(self, question, query_view, *, limit, policy_candidates):
            assert question == QUESTION and "medical certificate" in query_view
            assert policy_candidates == (MINIMUM.id,)
            return [{"id": MINIMUM.id}]

    monkeypatch.setattr(corpus, "tenant_index", lambda *_a: Ranking())
    retrieved = corpus.select_evidence("current", (version,), registry, QUESTION, "", set(), managed=materials,
                                      owner_publications_only=True)
    assert [(p.id, p.wording("en"), p.full_manifest_position) for p in retrieved] == [
        (MINIMUM.id, MINIMUM.wording("en"), 0), (PROOF.id, PROOF.wording("en"), 1)
    ]
    # A missing/withdrawn proof registration cannot be read back for the pair.
    assert corpus.select_evidence("current", (version,), {MINIMUM.id: registry[MINIMUM.id]},
                                  QUESTION, "", set(), managed=materials, owner_publications_only=True) == ()


def test_multiple_incompatible_sections_in_one_version_are_not_collapsed():
    separate = replace(MINIMUM, id="another-threshold", page=23)
    different = replace(PROOF, id="another-proof", page=23)
    assert attendance_evidence(pack(MINIMUM, PROOF, separate, different)) == {}
