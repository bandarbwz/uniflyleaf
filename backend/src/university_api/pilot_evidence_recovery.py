"""Recover complete, relevant passages without bypassing provider admission."""

import re
from collections import defaultdict

from university_api.pilot_disclosure_privacy import bound_passages_clear
from university_api.pilot_intent import academic_intents, normalize
from university_api.tenant_corpus import search_terms


# Use local, generic signals to fill different parts of a question from the
# already authorized corpus. These are ranking cues, not policy or answers.
_FACETS = (
    ("procedure", r"\b(?:how (?:do|can|should|to)|procedures?|steps?|what form)\b|كيف",
     r"\b(?:submit|file|apply|complete|return|written|form|portal)\b|تقديم|تسليم|نموذج|استماره"),
    ("refund", r"\b(?:refunds?|reimburse\w*)\b|استرداد|استرجاع",
     r"\b(?:refund\w*|reimburse\w*|nonrefundable)\b|استرداد|استرجاع"),
    ("deadline", r"\b(?:deadlines?|by when|until when|how long|last (?:date|day)|when)\b|موعد|متي|كم يستغرق",
     r"\b(?:within|before|after|no later than|deadlines?|days?|weeks?|months?)\b|خلال|موعد|قبل|بعد|ايام|اسابيع"),
    ("penalty", r"\b(?:penalt(?:y|ies)|deduct\w*|charges?|fines?)\b|غرام|عقوب|خصم",
     r"\b(?:penalt(?:y|ies)|deduct\w*|(?:administrative|processing) (?:fee|charge)|non[- ]refundable|fines?)\b|غرام|عقوب|خصم"),
    ("contact", r"\b(?:who|which office|where)\b|اين|من المسوول",
     r"\b(?:office|department|registrar|head|coordinator|portal)\b|مكتب|قسم|مسجل"),
    ("eligibility", r"\b(?:requirements?|conditions?|eligib\w*|can|may)\b|اهلي|شروط|هل يمكن",
     r"\b(?:must|may|allowed|eligib\w*|only|provided|require\w*)\b|يجب|مسموح|شرط|فقط"),
)

_STOP = frozenset(("international", "local", "current", "official", "procedure", "relevant", "policy",
                   "page", "references", "university", "student", "deadline", "deadlines", "right", "answer",
                   "provide", "receive", "aware", "have", "take"))


def recover_published_passages(question, ranked, visible, language, *, institution=None):
    """Keep exact, independently safe clauses and pick distinct aspects.

    This does not enlarge a student's readable corpus or authorize egress.
    Relations, named-person signals, approval RPCs and final review are still
    checked by the caller. If a facet has no verified evidence, Gemini can
    mark it unconfirmed, never guess it from the other facets.
    """
    if not ranked or not visible or language not in {"en", "ar"}:
        return ()
    visible = tuple(visible)
    docs = {(row.university_id, row.document_id, row.version) for row in ranked
            if row.kind.startswith("managed_") and row.external_restricted is False}
    if not docs:
        return ()
    normalized = normalize(question)
    topical_terms = search_terms(normalized) - _STOP
    intents = academic_intents(normalized)
    primary = min(intents, key=lambda intent: re.search(intent.pattern, normalized).start(), default=None)
    facets = [(name, re.compile(signal)) for name, trigger, signal in _FACETS if re.search(trigger, normalized)]
    preferences = {row.id: len(ranked) - i for i, row in enumerate(ranked)}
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
        if not preferences.get(chunk.id) and not matches and overlaps < 2:
            continue
        # Use the objective mentioned first for the procedure lane. For example,
        # a form for the refund is not necessarily the form for the original action.
        objective = bool(primary and re.search(primary.pattern, lower))
        related_page = chunk.page in objectives.get((chunk.university_id, chunk.document_id, chunk.version), ())
        eligible.append((chunk, lower, 7 * matches + 3 * overlaps + preferences.get(chunk.id, 0), objective,
                         bool(matches or overlaps >= 2), related_page))

    # Score cheaply first, then evaluate the exact privacy/structure gate only
    # for the bounded candidate prefixes. A long corpus must not extend latency.
    selected = []
    safe = {}
    def take(rows, count=1):
        for chunk, *_ in rows[:18]:
            if chunk in selected:
                continue
            ok = safe.get(chunk.id)
            if ok is None:
                ok = safe[chunk.id] = bound_passages_clear((chunk,), language, institution=institution)
            if not ok:
                continue
            if sum(len(item.wording(language).encode()) for item in [*selected, chunk]) > 4200:
                continue
            selected.append(chunk)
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
            limit = re.compile(r"\b(?:no refund|non[- ]refundable|exceptions?|unless|only|not eligible)\b|لا يسترد|غير قابل للاسترداد")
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
