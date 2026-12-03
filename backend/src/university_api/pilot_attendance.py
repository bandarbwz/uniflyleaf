"""Conservative retrieval of class attendance requirements with absence documentation."""

import re

from university_api.pilot_intent import academic_intents, normalize
from university_api.pilot_policy_language import DOCUMENT_REQUEST, canonical_policy_query


CLASS = r"\b(?:class(?:es)?|lectures?|lessons?|attendance|attend(?:ed|ing)?)\b|(?:محاضر|دروس|حصص|حضور|مواظب)"
THRESHOLD = (
    r"\b(?:how (?:many|much)|minimum|at least|no less than|percent(?:age)?|proportion|threshold|lowest|attendance rate)\b"
    r"|(?:حد.{0,5}ادني|نسب[هة]|اقل|كم)"
)
ABSENCE = r"\b(?:absen(?:t|ce|ces)|miss(?:ed|ing)?|unwell|illness|sick)\b|(?:غياب|غبت|فاتت|مرض|عذر)"
PROOF = (
    r"\b(?:proof|evidence|paperwork|document(?:ation|s)?|certificates?|doctor['’]?s?\s+note|medical\s+report)\b"
    r"|(?:اثبات|يثبت|دليل|مستند|وثيق|شهاد|تقرير)"
)
ALTERNATIVE = (
    r"\b(?:waiv\w*|exempt\w*|override\w*|substitut\w*|count as attend\w*|instead of attend\w*|"
    r"guarantee\w*|immigration approval|student pass approval|visa approval)\b"
    r"|(?:تعف[ىي]|يعف[ىي]|اعفاء|استثنا|تعوض|يعوض|بدل الحضور|(?:موافقه|ضمان).{0,14}(?:الهجره|التاشيره|الاقامه))"
)
EXAM_SCOPE = r"\b(?:exam(?:ination)?|assessment|test)\b|(?:امتحان|اختبار|تقييم)"

POLICY_MIN = re.compile(r"\b(?:minimum|at least|no less than|not less than)\b|(?:الحد الادني|علي الاقل|لا تقل)")
PERCENT = re.compile(r"(?<!\d)(?:[1-9]?\d(?:\.\d+)?|100(?:\.0+)?)\s*(?:[%٪]|per cent\b|percent\b|بالمئه)")
POLICY_REQUIRE = re.compile(
    r"\b(?:must|required|shall|need(?:s)? to|to be supported|to be substantiated)\b|"
    r"(?:يجب|يلزم|تتطلب|يتعين|يشترط)"
)
WRONG_DOMAIN = re.compile(EXAM_SCOPE + r"|\b(?:visa|immigration|insurance)\b|(?:تاشيره|الهجره|تامين)")
NONREQUIREMENT = re.compile(
    r"\b(?:no requirement|not required|not mandatory|optional|unnecessary|not need to|for example, how)\b|"
    r"(?:لا يلزم|غير مطلوب|اختياري)"
)
SENTENCES = re.compile(r"(?<=[.!?؟])\s+(?=[a-z\u0600-\u06ff])|[\r\n;]+")


