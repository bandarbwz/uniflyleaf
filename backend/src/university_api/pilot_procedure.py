"""Select complete procedure blocks for questions about form-processing time."""

from collections import defaultdict
import re

from university_api.pilot_intent import academic_intents, normalize, search_aliases

_TIME_QUESTION = re.compile(
    r"\b(?:how long|how many (?:working |business )?days|processing time|days to process|"
    r"turnaround|take.{0,12}days)\b|(?:كم.{0,12}(?:ياخذ|يستغرق|تستغرق|مده|يوم)|المده)"
)
# A student-facing deadline and an office response delay are different facts.
_ACADEMIC_START = (
    r"(?:the )?(?:(?:semester|academic term|term|session) (?:starts?|begins?|commences?)|"
    r"(?:start|beginning|commencement) of (?:the )?(?:semester|academic term|term|session))"
)
_WINDOW_START = re.compile(
    r"\b(?:(?:how long|how soon|how many (?:days|weeks)) (?:after|from|following)|"
    r"(?:when|what day|what date) (?:after|from|following)) " + _ACADEMIC_START + r"\b"
    r"|(?:كم|متي).{0,14}(?:بعد|من) (?:بدايه|بدء) (?:الفصل|الترم)"
)
_WINDOW_QUESTION = re.compile(
    r"\b(?:deadline|cutoff|by when|until when|last (?:day|date)|registration window|"
    r"how late|when can)\b|(?:الموعد النهايي|اخر موعد|متي اقدر)"
)
_TERM_IN_PROGRESS = re.compile(
    r"\b(?:during|within|in) (?:the )?(?:semester|academic term|term|session)\b"
)
_WINDOW_PERMISSION = re.compile(
    r"^(?:\s*can|\s*could|\s*may) (?:i|we|students)\b|"
    r"\b(?:is|are) [^?.!;]{1,75} (?:allowed|permitted)\b"
)
_WINDOW_QUALIFIER = re.compile(
    r"\b(?:if|unless|except|without|instead|before|after|and (?:what|who|how|where|do|is))\b|[;؛]"
)
_PROCESS_EXPLICIT = re.compile(
    r"\b(?:process(?:ed|ing)?|turnaround|decision|hear back|receive (?:a |the )?(?:response|reply))\b"
    r"|(?:المعالجه|معالجه|يردون|الرد|النتيجه)"
)
_WINDOW_FACT = re.compile(
    r"\b(?:within|until|no later than|through|by the end of|during)\b[^.!?;]{0,80}"
    r"\b(?:(?:week|day)s?|semester|registration period|add and drop period|academic term)\b"
)
_WINDOW_PROCESS = re.compile(r"\b(?:process(?:es|ing|ed)?|turnaround|respond(?:s|ing|ed)?|decision)\b")
_WINDOW_NUMBER = re.compile(
    r"\b(?:[0-9]{1,3}|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
    r"one|two|three|four|five|six|seven|eight|nine|ten)\b"
)


def registration_window(question):
    """Detect an academic window, independent of any particular university's dates."""
    query = normalize(question)
    intents = academic_intents(query)
    if not _WINDOW_START.search(query) and _PROCESS_EXPLICIT.search(query):
        return ()
    permission_window = (_WINDOW_PERMISSION.search(query) and _TERM_IN_PROGRESS.search(query)
                         and not _WINDOW_QUALIFIER.search(query) and len(intents) == 1
                         and len([part for part in re.split(r"[?؟]+", query) if part.strip()]) == 1)
    if not (_WINDOW_START.search(query) or _WINDOW_QUESTION.search(query) or permission_window or (
        re.match(r"\s*when\b", query) and any(t.key == "add_drop" for t in intents)
    )):
        return ()
    return tuple(option for t in intents if t.key == "add_drop" or (
        (_WINDOW_START.search(query) or permission_window)
        and t.key in {"withdrawal", "appeal", "financial_aid", "hackathon"}
    ) for option in t.aliases)


def canonical_application_window(query):
    if not registration_window(query):
        return query
    query = _WINDOW_START.sub(" deadline from academic term start ", query)
    return _TERM_IN_PROGRESS.sub(" term window ", query)


def window_evidence(chunks, aliases):
    """Find current passages that state an actual submission/registration window."""
    from university_api.pilot_disclosure_privacy import bound_passages_clear

    proved, calendar = [], []
    for item in chunks.values():
        if item.external_restricted is not False or not item.kind.startswith("managed_"):
            continue
        text = normalize(item.wording("en"))
        words = set(re.findall(r"[a-z]+", text))
        words |= {w[:-1] for w in words if len(w)>3 and w.endswith("s") and not w.endswith("ss")}
        if not any(set(alias) <= words for alias in aliases) or _WINDOW_PROCESS.search(text):
            continue
        if not _WINDOW_FACT.search(text) or not bound_passages_clear((item,), "en"):
            continue
        (proved if _WINDOW_NUMBER.search(text) else calendar).append(item)
    # Keep actual dated or numbered rules ahead of descriptions of where to find
    # them. A general referral cannot replace an available concrete rule.
    return tuple(proved[:4] + calendar[:max(0, 4-len(proved))])


