"""Describe a student's question using controlled facets and screened source vocabulary.

This is a lossy, fail-closed disclosure boundary, not a translation service. Only
the application uses the original wording. Provider output cannot alter this view.
"""

import re

from university_api.pilot_disclosure_privacy import _AR_SOURCE_TERMS, _public_word_forms
from university_api.pilot_intent import academic_intents, nonacademic, normalize
from university_api.pilot_policy_language import (
    DEFINITION_REQUEST, DOCUMENT_REQUEST, FORMAL_STATUS, REFUND_EXCLUSION, SUBMISSION_ACTION,
    canonical_policy_query, policy_word_forms,
)
from university_api.pilot_procedure import _FACULTY_SEARCH, canonical_application_window, procedure_request, registration_window


# Preserve the direction of a relationship. Sorted topic terms across both sides
# alone cannot distinguish 'orientation before access' from 'access before orientation'.
_RELATIONS = (
    ("only if", r"only if|provided that|بشرط(?: ان)?"),
    ("except", r"unless|except(?: for)?|باستثناء|ما لم|الا اذا"),
    ("without", r"without|من دون|بدون|دون"),
    ("before", r"before|prior to|قبل"),
    ("after", r"after|following|بعد"),
    ("per", r"per|for each|لكل"),
    ("if", r"if|when (?:i|we) have|in the event of|(?:و|ف)?اذا|في حال(?:ه)?"),
    ("not", r"not|never|cannot|can['’]t|(?:do|does|is|are|would|should|did)n['’]t|لا|لم|لن|ليس|لست"),
)
_RELATION = re.compile(r"(?<!\w)(?:" + "|".join(f"(?P<r{i}>{expr})" for i, (_, expr) in enumerate(_RELATIONS)) + r")(?!\w)")

# Labels describe requests, never the university's policy. Each can occur in any
# topic, including subjects first introduced in a newly published source.
_FACETS = (
    ("Processing time.", r"how (?:long|soon)|processing time|turnaround|(?:و)?كم (?:ياخذ|تستغرق|يستغرق|مده)|مده (?:المعالجه|الانتظار)"),
    ("Timetable clash.", r"timetable (?:clash|conflict)|schedul(?:e|ing) conflict|(?:when )?(?:my |two )?(?:classes|subjects|courses) (?:overlap|clash|conflict)|بنفس الوقت|في نفس الوقت|تعارض (?:الجدول|المواد)|تداخل (?:المواد|المواعيد)"),
    # Match compound questions before consuming their modal ("how can", "who can").
    ("Authority.", r"who (?:can |must |should )?(?:approv\w*|sign\w*)|whose (?:approval|permission)|من (?:يعتمد|يوافق|صاحب الصلاحيه)"),
    ("Procedure.", r"how (?:do|can|should|to)|(?:official |required )?procedures?|(?:و)?كيف|(?:اقدم|اتقدم) (?:ب?طلب)?"),
    ("Permission.", r"can|could|may|allowed|permitted|(?:هل )?(?:اقدر|يمكنني|يجوز لي|يسمح لي)"),
    ("Required documents.", DOCUMENT_REQUEST),
    ("Definition.", DEFINITION_REQUEST),
    ("Exceptions.", r"(?:explain|describe|list|include|clarify|state|show)(?: me)? (?:any |the |all )?"
                    r"(?:(?:applicable|relevant) )?exceptions?|(?:what|are there) (?:are |any )?exceptions?"),
    ("Submit.", SUBMISSION_ACTION),
    ("Renewal.", r"(?<=student pass )renewal|renew(?:ing)? (?:an? |the |my |our )?student pass"),
    ("Refund exclusions.", REFUND_EXCLUSION),
    ("Formal status.", FORMAL_STATUS),
    ("Requirement.", r"(?:do|does) (?:i|we|a student|students) (?:need(?: to)?|have to)|must|required|requirements?|mandatory|supposed to|هل (?:يجب|يلزم)|مطلوب"),
    ("Percentage.", r"(?:what )?(?:percentage|percent|proportion)|كم النسبه|نسبه"),
    ("Quantity.", r"how many|how much|(?:و)?كم|عدد"),
    ("Term start.", r"from academic term start"),
    ("During academic term.", r"term window|during (?:the )?(?:academic term|semester|term)"),
    ("Deadline.", r"by when|until when|deadlines?|last (?:date|day)|اخر (?:تاريخ|موعد)|الموعد النهايي"),
    ("Additional time.", r"(?:extra|additional|more) (?:exam(?:ination)? )?time(?: to (?:finish|complete|write))?|وقت (?:اضافي|زياده)"),
    ("Current semester.", r"(?:this|(?:the |my |our )?current) semester|(?:هذا|الفصل) (?:الفصل الدراسي|الحالي|الدراسي الحالي)"),
    ("Tuition refund.", r"(?:receive|get|claim|request|qualify for|be eligible for)(?: a| an)? tuition(?: fee)? refunds?|tuition(?: fee)? refunds?"),
    ("Refund.", r"(?:receive|get|claim|request|qualify for|be eligible for)(?: a| an)? (?:fee )?refunds?|refunds?|استرداد|استرجاع"),
    ("Penalty.", r"penalt(?:y|ies)|late fees?|غرام(?:ه|ات)|عقوب(?:ه|ات)"),
    ("Timing.", r"when|(?:و)?متي"),
    ("Location.", r"where|(?:و)?اين|(?:و)?وين"),
    ("Duty.", r"obligation|obliged|obligated|يلزم|يجب"),
    ("Subjects.", r"subjects?|مادتين|مادتان|المادتين|مقررين"),
    ("Timetable.", r"جدولي|الجدول|جدول"),
    ("Above normal.", r"more than|(?:want|take|need) more|exceed\w*|overload|اكثر(?: من)?|تجاوز"),
    ("Below.", r"less than|fewer than|اقل من"),
    ("Minimum.", r"at least|minimum|علي الاقل|الحد الادني"),
    ("Maximum.", r"at most|maximum|علي الاكثر|الحد الاقصي"),
    ("Full-time.", r"full[ -]time|دوام كامل"),
    ("Part-time.", r"part[ -]time|دوام جزيي"),
    ("International student scope.", r"(?:as (?:an? )?|for )international students?"),
    ("Local student scope.", r"(?:as (?:an? )?|for )local students?"),
)