def attendance_relation(question):
    """Specialize a class threshold, alone or with adjacent absence requirements."""
    query = canonical_policy_query(normalize(question))
    if all(re.search(facet, query) for facet in (CLASS, ABSENCE, PROOF)):
        if re.search(ALTERNATIVE, query) and (re.search(THRESHOLD, query) or re.search(r"attend|حضور|مواظب", query)):
            return "exception"
        if re.search(THRESHOLD, query):
            return "exception" if re.search(EXAM_SCOPE, query) else "requirements"
        if re.search(DOCUMENT_REQUEST, query) and not re.search(WRONG_DOMAIN, query):
            # Documentation is an objective on its own. Bind it to the same
            # class policy block, but do not ask the reviewer for a percentage.
            return "proof"
    # The same exact threshold can also answer the ordinary percentage
    # question without requiring an unrelated absence-documentation clause.
    if (re.search(THRESHOLD, query) and re.search(r"\b(?:attendance|attend)\b|حضور|مواظب", query)
            and re.search(r"\b(?:attendance|classes?|lectures?|lessons?)\b|حضور|مواظب", query)
            and not any(re.search(facet, query) for facet in (ABSENCE, PROOF, ALTERNATIVE, WRONG_DOMAIN))
            and not ({intent.key for intent in academic_intents(query)} - {"attendance"})
            and len([part for part in re.split(r"[?؟;؛]+", query) if part.strip()]) == 1
            and not re.search(r"\b(?:if|unless|except|without|instead|penalt(?:y|ies)|and what|and how)\b", query)):
        return "threshold"
    return None


def _facets(chunk):
    """Required thresholds and proof, not eligibility, exemptions or individual claims."""
    normalized = normalize(chunk.wording("en")).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    rules = [part for part in SENTENCES.split(normalized) if part.strip()]
    usable = [rule for rule in rules if not (WRONG_DOMAIN.search(rule) or NONREQUIREMENT.search(rule))]
    threshold = any(re.search(CLASS, rule) and POLICY_MIN.search(rule) and PERCENT.search(rule) for rule in usable)
    proof = any(re.search(ABSENCE, rule) and re.search(PROOF, rule) and POLICY_REQUIRE.search(rule)
                for rule in usable)
    return threshold, proof


def _location(chunk):
    return chunk.university_id, chunk.document_id, chunk.version, chunk.page


def attendance_evidence(chunks, *, threshold_only=False, proof_only=False):
    """Pair exact adjacent current clauses on the same immutable original page.

    Either clause may appear first. A filtered projection has no original
    position and cannot establish adjacency. Both conditions can still occur
    in a single admitted chunk. Never borrow a clause from another cohort,
    source, version, page or from an omitted current-registry row.
    """
    items = [chunk for chunk in chunks.values() if chunk.kind.startswith("managed_")]
    groups = {}
    for i, chunk in enumerate(items):
        threshold, proof = _facets(chunk)
        if proof_only and not threshold:
            # An explicit class-absence rule does not need an attendance rate
            # to establish what supporting material the student must provide.
            text = normalize(chunk.wording("en"))
            if proof and any(re.search(CLASS, sentence) and re.search(ABSENCE, sentence)
                             and re.search(PROOF, sentence) and POLICY_REQUIRE.search(sentence)
                             and not (WRONG_DOMAIN.search(sentence) or NONREQUIREMENT.search(sentence))
                             for sentence in SENTENCES.split(text)):
                groups[chunk.id] = (chunk,)
            continue
        if not threshold:
            continue
        if threshold_only:
            groups[chunk.id] = (chunk,)
            continue
        if proof:
            groups[chunk.id] = (chunk,)
            continue
        if chunk.full_manifest_position is None:
            continue
        candidates = [items[j] for j in (i - 1, i + 1) if 0 <= j < len(items)
                      and _location(items[j]) == _location(chunk)
                      and items[j].full_manifest_position is not None
                      and abs(items[j].full_manifest_position - chunk.full_manifest_position) == 1
                      and _facets(items[j])[1]]
        if len(candidates) == 1:
            groups[chunk.id] = tuple(sorted([chunk, *candidates], key=lambda item: item.full_manifest_position))
    # Distinct requirements inside one version need their own context.
    if proof_only:
        # A direct proof clause may also occur in one valid joint block.
        # Keep the complete block in that case, not two copies of its proof.
        paired = {c.id for group in groups.values() if len(group) > 1 for c in group}
        groups = {key: group for key, group in groups.items() if key not in paired or len(group) > 1}
    owners = [(_location(group[0])[:3]) for group in groups.values()]
    return groups if len(set(owners)) == len(owners) else {}
