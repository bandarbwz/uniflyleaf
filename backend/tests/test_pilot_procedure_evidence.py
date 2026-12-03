"""Complete public procedure paragraphs are retrieved within the authorized source version."""

from dataclasses import replace

import pytest

from university_api import pilot_disclosure_privacy as privacy
from university_api.pilot_procedure import procedure_evidence, procedure_request
from university_api.tenant_corpus import Chunk

QUESTION = "How long does the faculty of engineering take for an add/drop when classes overlap?"
TITLE = "Faculty of Engineering (FOE)\nFOE Add or Drop Course Request."
ACTION = "Submit the FOE application form for a subject registration issue."
RULE = "The academic office only processes applications for a timetable clash. Processing takes 4 working days."
CAVEAT = "Applications will not be processed without academic approval."
REPEAT = "Do not submit multiple applications during that period."


def chunk(position, text, *, doc="owner-form", page=1):
    return Chunk("tenant", doc, 2, f"{doc}-{position}", page, "Registration notices", "managed:" + doc,
                 str(position), "deadline", (text,) * 4, "managed_image", False, position)


def items(*parts):
    return {part.id: part for part in parts}


def test_only_complete_registered_group_supplies_process_and_conditions():
    title, action, rule, caveat, repeat = [chunk(i, text) for i, text in enumerate((TITLE, ACTION, RULE, CAVEAT, REPEAT))]
    distractor = chunk(2, "Processing takes 7 working days for requests.", doc="unrelated")
    result = procedure_evidence(items(repeat, action, title, distractor, caveat, rule), procedure_request(QUESTION))
    assert result == {rule.id: (action, rule, caveat, repeat)}


@pytest.mark.parametrize("replacement", [
    {"version": 4}, {"page": 2}, {"document_id": "other"}, {"university_id": "other"},
    {"full_manifest_position": None}, {"full_manifest_position": 4},
])
def test_no_cross_binding_or_unproven_adjacency(replacement):
    title, action, rule = [chunk(i, text) for i, text in enumerate((TITLE, ACTION, RULE))]
    assert not procedure_evidence(items(title, action, replace(rule, **replacement)), procedure_request(QUESTION))


def test_explicit_scope_and_timetable_clash_must_be_supported():
    title, action, rule = [chunk(i, text) for i, text in enumerate((TITLE, ACTION, RULE))]
    assert not procedure_evidence(items(title, action, rule), procedure_request(QUESTION.replace("engineering", "law")))
    narrative = replace(rule, translations=("Processing takes between 2 and 4 working days.",) * 4)
    assert not procedure_evidence(items(title, action, narrative), procedure_request(QUESTION))


@pytest.mark.parametrize("heading", ["International Students", "Only For Graduates", "After The Final Deadline"])
def test_unknown_audience_or_condition_heading_is_not_removed(heading):
    parts = [chunk(i, text) for i, text in enumerate((heading, TITLE, ACTION, RULE))]
    result = procedure_evidence(items(*parts), procedure_request(QUESTION))
    assert result[parts[-1].id] == tuple(parts)


def test_generic_different_procedure_not_tied_to_reference_poster_or_durations():
    parts = [chunk(i, text) for i, text in enumerate((
        "Application appeal guidance", "Students must submit the application form for an academic appeal.",
        "Application processing takes 8 weeks. Exceptions require a separate review.",
    ))]
    result = procedure_evidence(items(*parts), procedure_request("How long does an academic appeal take?"))
    assert result == {parts[-1].id: tuple(parts)}


def test_public_procedure_grammar_does_not_exempt_contacts_names_or_dangling_conditions():
    assert privacy.passages_clear([RULE])
    assert privacy.passages_clear([REPEAT])
    for suffix in (" Phone: +60123456789.", " Student name: Ingrid.", " Signed by Evan."):
        assert not privacy.passages_clear([RULE + suffix])
    conditional = chunk(3, "Unless the academic office processes the appeal.")
    assert not privacy.bound_passages_clear((conditional,), "en")


def test_arabic_public_acronym_needs_same_approved_source_and_whole_word():
    plain = "يمكنك تقديم النموذج الوارد في الإعلان الأصلي لمشكلة تسجيل المواد."
    assert privacy.candidate_clear(plain)
    assert privacy.candidate_clear(plain + " (FOIT).", source="Submit the FOIT application.")
    assert not privacy.candidate_clear(plain + " (FOIT).", source="Submit the form.")
    assert not privacy.candidate_clear(plain + " (FOIT).")
    for unsafe in ("FOIT123", "CREDENTIAL", "Dr. FOIT", "FOIT-FOIT", "FOIT@example.com", "اسم الطالب: خالد"):
        assert not privacy.candidate_clear(plain + " " + unsafe, source="Submit the FOIT application.")