# Participant order can reverse an otherwise identical question. Preserve it
# for simple institutional actions; withhold more complex unparsed assignments.
_ROLES = r"faculty|committee|office|registrar|dean|department|board|coordinator|director|instructor"
_ROLE = re.compile(rf"\b(?:{_ROLES})\b")
_ROLE_ACTION = re.compile(
    rf"\b(?:the )?(?P<actor>{_ROLES}) (?P<verb>approve|review|submit|sign|authorize|process|accept|reject) "
    rf"(?:the )?(?P<owner>{_ROLES})['’]s (?P<object>request|application|form|appeal)\b"
)
# If the question names a different ordinary campus facility, preserve that
# constraint rather than silently treating it as the facility in the evidence.
_LOCATIONS = frozenset("laboratory studio campus classroom hall workshop pool library office clinic gym".split())

_WORD = re.compile(r"[a-z]+|[\u0621-\u064a]+")
_FILLER = frozenset("""
a about am an and any are as at be been being by could did do does for from get had has have help how i i'm in into
is it its me my need of on or our ourselves please should some supposed student students take tell that the their them
there these they this those to use us want was we were what whether which who whom will with would you your
so then okay
انا ان اني في فيه طلب هل هي هو عن من علي الي لي ما ماذا عندي اذا كان كانت كانه وماذا و ومتي وكم لو سمحت فضلا رجاء
""".split())
# A detached personal signature is irrelevant to a preceding complete question.
# Unrecognized or interleaved personal text remains unrepresentable.
_SIGNATURE = re.compile(r"(?:my (?:private )?(?:email(?: address)?|address) is|contact me at) "
                        r"[^\s@]+@[^\s@]+\.[^\s@.]+[.]?", re.I)
_STUDENT_INTRO = re.compile(
    r"^(?:i am|i['’]m) (?:an? )?(?:(?:international|local|full[ -]time|part[ -]time) )?student"
    r"(?: (?:at|of) [a-z][a-z '-]{0,60}?)?"
    r"(?:[.!]\s*|,\s*(?:and\s+)?(?=(?:i|we|what|how|when|where|can|may|do|could|is|are)\b))", re.I,
)
_CITATION_WORD = r"(?:(?:exact|specific|relevant|official|original|corresponding|university|pdf|handbook) ){0,3}"
_CITATION_TARGET = _CITATION_WORD + r"(?:(?:page )?(?:sources?|references?|citations?)|(?:pages?|sections?|clauses?)(?: numbers?)?)"
_SOURCE_REQUEST = re.compile(
    r"(?:[.!?]\s*|^)(?:please\s+)?(?:provide|cite|include|show(?: me)?)"
    r" (?:(?:the|an?) )?(?:(?:relevant |official )?(?:university )?policy and )?"
    + _CITATION_TARGET + r"[.!?]?\s*$", re.I,
)
# Source metadata is selected locally. Only recognize a title that matches the
# student's authorized publications, never a name inferred from their wording.
_SOURCE_LEAD = re.compile(
    r"^\s*(?:what (?:does|do) (?:the )?(?P<about>[^!?\n]{2,100}?) (?:say|state|mention) (?:about|on)\s+|"
    r"(?:according to|in) (?:the )?(?P<according>[^!?\n,]{2,100}?),\s*)", re.I,
)
_SOURCE_TAIL = re.compile(
    r"[.!?]\s*(?:please\s+)?(?:cite|provide|include|show(?: me)?) (?:(?:the|an?) )?"
    + _CITATION_TARGET + r" (?:in|from|of) (?:the )?(?P<title>[^.!?\n]{2,100})[.!?]?\s*$", re.I,
)
_DIRECT_SOURCE_TAIL = re.compile(
    r"[.!?]\s*(?:please\s+)?cite (?:the )?(?P<title>[^.!?\n]{2,100})[.!?]?\s*$", re.I,
)
_GENERIC_SOURCE = frozenset((
    "handbook", "student handbook", "university handbook", "university policy", "knowledge base",
    "knowledge base instruction", "knowledge base source",
))
_GENERIC_CITATION_LABEL = re.compile(
    r"(?:(?:knowledge base (?:instruction|source|reference|entry|article))|"
    r"(?:source|reference|notice)(?= (?:you used|used|for this answer)$))"
    r"(?: (?:you used|used|for this answer))?",
    re.I,
)


