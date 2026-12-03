"""Deterministic answers from authorized owner publications, without model egress."""

import re

from university_api.pilot_intent import normalize
from university_api.pilot_question_intent import source_question
from university_api.pilot_disclosure_privacy import _direct_risk, _PUBLIC_POLICY_INJECTION
from university_api.tenant_corpus import search_terms

_DIRECTORY = re.compile(r"\b(?:heads? of programmes?|official contacts?|(?:faculty|university|campus|student services) directory)\b", re.I)
_RECORD = re.compile(
    r"(?P<role>Head of Programme|Official Contact): (?P<name>[\w .’'-]{2,80})"
    r" \| Programme: (?P<programme>[^|\r\n]{2,180})"
    r" \| Email: (?P<email>[a-z0-9._%+-]{1,64}@[a-z0-9.-]{3,180}|-)"
    r" \| Phone: (?P<phone>\+?[0-9][0-9 ()-]{6,21}[0-9]|-)",
    re.I,
)
_HOP = re.compile(r"\b(?:hop|head of (?:the )?programme?|official contact)\b|رييس (?:البرنامج|القسم)|مسوول البرنامج|الهوب", re.I)
_EMAIL = re.compile(r"\b(?:e-?mail(?: address)?)\b|ايميل|البريد", re.I)
_PHONE = re.compile(r"\b(?:phone|telephone|mobile|contact number|call)\b|رقم (?:التواصل|الهاتف|الجوال)|الهاتف|الجوال", re.I)
_OFFICE = re.compile(r"\b(?:unit|office|faculty|helpdesk|student services|admissions|library|registrar|department)\b", re.I)
_CONTACT = re.compile(r"\b(?:contact|reach|get in touch|call)\b|التواصل|اتواصل", re.I)
_ROLE_REPLY = re.compile(
    r"^\s*(?:(?:my |the )?(?:hop|head of (?:the )?programme?) (?:is|name is) |"
    r"(?:my |the )?(?:programme|program|major) (?:is|name is) |"
    r"(?:اسم )?(?:رييس البرنامج|مسوول البرنامج|الهوب|تخصصي)\s+)", re.I,
)
_SHORT_REPLY = re.compile(r"[\w .()/&'’-]{2,80}[.!?؟]?$", re.UNICODE)
_BULK = re.compile(r"\b(?:all|every|everyone|list|export|entire|download|everyone's|each)\b|جميع|كل الارقام|كل الايميلات", re.I)
_NON_TOPICAL = set("cite source reference notice poster image does handbook used form actually tell explain says policy".split())
_CONDITION = re.compile(r"\b(?:however|but|unless|except|provided that|subject to|only if|not)\b|لكن|الا اذا|باستثناء", re.I)
_COMPOUND = re.compile(r"(?:[?؟].*\w| and (?:how|when|what|why|where|who|can|does)\b| exceptions?\b)", re.I)
_QUANTITY = re.compile(r"\b(?:how (?:long|many|much)|duration|turnaround|deadline)\b|كم|مده", re.I)
_QUANTITY_RULE = re.compile(r"\b\d{1,3}\s*(?:(?:working|business|calendar)\s+)?(?:minutes?|hours?|days?|weeks?|months?|%)\b", re.I)


def _fields(value):
    email, phone = _EMAIL.search(value), _PHONE.search(value)
    return "contact" if (email and phone or not email and not phone) else "email" if email else "phone"


def directory_request(question, recent=()):
    """Carry the student's requested contact field across one local clarification."""
    value = normalize(question)
    if _BULK.search(value):
        return None
    # A direct lookup has a role and a contact request, not just a named person.
    role_reply = _ROLE_REPLY.match(value)
    if role_reply:
        if recent and _HOP.search(normalize(recent[0]["question"])) and (
            _EMAIL.search(normalize(recent[0]["question"])) or _PHONE.search(normalize(recent[0]["question"]))
            or _CONTACT.search(normalize(recent[0]["question"]))
        ):
            return _fields(normalize(recent[0]["question"])), value[role_reply.end():].strip(" .!؟?")
        return None
    role = _HOP.search(value)
    office = _OFFICE.search(value)
    if (role or office) and (_EMAIL.search(value) or _PHONE.search(value) or _CONTACT.search(value)):
        if not role and re.search(r"\b(?:via|using|through|by) email\b|\b(?:submit|apply|register|upload|file)\b", value):
            return None  # A procedure mentioning a contact is not a lookup.
        return _fields(value), value
    if recent and _SHORT_REPLY.fullmatch(value):
        previous = normalize(recent[0]["question"])
        if _HOP.search(previous) and (_EMAIL.search(previous) or _PHONE.search(previous) or _CONTACT.search(previous)):
            if not re.match(r"^(?:where|what|when|why|how|can|is|do|does|are|which|should)\b", value):
                return _fields(previous), value.strip(" .!؟?")
        if len(recent) > 1 and recent[0].get("status") == "answered" and (_EMAIL.search(value) or _PHONE.search(value)):
            earlier = directory_request(recent[0]["question"], recent[1:2])
            if earlier and earlier[1]:
                return _fields(value), earlier[1]
    return None


