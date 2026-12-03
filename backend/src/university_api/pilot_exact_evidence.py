"""Bounded local selection of responsive, complete, current publication quotes."""

import re

from university_api.pilot_disclosure_privacy import (
    _anonymous_english_words, _direct_risk, _ENGLISH_WORD, _exact_published_prose_clear,
    _PUBLIC_POLICY_INJECTION, reviewed_delivery_clear, reviewed_text_clear,
)
from university_api.pilot_intent import normalize, original_language
from university_api.pilot_question_intent import policy_operation_view, source_question
from university_api.tenant_corpus import instruction_positions, linked_instruction_block, search_terms

_TIME = r"\b(?:\d{1,3}\s*(?:working |calendar |business )?(?:minutes?|hours?|days?|weeks?|months?)|(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|\d{1,2}:\d{2})\b"
_FACETS = (
    ("time", r"\b(?:how long|how many (?:days|weeks|months|minutes)|processing time|turnaround|deadline|by when)\b", _TIME),
    ("location", r"\b(?:where|which (?:office|desk|room|counter|portal))\b",
     r"\b(?:office|desk|desk counter|counter|portal|room|library|hall|centre|center)\b"),
    ("procedure", r"\b(?:how (?:do|can|should|to)|which form|what form|steps|procedure)\b",
     r"\b(?:submit|file|apply|complete|provide|collect|bring|use|fill|requests?)\b"),
    ("amount", r"\b(?:how much|cost|how many (?:credits|credit hours)|minimum (?:cgpa|gpa|percentage))\b",
     r"\b\d+(?:\.\d+)?\b"),
    ("payment", r"\b(?:only tuition|fees?|refund|instal+l?ments?|scholarship cover)\b",
     r"\b(?:refund\w*|fees?|charges?|instal+l?ments?|sponsor\w*|paid|pay)\b"),
    ("admission", r"\b(?:arriv\w*|enter)\b.{0,65}\b(?:late|after)\b|\blate\b.*\bexam\w*\b",
     r"\b(?:arriv\w*|enter)\b.*\b(?:allow\w*|permit\w*|cannot|not|may)\b"),
    ("extra_time", r"\b(?:extra|more|additional)\s+(?:exam(?:ination)? )?time\b",
     r"\b(?:additional|extra|more)\s+time\b"),
    ("documents", r"\b(?:required (?:documents|paperwork)|what (?:documents|proof)|supporting documents)\b",
     r"\b(?:documents?|certificates?|paperwork|evidence|proof)\b"),
)
_FACETS = tuple((n, re.compile(q), re.compile(w)) for n, q, w in _FACETS)
_COMMON = set("student students university policy procedure today term please time allow start end how what where when why may "
              "can will which could need requirements information another process submit about conditions official get take "
              "should seek help support amount many form apply ask more days access".split())
_BOUNDARY = re.compile(r"^\s*(?:but|however|unless|except|provided that|also|in addition|otherwise|subject to|and|or)\b", re.I)
_SEPARATOR = re.compile(r"\s*\?\s*|\s+(?:and|also)\s+(?=(?:where|how|which|what|when|will|can|do|does)\b)", re.I)
_SCHEDULE = re.compile(r"\b(?:when|what (?:day|date|time))\b.{0,55}\b(?:exam(?:ination)?|semester|term)\b.{0,22}\b(?:start|begin|take place)\b")


def _terms(text):
    raw = search_terms(policy_operation_view(normalize(text))) - _COMMON
    return {w.removesuffix("s") if len(w) > 4 and not w.endswith("ss") else w for w in raw}


def _complete_quote_clear(text, institution):
    if _exact_published_prose_clear(text, institution):
        return True
    # Layout-generated headings and bullets need a structural check, not a
    # weaker privacy filter. Check each body statement in its original form.
    segments = re.split(r"\s*[●•]\s*", text)
    if not 3 <= len(segments) <= 8:
        return False
    heading = re.sub(r"^\d{1,2}[.)]\s+", "", segments[0]).casefold().strip()
    if not re.fullmatch(
        r"(?:[a-z]+ ){1,7}(?:terms and conditions|eligibility criteria|application requirements|policy rules):", heading,
    ) or not _anonymous_english_words(heading, list(_ENGLISH_WORD.finditer(heading))):
        return False
    return all(
        len(part.split()) >= 6 and not _BOUNDARY.search(part)
        and re.search(r"\b(?:must|may|will|shall|only|are required|requires|does not|are eligible|appl(?:ies|y))\b",
                      part, re.I)
        and reviewed_text_clear(part, sources=[part], language="en")
        for part in segments[1:]
    )


