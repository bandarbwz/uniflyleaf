"""Recover complete, relevant passages without bypassing provider admission."""

import re
from collections import defaultdict

from university_api.pilot_disclosure_privacy import bound_passages_clear
from university_api.pilot_intent import academic_intents, normalize
from university_api.pilot_policy_language import (
    DEFINITION_REQUEST, DOCUMENT_REQUEST, REFUND_EXCLUSION, canonical_policy_query,
)
from university_api.pilot_question_intent import policy_operation_view, source_question
from university_api.tenant_corpus import instruction_positions, linked_instruction_block, search_terms


# Use local, generic signals to fill different parts of a question from the
# already authorized corpus. These are ranking cues, not policy or answers.
_FACETS = (
    ("definition", DEFINITION_REQUEST,
     r"\b(?:means|consists? of|refers? to|defined as|includes?|occurs when)\b"),
    ("documents", DOCUMENT_REQUEST,
     r"\b(?:supporting documents?|documentation|certificates?|written proof)\b|وثيق|مستند|شهاد"),
    ("procedure", r"\b(?:how (?:do|can|should|to)|procedures?|steps?|what form)\b|كيف",
     r"\b(?:submit|file|apply|complete|return|written|form|portal)\b|تقديم|تسليم|نموذج|استماره"),
    ("refund", r"\b(?:refunds?|reimburse\w*|" + REFUND_EXCLUSION + r")\b|استرداد|استرجاع",
     r"\b(?:refund\w*|reimburse\w*|nonrefundable)\b|استرداد|استرجاع"),
    ("deadline", r"\b(?:deadlines?|by when|until when|how long|last (?:date|day)|when)\b|موعد|متي|كم يستغرق",
     r"\b(?:within|before|after|no later than|deadlines?|days?|weeks?|months?)\b|خلال|موعد|قبل|بعد|ايام|اسابيع"),
    ("penalty", r"\b(?:penalt(?:y|ies)|deduct\w*|charges?|fines?)\b|غرام|عقوب|خصم",
     r"\b(?:penalt(?:y|ies)|deduct\w*|(?:administrative|processing) (?:fee|charge)|non[- ]refundable|fines?)\b|غرام|عقوب|خصم"),
    ("contact", r"\b(?:who|which office|where)\b|اين|من المسوول",
     r"\b(?:office|unit|department|registrar|head|coordinator|portal)\b|مكتب|قسم|مسجل"),
    ("eligibility", r"\b(?:requirements?|conditions?|eligib\w*|can|may)\b|اهلي|شروط|هل يمكن",
     r"\b(?:must|may|allowed|eligib\w*|only|provided|require\w*)\b|يجب|مسموح|شرط|فقط"),
)

_STOP = frozenset(("international", "local", "current", "official", "procedure", "relevant", "policy",
                   "page", "references", "university", "student", "deadline", "deadlines", "right", "answer",
                   "provide", "receive", "aware", "have", "take"))


_LINKED_QUALIFIER = re.compile(
    r"^\s*(?:however\b|but\b|unless\b|except\b|provided that\b|subject to\b|nevertheless\b"
    r"|this (?:rule|requirement|permission|exception|limit)\b)", re.I,
)


def _binding(chunk):
    return chunk.university_id, chunk.document_id, chunk.version, chunk.page