def resolve_directory(chunks, request):
    field, target = request
    target = normalize(target)
    if not target:
        return None
    words = set(re.findall(r"[^\W_]+", target))
    matches = []
    for chunk in chunks:
        if chunk.kind not in {"managed_image", "managed_pdf", "managed_instruction"} or not _DIRECTORY.search(chunk.title):
            continue
        record = _RECORD.fullmatch(chunk.wording("en").strip())
        if not record:
            continue
        name, programme = normalize(record["name"]), normalize(record["programme"])
        name_words = set(re.findall(r"[^\W_]+", name))
        programs = [part.strip() for part in programme.split("/")]
        acronyms = set(re.findall(r"\(([a-z0-9]{2,8})\)", programme))
        # Exact full name or programme wins over a unique surname/acronym.
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", target):
            rank = 3
        elif any(re.search(r"(?<!\w)" + re.escape(re.sub(r"\s*\([a-z0-9]{2,8}\)$", "", part)) + r"(?!\w)", target)
                 for part in programs):
            rank = 2
        elif words & (acronyms | {part for part in name_words if len(part) >= 3}):
            rank = 1
        else:
            continue
        # Do not broaden a HOP lookup to a generic directory entry.
        if record["role"].casefold() != "head of programme" and not (_OFFICE.search(target) or "official contact" in target):
            continue
        matches.append((rank, chunk, record))
    if matches:
        highest = max(rank for rank, _, _ in matches)
        winners = [(chunk, record) for rank, chunk, record in matches if rank == highest]
        if len(winners) == 1:
            chunk, record = winners[0]
            has_email, has_phone = record["email"] != "-", bool(re.search(r"[0-9]", record["phone"]))
            if {"email": has_email, "phone": has_phone, "contact": has_email or has_phone}[field]:
                return chunk
    return None


def image_excerpt(question, evidence, *, visible=()):
    """Offer an exact relevant image transcript when wording is not sendable.

    This doesn't infer from pictures or pretend that an excerpt answers an
    unsupported part. Complex/contradictory requests stay on the normal path.
    """
    images = tuple(chunk for chunk in evidence if chunk.kind == "managed_image")
    if not images or len(images) != len(evidence):
        return None
    core, _ = source_question(question, {chunk.title for chunk in images})
    if not core or _COMPOUND.search(core.rstrip(" ?؟")):
        return None
    words = search_terms(core) - _NON_TOPICAL
    if len(words) < 2 or _direct_risk(core) or _PUBLIC_POLICY_INJECTION.search(core):
        return None
    candidates = []
    for chunk in images:
        text = chunk.wording("en").strip()
        if (chunk.external_restricted is not False or len(text) < 30 or _direct_risk(text)
            or _PUBLIC_POLICY_INJECTION.search(text) or _DIRECTORY.search(chunk.title)
            or _QUANTITY.search(core) and not _QUANTITY_RULE.search(text)):
            continue
        text_words = search_terms(text)
        bound = (search_terms(chunk.title) | text_words) & words
        if len(bound) >= max(2, (len(words) + 1) // 2) and text_words & words:
            candidates.append((len(text_words & words), chunk))
    if not candidates:
        return None
    best = max(rank for rank, _ in candidates)
    winners = [c for rank, c in candidates if rank == best]
    if len(winners) != 1:
        return None
    winner = winners[0]
    # Do not isolate a rule when a retrieved companion contains an exception.
    for c in (*images, *visible):
        if (c == winner or (c.document_id, c.version, c.page) != (winner.document_id, winner.version, winner.page)
                or c.university_id != winner.university_id):
            continue
        if (c in images or c.full_manifest_position is None or winner.full_manifest_position is None
                or abs(c.full_manifest_position - winner.full_manifest_position) <= 1) and _CONDITION.search(c.wording("en")):
            return None
    if not winner.wording("en").strip():
        return None
    return winner


_CONTACT_ADDRESS = re.compile(r"[a-z0-9._%+-]{1,64}@[a-z0-9.-]{3,180}", re.I)
_CONTACT_PHONE = re.compile(r"\+?[0-9][0-9 ()-]{6,21}[0-9]")
_PERSON_LINE = re.compile(r"[^\W\d_]+(?:[ .’'-][^\W\d_]+){1,7}", re.UNICODE)
_PROGRAMME_LINE = re.compile(r"^(?:bachelor|diploma|master|foundation|doctor(?:ate)?|programme|program)\b", re.I)


def directory_ocr_suggestion(title, text):
    """Group clearly aligned OCR rows for human review against the original."""
    if not _DIRECTORY.search(title) or "|" in text:
        return text
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    rows = {}
    for i in range(2, len(lines)):
        candidate = lines[i]
        if not _CONTACT_ADDRESS.fullmatch(candidate) or not _PERSON_LINE.fullmatch(lines[i - 1]):
            continue
        begin = i - 2
        if not _PROGRAMME_LINE.match(lines[begin]):
            continue
        if begin and lines[begin - 1].endswith("/") and _PROGRAMME_LINE.match(lines[begin - 1]):
            begin -= 1
        programme = " ".join(lines[begin:i - 1])
        end = i + 1
        phone = "-"
        if end < len(lines) and _CONTACT_PHONE.fullmatch(lines[end]):
            phone = lines[end]
            end += 1
        row = f"Head of Programme: {lines[i - 1]} | Programme: {programme} | Email: {candidate} | Phone: {phone}"
        if _RECORD.fullmatch(row):
            rows[begin] = (row, end)
    if not rows:
        return text
    result = []
    i = 0
    while i < len(lines):
        if i in rows:
            row, i = rows[i]
            result.append("\n" + row + "\n")
        else:
            result.append(lines[i])
            i += 1
    return "\n".join(result).strip()