_CLASH_QUESTION = re.compile(r"\b(?:clash|conflict|overlap|same time)\b|تعارض|يتداخل|بنفس الوقت|نفس التوقيت")
_CLASH_RULE = re.compile(r"\b(?:timetable|schedul\w*|class\w*|subjects?)\b.{0,50}\b(?:clash\w*|conflict\w*|overlap\w*)\b|"
                         r"\b(?:clash\w*|conflict\w*|overlap\w*)\b.{0,50}\b(?:timetable|schedul\w*|subjects?|class\w*)\b")
_DURATION = re.compile(r"\b(?:process\w*|turnaround|respond\w*|response|decision)\b[^.!?;]{0,80}\b(?:working |business )?"
                       r"(?:days?|hours?|weeks?)\b")
_FORM = re.compile(r"\b(?:submit|complete|use|file|send|obtain)\w*\b.{0,75}\b(?:form|application)\b")
_NAMED_FACULTY = re.compile(
    r"\bfaculty of ([a-z ]{2,70}?)(?=\s+(?:and|for|how|can|take|takes|need|needs|if|where|what|when|does)\b|[^a-z ]|$)"
)
# Controlled cross-language *search terms*. They grant no academic access.
_FACULTY_SEARCH = {"كليه تقنيه المعلومات": "faculty of information technology",
                   "كليه تكنولوجيا المعلومات": "faculty of information technology"}


def procedure_request(question):
    """A controlled search view. All policy facts still come from the current university corpus."""
    query = normalize(question)
    aliases = search_aliases(query)
    clash = bool(_CLASH_QUESTION.search(query))
    eligibility = (clash and re.match(r"^(?:can|could|may|am i allowed to|is it possible to|هل|اقدر|يمكنني)\b", query)
                   and any(intent.key == "add_drop" for intent in academic_intents(query)))
    if not aliases or (registration_window(query) and not _PROCESS_EXPLICIT.search(query)) or not (_TIME_QUESTION.search(query) or eligibility):
        return None
    faculty = next((english for name, english in _FACULTY_SEARCH.items() if name in query), None)
    named = _NAMED_FACULTY.search(query)
    if named:
        faculty = "faculty of " + named[1].strip()
    return aliases, clash, faculty


def procedure_evidence(chunks, request):
    """Find the procedure, timing and applicable qualifications on one authorized original page.

    Matching a navigation heading alone cannot establish the rule. Keep full paragraphs,
    including other allowed reasons when printed together; never slice list exceptions.
    """
    aliases, needs_clash, faculty = request
    pages = defaultdict(list)
    for item in chunks.values():
        if item.kind.startswith("managed_"):
            pages[(item.university_id, item.document_id, item.version, item.page)].append(item)
    found = {}
    for parts in pages.values():
        if any(item.full_manifest_position is None for item in parts):
            continue
        parts.sort(key=lambda item: item.full_manifest_position)
        positions = [item.full_manifest_position for item in parts]
        if positions != list(range(positions[0], positions[-1] + 1)):
            continue
        texts = [normalize(item.wording("en")) for item in parts]
        if faculty and not any(faculty in " ".join(text.split()) for text in (*texts, normalize(parts[0].title))):
            continue
        if not any(set(alias) <= set(re.findall(r"[a-z]+", text))
                   for alias in aliases for text in texts):
            continue
        timed = [i for i, text in enumerate(texts) if _DURATION.search(text)]
        starts = [i for i, text in enumerate(texts) if _FORM.search(text)]
        if not timed or not starts or (needs_clash and not any(_CLASH_RULE.search(text) for text in texts)):
            continue
        first = min(starts + timed)
        # Retain conditions before the action wherever the source starts with prose.
        # Discard only short introductory titles whose words are all capitalized
        # (apart from conjunctions) and which contain no conditional or numeric rule.
        first = next((i for i, item in enumerate(parts[:first])
                      if not _short_title(item.wording("en"), texts[first:])), first)
        found[parts[timed[0]].id] = tuple(parts[first:])
    return found


def _short_title(text, body):
    """A confirmed faculty label may repeat its acronym in the procedure below.

    Unknown headings (including cohorts, exceptions and standalone restrictions)
    remain evidence. Only discard a structural procedure title in this shape.
    """
    title = re.fullmatch(
        r"(?:Faculty|Department|School) of [A-Z][A-Za-z ]{2,65} \(([A-Z]{2,8})\)[ \t]*\n"
        r"(?:[A-Z][a-zA-Z]{1,14} )?([A-Z]{2,8}) "
        r"(?:(?:Add|Drop|Subject|Course|Registration|Appeal|Review|Application|Request|Form|and|or) ){1,8}"
        r"(?:Form|Request|Procedure|Process|Application)\.?", text,
    )
    return bool(title and title[1] == title[2] and any(
        re.search(rf"\b{title[1].lower()}\b", wording) for wording in body))