def recover_published_passages(question, ranked, visible, language, *, institution=None, candidates=()):
    """Keep exact, independently safe clauses and pick distinct aspects.

    This does not enlarge a student's readable corpus or authorize egress.
    Relations, named-person signals, approval RPCs and final review are still
    checked by the caller. If a facet has no verified evidence, Gemini can
    mark it unconfirmed, never guess it from the other facets.
    """
    if not ranked or not visible or language not in {"en", "ar"}:
        return ()
    visible = tuple(visible)
    # Keep the same candidate instances/versions returned by the authorized
    # selector. The secondary pool is not a permission to search another edition.
    visible_by_id = {row.id: row for row in visible}
    ranked = tuple(row for row in ranked if row == visible_by_id.get(row.id) and row.kind.startswith("managed_"))
    tenants = {row.university_id for row in ranked}
    if len(tenants) != 1:
        return ()
    candidate_rows = (*ranked, *(row for row in tuple(candidates)[:16]
                                  if row == visible_by_id.get(row.id) and row.university_id in tenants
                                  and row.kind.startswith("managed_")))
    core, title = source_question(question, {row.title for row in visible if row.university_id in tenants})
    if not core:
        return ()
    direct_ids = {row.id for row in ranked}
    docs = {_binding(row)[:3] for row in candidate_rows if not title or normalize(row.title).strip() == title}
    if not docs:
        return ()
    normalized = canonical_policy_query(normalize(core), search=True)
    topical_terms = search_terms(normalized) - _STOP
    operation_view = policy_operation_view(normalized) if language == "en" else normalized
    operation_terms = search_terms(operation_view) - _STOP if operation_view != normalized else set()
    intents = academic_intents(normalized)
    primary = min(intents, key=lambda intent: re.search(intent.pattern, normalized).start(), default=None)
    facets = [(name, re.compile(signal)) for name, trigger, signal in _FACETS if re.search(trigger, normalized)]
    ordered_candidates = tuple(dict.fromkeys(candidate_rows))
    preferences = {row.id: len(ordered_candidates) - i for i, row in enumerate(ordered_candidates)}
    # Outside the first packet a rank is only a tie breaker, not proof of relevance.
    preferences = {key: score if key in direct_ids else min(2, score) for key, score in preferences.items()}
    # Same-page neighboring clauses can supply context for a matched policy
    # without treating a different chapter's deadline or penalty as relevant.
    objectives = defaultdict(set)
    if primary:
        for chunk in visible:
            if (chunk.university_id, chunk.document_id, chunk.version) in docs and chunk.external_restricted is False:
                if re.search(primary.pattern, normalize(chunk.wording(language))):
                    objectives[(chunk.university_id, chunk.document_id, chunk.version)].add(chunk.page)
    eligible = []
    for chunk in visible:
        if (chunk.university_id, chunk.document_id, chunk.version) not in docs or chunk.external_restricted is not False:
            continue
        text = chunk.wording(language)
        lower = normalize(text)
        matches = sum(bool(re.search(intent.pattern, lower)) for intent in intents)
        overlaps = len(topical_terms & search_terms(lower))
        if operation_terms:
            overlaps = max(overlaps, len(operation_terms & search_terms(policy_operation_view(lower))))
        if chunk.id not in direct_ids and not matches and overlaps < 2:
            if not (chunk.id in preferences and overlaps and re.search(DEFINITION_REQUEST, normalized)):
                continue
        # Use the objective mentioned first for the procedure lane. For example,
        # a form for the refund is not necessarily the form for the original action.
        objective = bool(primary and re.search(primary.pattern, lower))
        related_page = chunk.page in objectives.get((chunk.university_id, chunk.document_id, chunk.version), ())
        eligible.append((chunk, lower, 7 * matches + 3 * overlaps + preferences.get(chunk.id, 0), objective,
                         bool(matches or overlaps >= 2
                              or overlaps and chunk.id in preferences and re.search(DEFINITION_REQUEST, normalized)),
                         related_page))

    # Score cheaply first, then evaluate the exact privacy/structure gate only
    # for the bounded candidate prefixes. A long corpus must not extend latency.
    selected = []
    safe = {}
    positioned = {(*_binding(row), row.full_manifest_position): row for row in visible
                  if row.full_manifest_position is not None and _binding(row)[:3] in docs}

    instructions = instruction_positions(visible)

    def group_for(chunk):
        if chunk.kind == "managed_instruction":
            return linked_instruction_block(chunk, instructions)
        if chunk.full_manifest_position is None:
            return (chunk,)
        # A follow-on condition is part of its original rule. Never send just
        # the first sentence when a current adjacent qualification is unusable.
        group = [chunk]
        for i in range(1, 4):
            row = positioned.get((*_binding(chunk), chunk.full_manifest_position + i))
            if row is None or not _LINKED_QUALIFIER.search(row.wording(language)):
                return tuple(group)
            group.append(row)
        return ()  # Beyond the bounded linked block; do not truncate it.

    def take(rows, count=1):
        for chunk, *_ in rows[:18]:
            if chunk in selected:
                continue
            group = group_for(chunk)
            if not group:
                continue
            ok = safe.get(chunk.id)
            if ok is None:
                ok = safe[chunk.id] = bound_passages_clear(group, language, institution=institution)
            if not ok:
                continue
            combined = tuple(dict.fromkeys((*selected, *group)))
            if len(combined) > 6 or sum(len(item.wording(language).encode()) for item in combined) > 4200:
                continue
            selected[:] = combined
            count -= 1
            if count == 0 or len(selected) == 6:
                return

    order = sorted(eligible, key=lambda item: -item[2])
    for name, signal in facets:
        if len(selected) >= 6:
            break
        matched = [item for item in order if item[4] and signal.search(item[1])]
        if primary and (len(intents) > 1 or len(facets) > 1):
            # In a compound turn, a generic facet needs the main topic in
            # its own clause, not just a distant text match in the same PDF.
            matched = [item for item in matched if item[3] or name == "refund" and item[5]]
        if name == "procedure":
            matched.sort(key=lambda item: not item[3])
        present = [item for item in matched if item[0] in selected]
        if present and name != "refund":
            continue
        if name == "refund":
            # Include limiting language alongside a refund rule when available.
            limit = re.compile(r"\b(?:no refund|non[- ]?refundable|not (?:be )?refundable|exceptions?|unless|only|not eligible)\b|لا يسترد|غير قابل للاسترداد")
            if present:
                matched = [item for item in matched if limit.search(item[1])]
            else:
                take(matched)
                matched = [item for item in matched if limit.search(item[1])]
        if len(selected) < 6:
            take(matched)
    if not facets:
        take([item for item in order if item[0].id in preferences], 6)
        if not selected:
            take(order)
    return tuple(selected)


