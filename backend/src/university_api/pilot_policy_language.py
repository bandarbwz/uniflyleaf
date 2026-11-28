"""Shared local policy grammar. No answer facts, tenant labels or egress authority."""

import re

# Entire interrogative shapes keep document identity separate from a procedure,
# conditional request or question about who has already filed something.
DOCUMENT_REQUEST = (
    r"(?:what|which) (?:supporting )?(?:documents?|documentation|paperwork|proof|evidence)"
    r"(?: (?:do|would) (?:i|we|students) (?:need|have) to (?:submit|provide|show|present|supply|bring)"
    r"| (?:must|should|can) (?:i|we|students) (?:submit|provide|show|present|supply|bring)"
    r"| (?:is|are) (?:required|needed)(?: to (?:submit|provide|show|present|supply|bring))?)"
)
REFUND_EXCLUSION = r"non[- ]?refundable|not (?:be )?refundable"
FORMAL_STATUS = r"(?:officially|formally)(?= withdraw\w*\b)"
DEFINITION_REQUEST = r"(?:what (?:counts|qualifies) as|what is (?:the definition of|meant by))"
SUBMISSION_ACTION = (
    r"(?:make|lodge|file|submit|present)(?= (?:an? |the |my |our )?(?:appeals?|applications?|requests?)\b)"
)

_REFUND_EXCLUSION = re.compile(r"\b(?:" + REFUND_EXCLUSION + r")\b")
_ABSENCE_EVENT = re.compile(
    r"\b(?:miss(?:ed|ing)?|being absent from) (?:an? |the |my |our )?(?:class(?:es)?|lectures?|lessons?)\b"
)
_PROOF_FOR_ABSENCE = re.compile(r"\bto (?:justify|substantiate|document|prove) (?:a |the |my |our )?class absence\b")
_DOCUMENT_REQUEST = re.compile(r"\b(?:" + DOCUMENT_REQUEST + r")\b")
_DEFINITION = re.compile(r"^" + DEFINITION_REQUEST + r" ([a-z][a-z -]{1,75})[?.!]*$")
_DEFINITION_SIGNAL = re.compile(
    r"\b(?:means|consists of|refers to|defined as|is (?:the act|when|considered)|includes?|occurs when)\b"
)


def definition_subject(normalized):
    match = _DEFINITION.fullmatch(normalized.strip())
    return match[1] if match else ""


def defines_subject(normalized, subject):
    return bool(subject and re.search(r"\b" + re.escape(subject) + r"\b", normalized)
                and _DEFINITION_SIGNAL.search(normalized))
# Inflection families are checked against screened vocabulary by the caller.
# Only the word originating in a screened passage can be emitted as a term.
_WORD_FAMILIES = tuple(frozenset(group.split()) for group in (
    "refund refunds refunded refunding refundable refundability",
    "absence absences absent",
    "document documents documentation paperwork",
    "withdraw withdraws withdrew withdrawn withdrawing withdrawal withdrawals",
    "qualify qualifies qualified qualifying qualification qualifications",
    "enrol enrols enrolled enrolling enrolment enroll enrolls enrollment",
    "register registers registered registering registration registrations",
    "liable liability",
    "waive waives waived waiving waiver waivers",
    "expire expires expired expiring expiration expiry",
))
_FAMILY_BY_WORD = {word: group for group in _WORD_FAMILIES for word in group}


def policy_word_forms(word, inflect):
    """Yield deterministic family keys in addition to ordinary inflections."""
    yield from inflect(word)
    yield from sorted(_FAMILY_BY_WORD.get(word, ()))


def canonical_policy_query(normalized, *, search=False):
    """Represent ordinary phrasing without erasing negation or open conditions."""
    # The separate not/without/if relations generally remain untouched. This
    # adjective of exclusion carries its own polarity into the fixed facet.
    normalized = _REFUND_EXCLUSION.sub("not refundable" if search else "nonrefundable", normalized)
    normalized = _ABSENCE_EVENT.sub("class absence", normalized)
    if _DOCUMENT_REQUEST.search(normalized):
        normalized = _PROOF_FOR_ABSENCE.sub("for class absence", normalized)
    return normalized