_CITATION_COMMAND = re.compile(
    r"(?:^|[.!?;]\s*)(?P<command>(?:please\s+)?(?:cite|provide|include|show(?: me)?)\s+[^.!?;]{1,360})(?=[.!?;]|$)",
    re.I,
)
_REQUEST_JOIN = re.compile(
    r"(?:\s*,\s*(?:and\s+)?|\s+and\s+)(?=(?:please\s+)?"
    r"(?:explain|describe|clarify|tell|state|list|include|what|when|where|which|who|how|do|does|can|is|are)\b)",
    re.I,
)


def _citation_command(text):
    """Identify metadata-only requests, including exact named source requests."""
    if _SOURCE_REQUEST.fullmatch(text):
        return True, None
    match = _SOURCE_TAIL.fullmatch("." + text) or _DIRECT_SOURCE_TAIL.fullmatch("." + text)
    return (True, match["title"]) if match else (False, None)


def _separate_citation_requests(question, resolve):
    """Strip citation metadata, keeping separately requested policy information."""
    parts, scopes, start = [], set(), 0
    for match in _CITATION_COMMAND.finditer(question):
        request = match["command"]
        citation, whole_title = _citation_command(request)
        # A real published title can itself contain 'and'; prefer an exact
        # complete name before looking for a new substantive clause.
        exact_request = citation and (whole_title is None or resolve(whole_title)[0])
        if not exact_request:
            for join in _REQUEST_JOIN.finditer(request):
                is_citation, title = _citation_command(request[:join.start()].strip())
                if not is_citation:
                    continue
                ok, chosen = resolve(title) if title is not None else (True, None)
                if not ok:
                    return "", None, False
                if chosen:
                    scopes.add(chosen)
                parts.extend((question[start:match.start("command")], request[join.end():]))
                start = match.end("command")
                break
            else:
                continue
        else:
            ok, chosen = resolve(whole_title) if whole_title is not None else (True, None)
            if not ok:
                return "", None, False
            if chosen:
                scopes.add(chosen)
            cut_start = match.start("command")
            # Keep a separator when the citation is between two asks, but
            # retain the historical punctuation-free trailing metadata form.
            if question[match.end():].strip("!?;. "):
                parts.append(question[start:cut_start])
                start = match.end("command") + 1
                parts.append(" ")
            else:
                prior = question[start:cut_start].rstrip()
                parts.append(prior.rstrip(".!?;"))
                start = len(question)
    parts.append(question[start:])
    return "".join(parts).strip(), next(iter(scopes), None), len(scopes) <= 1


def source_question(question, published_titles=()):
    """Remove citation-only instructions and scope an exact published title."""
    core = question
    sources = {normalize(title).strip() for title in published_titles}

    def resolve(label):
        requested = normalize(label).strip(" \"'“”")
        matches = {title for title in sources if title == requested
                   or requested.count(" ") >= 1 and title.endswith(" " + requested)}
        if len(matches) == 1:
            return True, matches.pop()
        return requested in _GENERIC_SOURCE or bool(_GENERIC_CITATION_LABEL.fullmatch(requested)), None

    core, chosen, scoped = _separate_citation_requests(core, resolve)
    if not scoped:
        return "", None
    core = _SOURCE_REQUEST.sub("", core).strip()
    tail = _SOURCE_TAIL.search(core) or _DIRECT_SOURCE_TAIL.search(core)
    if tail:
        ok, trailing = resolve(tail["title"])
        if not ok or trailing and chosen and trailing != chosen:
            return "", None
        chosen = trailing or chosen
        core = core[:tail.start()].strip()
    lead = _SOURCE_LEAD.match(core)
    if not lead:
        return core, chosen
    label = lead["about"] or lead["according"]
    ok, leading = resolve(label)
    if ok:
        if leading and chosen and leading != chosen:
            return "", None
        return core[lead.end():], leading or chosen
    if re.search(r"\b(?:handbook|manual|guide|catalog(?:ue)?)\b", normalize(label)):
        return "", None
    return core, chosen


_NUMBER = re.compile(r"\d+(?:[.,٫]\d+)?")
_UNIT = re.compile(r"(?<![\w.,])(?:(\d{1,2})\s*(?:to|[–-]|الي)\s*)?(\d{1,2})[ ]+"
                   r"(credit hours?|working days?|business days?|days?|weeks?|months?|hours?|minutes?|seconds?|credits?|books?|courses?|"
                   r"ايام|اسابيع|اشهر|ساعات|دقائق|ثوان|مقررات|كتب)(?!\w)")
_UNIT_MAP = {"ايام": "day", "اسابيع": "week", "اشهر": "month", "ساعات": "hour", "دقائق": "minute", "ثوان": "second", "مقررات": "course", "كتب": "book"}


def _unit(match):
    lower, upper, name = match.groups()
    count = str(int(upper)) if lower is None else f"{int(lower)}–{int(upper)}"
    return count, _UNIT_MAP.get(name, name.removesuffix("s"))


def _word_stems(word):
    yield word
    if word.endswith("ies") and len(word) > 4:
        yield word[:-3] + "y"
    elif word.endswith("s") and len(word) > 3:
        yield word[:-1]
        if word.endswith(("sses", "shes", "ches", "xes", "zes")):
            yield word[:-2]
    for ending in ("ing", "ed"):
        if word.endswith(ending) and len(word) > len(ending) + 2:
            stem = word[:-len(ending)]
            yield stem
            yield stem + "e"
            if len(stem) > 3 and stem[-1] == stem[-2] and stem[-1] not in "aeiou":
                yield stem[:-1]


