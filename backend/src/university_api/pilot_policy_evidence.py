"""Evidence selection for coherent, numbered requirements in managed PDFs."""

from dataclasses import dataclass
import re

from university_api.pilot_disclosure_privacy import (
    _ARABIC, _ENGLISH_WORD, _MIXED, _anonymous_english_words, _direct_risk, _normalize,
)
from university_api.pilot_intent import academic_intents

_HEADING = re.compile(
    r"(?:(?:[0-9]{1,2}\.)?\s*(?:graduating\s+)?)?"
    r"(?P<policy>[a-z -]{3,50}?)\s+requirements for (?P<scope>undergraduate|postgraduate) program(?:me)?s?:\s*"
    r"students? (?:will be (?:awarded|eligible)|(?:are|is) eligible) [a-z ,]{3,100}?"
    r"(?:following (?:criteria|requirements|conditions)):\s*i[.)]\s*$", re.I,
)
_NUMBERS = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii")
_LEADING = re.compile(r"^\s*(?P<marker>v?i{1,3}|iv|v)[.)]\s*", re.I)
_TRAILING = re.compile(r"\s+(?P<marker>v?i{1,3}|iv|v)[.)]\s*$", re.I)
_PREDICATE = re.compile(
    r"^(?:completed|obtained|fulfilled|submitted|passed|achieved|applied|paid|cleared|"
    r"met|satisfied|registered|free from|(?:has|have) (?:completed|obtained|fulfilled|"
    r"submitted|passed|achieved|applied|paid|cleared|met|satisfied|registered))\b",
    re.I,
)
_SECTION = re.compile(r"(?:\brequirements for\b|\bstructure\s+[ivx]+[\s–—:-]|^[0-9]{1,2}\. [a-z])", re.I)
_SECTION_INTENT = {"graduation": "graduation", "admission": "admissions", "registration": "add_drop"}
_OTHER_CONTEXT = re.compile(
    r"\b(?:if|unless|except|without|with a|appeal|overload|waiver|masters?|phd|doctorate|research degree)\b",
    re.I,
)


@dataclass(frozen=True)
class RequirementEvidence:
    chunks: tuple
    scope: str
    intent: str


def _list_body(rows, start):
    # The leading number in the heading is the first item's marker. A chunker
    # may attach the next marker to either side of a split or keep it alone.
    result = []
    marker = "i"
    previous = rows[start]
    for chunk in rows[start + 1:]:
        if chunk.full_manifest_position != previous.full_manifest_position + 1:
            return ()
        previous = chunk
        if chunk.external_restricted is not False:
            return ()
        raw = _normalize(chunk.wording("en"), 340)
        if raw is None:
            return ()
        if _SECTION.search(raw):
            # Never treat a partly recovered or continued list as complete.
            return tuple(result) if len(result) >= 2 and marker is None else ()
        leading = _LEADING.match(raw)
        if leading:
            observed = leading["marker"].lower()
            if marker is not None and marker != observed:
                return ()
            marker = observed
            raw = raw[leading.end():].strip()
            if not raw:
                continue
        trailing = _TRAILING.search(raw)
        next_marker = trailing["marker"].lower() if trailing else None
        sentence = raw[:trailing.start()] if trailing else raw
        predicate = _PREDICATE.match(sentence)
        # The opening grammatical verb is already identified, so it does not
        # need to look like an independent prose sentence to the word checker.
        opening = list(_ENGLISH_WORD.finditer(sentence, 0, predicate.end())) if predicate else []
        if (len(result) >= 6 or marker != _NUMBERS[len(result)]
                or not _PREDICATE.match(sentence) or not sentence.endswith(".")
                or _MIXED.search(sentence) or _ARABIC.search(sentence) or _direct_risk(sentence)
                or not _anonymous_english_words(sentence, list(_ENGLISH_WORD.finditer(sentence)),
                                                (word.span() for word in opening))):
            return ()
        if next_marker and next_marker != _NUMBERS[len(result) + 1]:
            return ()
        result.append(chunk)
        marker = next_marker
    return ()  # Require a clear end to the section on the same page.


def requirements_evidence(question, ranked, visible, language):
    """Complete ranked-page list only; never infer the student's academic level."""
    if language != "en" or _OTHER_CONTEXT.search(question):
        return None
    topics = {entry.key for entry in academic_intents(question)}
    if not topics or not re.search(r"\b(?:requirements?|conditions?|criteria|cgpa|minimum|qualify)\b", question, re.I):
        return None
    locations = tuple(dict.fromkeys(
        (c.university_id, c.document_id, c.version, c.page) for c in ranked
        if c.kind == "managed_pdf" and c.external_restricted is False
    ))
    visible = tuple(visible)
    editions = {loc[:3] for loc in locations}
    # Retrieval sometimes ranks a table of contents or a notice above a
    # numbered policy in the same cited edition. Scan the already authorized
    # edition for exact typed requirements headings, never other sources.
    alternatives = tuple(dict.fromkeys(
        (c.university_id, c.document_id, c.version, c.page) for c in visible
        if (c.university_id, c.document_id, c.version) in editions and c.kind == "managed_pdf"
        and c.external_restricted is False and _HEADING.fullmatch(c.wording("en"))
        and (c.university_id, c.document_id, c.version, c.page) not in locations
    ))[:8]
    groups = []
    for location in locations + alternatives:
        rows = sorted(
            (c for c in visible if c.kind == "managed_pdf" and type(c.full_manifest_position) is int
             and (c.university_id, c.document_id, c.version, c.page) == location),
            key=lambda c: c.full_manifest_position,
        )
        for index, chunk in enumerate(rows):
            if chunk.external_restricted is not False:
                continue
            heading = _normalize(chunk.wording("en"), 260)
            match = _HEADING.fullmatch(heading) if heading and not _direct_risk(heading) else None
            if not match:
                continue
            scope = match["scope"].lower()
            policy = match["policy"].strip().lower()
            topic = _SECTION_INTENT.get(policy)
            if topic not in topics:
                continue
            requested = re.search(r"\b(undergraduate|postgraduate)\b", question, re.I)
            if requested and requested[1].lower() != scope:
                continue
            list_chunks = _list_body(rows, index)
            if not list_chunks:
                continue
            # The scope label comes only from the checked, exact heading.
            # Do not include raw student text in the minimized provider intent.
            quantity = " Minimum. terms[cgpa] |" if re.search(r"\bcgpa\b", question, re.I) else ""
            if quantity and not any(re.search(r"\bcgpa\b", c.wording("en"), re.I) for c in list_chunks):
                continue
            intent = (f"{topic} | Scope: only the {scope} programme. Do not assume that level applies "
                      f"to this student. |{quantity} Requirement. terms[{policy}]")
            groups.append(RequirementEvidence(list_chunks, scope, intent))
    return groups[0] if len(groups) == 1 else None