def complete_passage_context(question, ranked, visible, language, *, institution=None, anchor=None):
    """Complete a partial packet with at most two adjacent current passages.

    A scoped heading or prerequisite can bind wording in a separately chunked
    rule. Keep only a minimal packet that passes the existing wire checks.
    """
    if not ranked or len(ranked) >= 6 or language not in {"en", "ar"}:
        return ()
    from university_api.pilot_question_intent import published_intent

    visible = tuple(visible)
    wanted = {_binding(item) for item in ranked}
    if len({binding[0] for binding in wanted}) != 1:
        return ()
    positions = defaultdict(set)
    for item in ranked:
        if item.kind == "managed_instruction" and item.full_manifest_position is not None:
            positions[_binding(item)].add(item.full_manifest_position)
    if not positions and not anchor:
        return ()
    ranked_ids = {item.id for item in ranked}
    neighbors = []
    for item in visible:
        if (item.id in ranked_ids or item.external_restricted is not False or
                not item.kind.startswith("managed_") or _binding(item) not in wanted):
            continue
        if item.id == anchor:
            neighbors.append((0, item))
        elif item.kind == "managed_instruction" and item.full_manifest_position is not None:
            distance = min((abs(pos - item.full_manifest_position)
                            for pos in positions.get(_binding(item), ())), default=3)
            if distance <= 2:
                neighbors.append((distance, item))
    neighbors.sort(key=lambda row: (row[0], row[1].full_manifest_position or 0, row[1].id))
    if not neighbors:
        return ()
    extras_and_ranked = tuple(dict.fromkeys((*ranked, *(row for _, row in neighbors[:2]))))
    instruction_index = instruction_positions(
        item for item in visible if item.kind == "managed_instruction" and _binding(item) in wanted
    )
    required = {item: linked_instruction_block(item, instruction_index) for item in extras_and_ranked
                if item.kind == "managed_instruction"}
    extra = []
    for _, candidate in neighbors[:2]:
        extra.append(candidate)
        packet = (*ranked, *extra)
        if len(packet) > 6 or sum(len(row.wording(language).encode()) for row in packet) > 4200:
            break
        # Preserve the existing complete-block check, including qualifiers.
        packet_set = set(packet)
        if any(not required[item] or not packet_set.issuperset(required[item])
               for item in packet if item in required):
            continue
        if (bound_passages_clear(packet, language, institution=institution) and
                published_intent(question, [row.wording(language) for row in packet],
                                 published_titles=(row.title for row in packet), institution=institution)):
            return packet
    return ()