def exact_policy_packet(question, ranked, visible, language, *, institution=None):
    """Choose full passages only when each requested facet has a unique witness.

    No university facts or provider-generated answer text enter this selector.
    A current authorized image, PDF and instruction all use the same proof.
    For ambiguous candidates keep the normal independently reviewed route.
    """
    if language != "en" or not ranked or _direct_risk(question) or _PUBLIC_POLICY_INJECTION.search(question):
        return ()
    visible = tuple(visible)
    allowed = {row.id: row for row in visible}
    tenant = ranked[0].university_id
    core, title = source_question(question, {r.title for r in visible if r.university_id == tenant})
    if not core or _SCHEDULE.search(normalize(core)):
        return ()
    fragments = [part for part in _SEPARATOR.split(core.strip()) if part.strip()]
    global_terms = _terms(core)
    if len(global_terms) < 2 or len(fragments) not in (1, 2, 3):
        return ()
    requested = []
    for part in fragments:
        normalized = policy_operation_view(normalize(part))
        facets = [(key, signal) for key, trigger, signal in _FACETS if trigger.search(normalized)]
        if not facets:
            return ()
        requested.extend((key, signal, _terms(part)) for key, signal in facets)
    if len(requested) > 4:
        return ()

    entries = instruction_positions(visible)
    pages = {(r.document_id, r.version, r.page, r.full_manifest_position): r for r in visible
             if r.university_id == tenant and r.full_manifest_position is not None}
    picked = []
    relevant = []
    candidates = list(ranked[:12])
    if len(fragments) > 1:
        # A one-shot ranking can overweigh the second half of a multipart
        # question. Recover only short exact lexical witnesses for each lane
        # from this student's current finite registry. Do not resubmit to AI.
        for _, signal, wanted in requested:
            matches = []
            for row in visible:
                if row in candidates or row.university_id != tenant or row.external_restricted is not False:
                    continue
                quote = row.wording("en")
                if signal.search(normalize(quote)):
                    terms = _terms(quote)
                    common = len(terms & global_terms)
                    if common >= 3 and (not wanted or len(terms & wanted) >= min(2, len(wanted))):
                        matches.append((common, row))
            matches.sort(key=lambda x: -x[0])
            if len(matches) <= 3 or matches[2][0] > matches[3][0]:
                candidates.extend(row for _, row in matches[:3] if row not in candidates)
    for row in candidates:
        if (allowed.get(row.id) != row or row.university_id != tenant or row.external_restricted is not False
                or row.kind not in {"managed_pdf", "managed_image", "managed_instruction"}
                or title and normalize(row.title).strip() != title):
            continue
        quote = row.wording("en").strip()
        if (not 30 <= len(quote) <= 1350 or original_language(quote) != "en" or _BOUNDARY.search(quote)
                or quote.endswith(":") or _direct_risk(quote) or _PUBLIC_POLICY_INJECTION.search(quote)
                or not reviewed_delivery_clear(re.sub(r"[●•]", " ", quote)) or not _complete_quote_clear(quote, institution)):
            continue
        quote_terms = _terms(quote)
        if len(quote_terms & global_terms) < 2:
            continue
        neighbors = linked_instruction_block(row, entries) if row.kind == "managed_instruction" else (row,)
        if neighbors != (row,):
            continue  # Keep linked exceptions on the full reviewed path.
        if row.full_manifest_position is not None:
            next_row = pages.get((row.document_id, row.version, row.page, row.full_manifest_position + 1))
            if next_row and _BOUNDARY.search(next_row.wording("en")):
                continue
        relevant.append((row, quote_terms, normalize(quote)))
    for _, signal, wanted in requested:
        ranked_terms = [(2 * len(wanted & terms) + len(global_terms & terms), row) for row, terms, quote in relevant
                        if signal.search(quote)]
        if not ranked_terms:
            return ()
        score = max(n for n, _ in ranked_terms)
        best = [r for n, r in ranked_terms if n == score]
        if len({r.wording("en") for r in best}) != 1:
            return ()
        if best[0] not in picked:
            picked.append(best[0])
    return tuple(picked) if 1 <= len(picked) <= 4 else ()