_REQUIREMENTS_FOLLOWUP = re.compile(
    r"^(?:and )?(?:what (?:other|additional) (?:requirements?|conditions?|criteria)(?: (?:are there|apply|"
    r"do i need(?: to (?:meet|complete|fulfill|satisfy))?))?|"
    r"what else (?:do i need(?: to (?:meet|complete|fulfill|satisfy))?|is required)|"
    r"are there any other requirements)[.!?]*$", re.I,
)
_CONTEXT_SUBJECT = {"graduation": "Graduation requirements"}


def contextual_academic_query(question, previous):
    """Resolve an otherwise topic-less follow-up using the owned, answered turn."""
    if (not previous or not _REQUIREMENTS_FOLLOWUP.fullmatch(normalize(question).strip())
            or academic_intents(question)):
        return question
    prior = {topic.key for topic in academic_intents(previous)} - {"assessment"}
    if len(prior) != 1:
        return question
    subject = _CONTEXT_SUBJECT.get(next(iter(prior)))
    return f"{subject}. {question}" if subject else question


# Conversation resolution is local and opt-in by grammar. A self-contained
# question, a topic change, or an unbound named entity is never rewritten.
_CONTEXT_COMMAND = re.compile(
    r"^(?:(?:so|and|then|okay|ok)[, ]+)?(?:(?:how|when|where|who|what|can|may|could|would|do|does|"
    r"is|are|will|should)\b|(?:كيف|متي|وين|اين|ايش|وش|هل|كم|طيب)\b)", re.I,
)
_CONTEXT_REFERENT = re.compile(
    r"\b(?:for it|for that|for them|about it|about that|to it|to them|with it|"
    r"does it(?! matter)|is it(?! (?:possible|okay|ok|legal|necessary|true|mandatory|advisable)\b)|"
    r"can it|are they|do they|it cost|it take|do that|"
    r"(?:submit|send|collect|renew|use|complete|get|request|cancel|find|obtain|pay|download|bring|change|book|appeal) it|"
    r"its (?:deadline|requirements?|fee|cost|conditions?|documents?|contact|form|location|date|rules?)|their (?:requirements?|fee|conditions?|documents?)|"
    r"that (?:rule|policy|procedure|source|instruction|programme|award|scholarship|form)|"
    r"this (?:rule|policy|procedure|instruction|programme|award|scholarship|form))\b"
    r"|(?<!\w)(?:عليها|عليه|لها|له|عنه|عنها|منها|منه|فيها|فيه|هذا الشرط|هذي التعليمات|هذا النموذج)(?!\w)",
    re.I,
)
_CONTEXT_ELLIPSIS = re.compile(
    r"^(?:and |so |then |what about |how about |and what about )?"
    r"(?:the )?(?:deadline|time limit|processing time|required documents|documents|forms?|fees?|"
    r"penalt(?:y|ies)|exceptions?|steps|requirements?|eligibility|contact details|office|location|"
    r"for (?:international|local|full[ -]time|part[ -]time) students?)"
    r"|^(?:(?:and|so|then) )?(?:how do i apply|where do i go|how much does it cost|"
    r"what should i bring|what do i need to bring|how can i apply|what happens next)"
    r"|^(?:طيب |و )?(?:الرسوم|الموعد|المستندات|الاوراق المطلوبه|الشروط|الخطوه التاليه|كيف اقدم|وين اروح)"
    r"|^(?:dan |bagaimana dengan )?(?:tarikh akhir|dokumen|yuran|syarat)"
    r"|^(?:那)?(?:截止日期|需要什么材料|需要哪些材料|费用|怎么申请)(?:呢)?",
    re.I,
)
_CONTEXT_OPENING = re.compile(r"^(?:(?:and|so|then|okay|ok)[, ]+|(?:طيب|يعني)\s+)", re.I)
_CONTEXT_TERMS = re.compile(r"[a-z]+|[\u0621-\u064a]+")
_CONTEXT_AUTH = re.compile(
    r"\b(?:do|can|may|how|what|does|is|must|are|which|students?|you|i|my|the|a|an|and|or|about|for|from|in|on|at|"
    r"before|after|except|not|no|only|if|cost|fee|fees|take|cover|requirements?|approval|academic|source|policy|"
    r"guide|handbook|instruction|instructions|procedures|please|cite|page)\b"
)
_PUBLIC_AWARD = re.compile(
    r"\b(?:scholarship by [a-z]{3,14}|(?:merit|corporate|academic|need based) scholarship)\b"
)


def is_conversational_followup(question):
    """Recognize explicit references and short, bounded ellipses."""
    value = normalize(question).strip()
    first_clause = re.split(r"[.!?؟;؛]", value, maxsplit=1)[0]
    return bool(_REQUIREMENTS_FOLLOWUP.fullmatch(value)
                or _CONTEXT_COMMAND.match(first_clause) and _CONTEXT_REFERENT.search(first_clause)
                or _CONTEXT_ELLIPSIS.fullmatch(value.rstrip("?؟.!。？！ "))
                or re.fullmatch(r"(?:and |so |then |و)?(?:when|why|how much|how long|متي|ليش|كم)[?؟.! ]*", value))


def _subject_from_verified_text(previous, text, title):
    prev = normalize(previous)
    passage = normalize(text)
    # Published designations win over nearby incidental fee or date nouns.
    awards = {item[0] for item in _PUBLIC_AWARD.finditer(passage) if item[0] in prev}
    if awards:
        return next(iter(awards)) if len(awards) == 1 else None
    # Pick an exact, ordered phrase already present in both the cited source
    # and the local previous question, rather than guessing from keywords.
    candidates = {}
    for value, title_bonus in ((passage, 0), (normalize(title), 3)):
        words = list(_CONTEXT_TERMS.finditer(value[:1200]))
        for start, first in enumerate(words):
            if _CONTEXT_AUTH.fullmatch(first[0]):
                continue
            for end in range(start + 1, min(start + 4, len(words))):
                last = words[end]
                if _CONTEXT_AUTH.fullmatch(last[0]):
                    continue
                phrase = value[first.start():last.end()]
                if not re.fullmatch(r"[a-z\u0621-\u064a ]{5,65}", phrase):
                    continue
                if not re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", prev):
                    continue
                # Require at least two informative words. A generic verb plus
                # pronoun is not a subject, even if it recurs in both texts.
                useful = [word for word in _CONTEXT_TERMS.findall(phrase) if not _CONTEXT_AUTH.fullmatch(word)]
                if len(useful) >= 2:
                    score = 3 * len(useful) + title_bonus + int(len(phrase) >= 15)
                    candidates[phrase] = max(candidates.get(phrase, 0), score)
    if not candidates:
        # Different surface names can describe the same grounded topic (for
        # example, a common name and the designation in the cited policy).
        # Use a shared intent only when its best approved phrase actually
        # occurs together in the cited text, not merely in the student's message.
        in_passage = {intent.key for intent in academic_intents(passage)}
        shared = [intent for intent in academic_intents(prev) if intent.key in in_passage]
        if len(shared) != 1:
            return None
        aliases = {" ".join(words) for words in shared[0].aliases if len(words) >= 2}
        exact = {alias for alias in aliases if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", passage)}
        if not exact:
            return None
        size = max(len(alias.split()) for alias in exact)
        longest = [alias for alias in exact if len(alias.split()) == size]
        return longest[0] if len(longest) == 1 else None
    best = max(candidates.values())
    if len(winners := [p for p, score in candidates.items() if score == best]) != 1:
        return None
    return winners[0]


def resolve_verified_followup(question, previous, citations):
    """Resolve one referent from current citations of the same owned chat.

    Returns a locally rewritten question and the ID of the public anchor.
    No previous message or citation is copied into a provider payload here.
    """
    if not previous or not is_conversational_followup(question) or nonacademic(question):
        return question, None
    if len({chunk.university_id for chunk in citations}) != 1:
        return question, None
    matches = [(chunk.id, subject, chunk.document_id) for chunk in citations
               if (subject := _subject_from_verified_text(previous, chunk.wording("en"), chunk.title))]
    # Multiple current documents can support the same subject. If one
    # document is unbound or a different subject wins, ask rather than guess.
    if (len({subject for _, subject, _ in matches}) != 1
            or {document for _, _, document in matches} != {chunk.document_id for chunk in citations}):
        return question, None
    anchor, subject, _ = matches[0]
    # Keep legacy graduation framing for exact, already-supported follow-ups.
    if _REQUIREMENTS_FOLLOWUP.fullmatch(normalize(question).strip()):
        return f"{subject}. {question}", anchor
    raw = _CONTEXT_OPENING.sub("", question.strip())
    normalized = normalize(raw)
    if re.fullmatch(r"(?:when|why|how much|how long|متي|ليش|كم)[?؟.! ]*", normalized):
        return f"{subject}. {raw}", anchor
    if _PUBLIC_AWARD.fullmatch(subject):
        rewritten, changed = re.subn(r"\b(?:register|sign up) for (?:it|that|this scholarship)\b",
                                     f"apply for the {subject}", raw, count=1, flags=re.I)
        if changed and not _CONTEXT_REFERENT.search(normalize(rewritten)):
            return rewritten, anchor
    # Explicit relation words are preserved. Leaving the anaphor intact in
    # the internal text is safe only when the context is separately anchored.
    def replace_reference(match):
        words = match[0].split()
        if len(words) == 2 and words[0].lower() in {"for", "to", "about", "with", "submit", "send", "collect",
                                                     "renew", "use", "complete", "get", "request", "cancel",
                                                     "find", "obtain"}:
            return f"{words[0]} the {subject}"
        return match[0]

    scoped = _CONTEXT_REFERENT.sub(replace_reference, raw, count=1)
    return (scoped if scoped != raw else f"{subject}. {raw}"), anchor


# Academic time scopes can be represented independently of a retrieved quote.
# The reviewer must still establish whether the supplied rule applies to the
# requested period. Never turn an unbound date or number into a general period.
_ACADEMIC_PERIODS = {
    "semester": "semester", "term": "term", "academic year": "academic year",
    "فصل دراسي": "semester", "فصل": "semester", "سنه دراسيه": "academic year",
}


# Surface forms of ordinary academic operations. These are not topic rules or
# answers. A mapping used for model input must end in an exact occurrence in
# the already screened evidence. Search may use the canonical spelling locally.
_OPERATION_VIEWS = (
    (r"\blabs?\b", r"\blaborator(?:y|ies)\b", "laboratory"),
    (r"\b(?:hand|turn)(?:ing)? in\b", r"\bsubmit(?:s|ting|ted)?\b", "submit"),
    (r"\b(?:pick(?:ing)? up)\b", r"\bcollect(?:s|ing|ed)?\b", "collect"),
    (r"\bsign(?:ing)? up\b", r"\bregister(?:s|ing|ed)?\b", "register"),
    (r"(?:(?<=\bi )|(?<=\bwe )|(?<=\bto )|(?<=\bstudents ))book(?= (?:a|an|the|my|our|this)\b)",
     r"\breserv(?:e|es|ed|ing)\b", "reserve"),
    (r"\bfinish(?:ing)?(?= (?:the )?(?:safety |mandatory )?(?:orientation|training|course|workshop|form|application)\b)",
     r"\bcomplet(?:e|es|ed|ing)\b", "complete"),
    # A safe orientation named by the source can answer a question about the
    # safety training required. Never equate an arbitrary training course or
    # certificate with the particular orientation.
    (r"\bsafety training\b", r"\bsafety orientation\b", "safety orientation"),
    (r"\bend date\b", r"\bdeadline\b", "deadline"),
    (r"\b(?:divide|split) (?:my |our |the |your )?(?:tuition(?: fees?)?|fees?|payments?)\b"
     r"|\b(?:pay|payment) (?:my |our |the )?(?:tuition(?: fees?)?|fees?) in (?:parts|segments)\b",
     r"\b(?:instalments?|installments?|payment plans?)\b", "fee instalment"),
)
_OPERATION_VIEWS = tuple((re.compile(left), re.compile(right), canonical)
                         for left, right, canonical in _OPERATION_VIEWS)


def policy_operation_view(text):
    """An additional lexical search view, never data sent to a provider."""
    for request, published, canonical in _OPERATION_VIEWS:
        text = request.sub(canonical, text)
        text = published.sub(canonical, text)
    return text


def _source_bound_operations(fragment, screened_passages):
    for query_form, source_form, _ in _OPERATION_VIEWS:
        if not query_form.search(fragment):
            continue
        # An exact surface form already present could refer to a different
        # institutional rule (e.g. both training and orientation). Do not
        # resolve it to the other operation merely because both appear.
        if any(query_form.search(source) for source in screened_passages):
            continue
        alternatives = [m[0] for source in screened_passages for m in source_form.finditer(source)]
        if alternatives:
            fragment = query_form.sub(alternatives[0], fragment)
    return fragment


def published_intent(question, passages, *, published_titles=(), institution=None):
    """Build a compact view for a packet of already privacy-screened university text."""
    if not isinstance(question, str) or not 1 <= len(question) <= 2000 or nonacademic(question):
        return None
    # A conversational introduction is not an eligibility assertion. The
    # authenticated profile supplies that context, and citations are automatic.
    prepared, _ = source_question(_STUDENT_INTRO.sub("", question, count=1), published_titles)
    prepared = re.sub(r"^\s*what (?:is|are) (?:the )?(?:rules?|polic(?:y|ies)|guidelines?) (?:for|on|about)\s+",
                      "", prepared, flags=re.I)
    raw_query = normalize(prepared)
    if isinstance(institution, str) and institution.strip():
        # The institutional alias must come from the authenticated tenant, not
        # from the question. Retain the requested student category as a facet.
        label = re.escape(normalize(institution).strip()).replace(r"\ ", r"\s+")
        raw_query = re.sub(
            r"(?P<cohort>\bas (?:an? )?(?:(?:international|local|full[ -]time|part[ -]time) )?student)"
            r" (?:at|of) " + label + r"(?=\s|[.!?,؟؛;]|$)", r"\g<cohort>", raw_query,
        )
    window = bool(registration_window(raw_query))
    sections = re.split(r"[?؟]", canonical_policy_query(canonical_application_window(raw_query)))
    if len(sections) >= 2 and _SIGNATURE.fullmatch(sections[-1].strip()):
        sections.pop()
    query = " ? ".join(sections).replace("i'm", "i am").replace("i’m", "i am")
    query = re.sub(r"\b(?:that )?(?:i|we) should be aware of(?=[,.!?]|\s*$|\s+\?)", "", query)
    if not re.fullmatch(r"[a-z\d\u0621-\u064a\s'’%,.!?؟؛;،:()–—/-]+", query) or re.search(r"(?:https?|mailto|tel):", query):
        return None

    vocabulary = {}
    approved_quantities = set()
    normalized_passages = tuple(normalize(passage) for passage in passages)
    screened = " ".join(normalized_passages)
    arabic_terms = {word: pattern.search(screened).group() for pattern, translations in _AR_SOURCE_TERMS
                    if pattern.search(screened) for word in translations}
    for text in normalized_passages:
        approved_quantities.update(_unit(m) for m in _UNIT.finditer(text))
        for word in sorted(set(_WORD.findall(text)) - _FILLER):
            for stem in policy_word_forms(word, _word_stems):
                vocabulary.setdefault(stem, word)

    topics = academic_intents(query)
    frames = [item.key.replace("_", " ") for item in topics]
    if window:
        frames.append("Application window.")
    source_terms_used = False
    scoped = procedure_request(query)
    scoped_name = scoped[2] if scoped else None
    if scoped_name:
        initials = "".join(w[0] for w in scoped_name.split())
        # A student can arrange public words into a different private phrase.
        # Copy only the exact label found within one vetted passage. An acronym
        # alone can stand for a pre-existing controlled institutional alias.
        name = re.compile(r"(?<!\w)" + re.escape(scoped_name) + r"(?!\w)")
        matches = (name.search(normalize(passage)) for passage in passages)
        exact = next((match for match in matches if match), None)
        if exact:
            frames.append(exact[0])
        elif scoped_name in _FACULTY_SEARCH.values() and initials in _WORD.findall(screened):
            frames.append(initials.upper())
        else:
            return None

    def describe(fragment, *, relation):
        nonlocal source_terms_used
        conditional = bool(relation)
        if relation == "per":
            period = _ACADEMIC_PERIODS.get(fragment.strip(" ,،.;!"))
            if period:
                return [period]
        if not fragment.strip(" ,،.;!"):
            return []
        labels = []
        remainder = fragment
        for label, expr in _FACETS:
            pattern = r"(?<!\w)(?:" + expr + r")(?!\w)"
            if re.search(pattern, remainder):
                labels.append("overload." if label == "Above normal." and any(t.key == "credit_load" for t in topics) else label)
                remainder = re.sub(pattern, " ", remainder)
        if any(topic.key == "exam_lateness" for topic in topics):
            # Canonicalize the source-backed examination concept, not its
            # conditions, duration or outcome.
            remainder = re.sub(
                r"\b(?:arriv\w* late (?:to|for|at) (?:an? |the )?exam(?:ination)?|"
                r"(?:access|entry|enter(?:ing)?) (?:to )?(?:the )?exam(?:ination)?(?: hall)? late|"
                r"late (?:to |for )?(?:an? |the )?exam(?:ination)?)\b",
                " examination ", remainder)
        if len(_ROLE.findall(remainder)) >= 2:
            assignment = _ROLE_ACTION.search(remainder)
            if not assignment or len(_ROLE.findall(remainder)) != 2:
                return None
            actor, action, owner, subject = assignment.groups()
            if any(term not in vocabulary for term in (actor, owner)):
                return None
            source_terms_used = True
            labels.append(f"actor[{actor}] action[{action}] {subject}-owner[{owner}]")
            remainder = remainder[:assignment.start()] + " " + remainder[assignment.end():]
        quantities = list(_UNIT.finditer(remainder))
        if any(_unit(m) not in approved_quantities for m in quantities) or _NUMBER.search(_UNIT.sub(" ", remainder)):
            return None
        labels.extend(" ".join(_unit(m)) for m in quantities)
        remainder = _UNIT.sub(" ", remainder)
        # Source terms always come from the screened evidence, never from
        # copying a student's clause. Retain order only between semantic frames.
        if scoped_name:
            # Only consume the faculty phrase that the existing retrieval resolver
            # identified and that the screened material just confirmed.
            for phrase in (scoped_name, *(key for key, value in _FACULTY_SEARCH.items() if value == scoped_name)):
                remainder = remainder.replace(phrase, " ")
        remainder = _source_bound_operations(remainder, normalized_passages)
        topic_words = set()
        for topic in topics:
            for match in re.finditer(topic.pattern, remainder):
                topic_words.update(_WORD.findall(match[0]))
        terms = set()
        for word in _WORD.findall(remainder):
            if word in _FILLER:
                continue
            evidence_terms = {vocabulary[s] for s in policy_word_forms(word, _word_stems) if s in vocabulary}
            evidence_terms.update(arabic_terms[s] for s in _public_word_forms(word) if s in arabic_terms)
            if evidence_terms:
                terms.update(evidence_terms)
            elif word not in topic_words:
                named_locations = set(_word_stems(word)) & _LOCATIONS
                if not named_locations:
                    return None
                labels.append("location[" + sorted(named_locations)[0] + "]")
        if len(terms) > 12:
            return None
        if terms:
            source_terms_used = True
            labels.append("terms[" + ", ".join(sorted(terms)) + "]")
        # A conditional whose subject cannot be represented must stay local.
        if conditional and not labels:
            return None
        return labels

    for sentence in re.split(r"[?؟;؛.!]", query):
        if not sentence.strip():
            continue
        start, relation = 0, ""
        parts = []
        for match in _RELATION.finditer(sentence):
            fragment = describe(sentence[start:match.start()], relation=relation)
            if fragment is None or relation and not fragment:
                return None
            if fragment:
                parts.append((relation + " " + " ".join(fragment)).strip())
            relation = _RELATIONS[int(match.lastgroup[1:])][0]
            start = match.end()
        fragment = describe(sentence[start:], relation=relation)
        if fragment is None or relation and not fragment:
            return None
        if fragment:
            parts.append((relation + " " + " ".join(fragment)).strip())
        if not parts and not academic_intents(sentence):
            return None
        frames.extend(parts)

    if not topics and not source_terms_used:
        return None
    result = " | ".join(frames)
    return result if 0 < len(result.encode()) <= 600 else None


# These describe information the student asked for. They carry no source facts,
# student text, or answers. Keep labels local when presenting a partial answer.
_REVIEW_NEEDS = {
    "applies": ("Does this situation qualify?", "eligibility in this situation", "الأهلية في هذه الحالة"),
    "quantity": ("Usual amount or range and unit?", "the applicable amount", "المقدار المطبّق"),
    "percentage": ("What percentage or proportion does the source require or specify?",
                   "the applicable percentage", "النسبة المطبّقة"),
    "procedure": ("Required action, form or route?",
                  "the procedure", "الإجراء المطلوب"),
    "duration": ("Processing time and unit?", "the duration", "المدة"),
    "excess": ("Excess conditions and approval?",
               "the conditions for exceeding the usual amount", "شروط تجاوز المقدار المعتاد"),
    "below": ("Conditions for a lower amount?",
              "the conditions for a lower amount", "شروط خفض المقدار"),
    "requirements": ("Requirements or prerequisites?", "the requirements", "الشروط المطلوبة"),
    "definition": ("What does the policy define or count as this?",
                   "the policy definition", "التعريف في السياسة"),
    "exceptions": ("What exceptions or limiting conditions does the source state for this rule?",
                   "the applicable exceptions", "الاستثناءات المطبّقة"),
    "documents": ("Which supporting documents must be provided, including equivalent evidence if specified?",
                  "the required supporting documents", "المستندات المطلوبة"),
    "refund_exclusions": ("Which fees are not refundable in this situation? Distinguish those fees from any refundable fees.",
                          "which fees are not refundable", "الرسوم غير القابلة للاسترداد"),
    "authority": ("Who approves?", "who approves the request", "الجهة المخوّلة بالموافقة"),
    "deadline": ("Applicable deadline?", "the deadline", "الموعد النهائي"),
    "window": ("What is the permitted application or registration window, including its timing and limitations?",
               "the applicable submission window", "الفترة المسموح فيها بالتقديم"),
    "timing": ("When does it take place?", "the timing", "التوقيت"),
    "tuition_refund": ("Does a tuition fee refund apply in this situation, with its scope and exceptions?",
                       "whether a tuition fee refund applies", "استحقاق استرداد الرسوم الدراسية"),
    "exam_entry": ("What is the exam entry cutoff and what happens after it?",
                   "the late-entry cutoff", "حد السماح بالدخول بعد بدء الاختبار"),
    "extra_time": ("Is additional time available in this situation?",
                    "whether additional time is allowed", "هل يُمنح وقت إضافي"),
    "refund": ("Does a refund apply in this situation, with its scope and exceptions?",
               "whether a refund applies", "استحقاق الاسترداد"),
    "penalty": ("What penalties or deductions apply in this situation?",
                "any applicable penalties", "الغرامات المطبّقة"),
    "place": ("Where can it be accessed?", "the location", "المكان"),
    "condition": ("How does this condition apply?",
                  "the stated condition", "الشرط المذكور"),
    "general": ("What does the request ask?", "this detail", "هذه المعلومة"),
}


def review_aspects(intent: str) -> dict[str, str]:
    """Turn the already minimized description into distinct review obligations.

    The original descriptor preserves topic, scope, actors, units and order.
    Only fixed objective text is emitted here. The labels come from the same
    facets used to build the disclosure-safe description above.
    """
    frames = intent.split(" | ") if isinstance(intent, str) else []
    facets = {label for label, _ in _FACETS if any(label in frame for frame in frames)}
    above = "Above normal." in facets or any("overload." in frame for frame in frames)
    percentage = "Percentage." in facets
    quantity = bool(facets & {"Quantity.", "Minimum.", "Maximum."})
    procedure = "Procedure." in facets
    duration = "Processing time." in facets
    keys = ["window"] if "Application window." in frames else []
    if "exam lateness" in frames:
        keys.append("exam_entry")
    if "Additional time." in facets:
        keys.append("extra_time")
    explicit_permission = any("Permission." in frame and not any(
        label in frame for label in ("Quantity.", "Minimum.", "Maximum.", "Percentage.", "Processing time.")
    ) for frame in frames)
    if "Permission." in facets and not above and not ({"exam_entry", "window"} & set(keys)) and (procedure or explicit_permission):
        keys.append("applies")
    if percentage:
        keys.append("percentage")
    elif quantity:
        keys.append("quantity")
    if procedure:
        keys.append("procedure")
    if duration:
        keys.append("duration")
    if above:
        keys.append("excess")
    if "Below." in facets:
        keys.append("below")
    if "Definition." in facets:
        keys.append("definition")
    if "Required documents." in facets:
        keys.append("documents")
    if "Exceptions." in facets:
        keys.append("exceptions")
    # A modal in a quantitative question ("what percentage do I need…")
    # qualifies that objective. A distinct requirements clause still survives.
    quantitative = ("Percentage.", "Quantity.", "Minimum.", "Maximum.", "Processing time.", "Required documents.")
    standalone_requirement = any("Requirement." in frame and not any(label in frame for label in quantitative)
                                 for frame in frames)
    if (standalone_requirement or "Duty." in facets) and not above:
        keys.append("requirements")
    for label, key in (("Authority.", "authority"), ("Deadline.", "deadline"),
                       ("Tuition refund.", "tuition_refund"), ("Refund.", "refund"),
                       ("Refund exclusions.", "refund_exclusions"), ("Penalty.", "penalty"),
                       ("Timing.", "timing"), ("Location.", "place")):
        if label in facets and not (key == "authority" and above
                                    or key in {"deadline", "timing"} and "window" in keys
                                    or key == "timing" and "deadline" in keys):
            keys.append(key)
    conditions = ("if ", "only if ", "except ", "before ", "after ", "without ", "not ")
    # The relation stays in the descriptor for review. In a compound request
    # keep a separate obligation when another task may depend on it.
    qualified_objective = len(keys) == 1 and keys[0] in {"refund_exclusions", "documents"}
    if not above and not qualified_objective and any(frame.startswith(conditions) and "terms[" in frame for frame in frames):
        keys.append("condition")
    keys = keys or ["general"]
    goals = [_REVIEW_NEEDS[key][0] for key in keys[:6]]
    if len(keys) > 6:
        goals[-1] = "Address " + ", ".join(_REVIEW_NEEDS[key][1] for key in keys[5:]) + "."
    return {f"a{index}": goal for index, goal in enumerate(goals, 1)}


def review_aspect_label(objective: str, language: str) -> str:
    """Safe, localized label for an unconfirmed answer aspect."""
    item = next((need for need in _REVIEW_NEEDS.values() if need[0] == objective), _REVIEW_NEEDS["general"])
    return item[2] if language == "ar" else item[1]
