"""Select complete procedure blocks for questions about form-processing time."""

from collections import defaultdict
import re

from university_api.pilot_intent import academic_intents, normalize, search_aliases

_TIME_QUESTION = re.compile(
    r"\b(?:how long|how many (?:working |business )?days|processing time|days to process|"
    r"turnaround|take.{0,12}days)\b|(?:كم.{0,12}(?:ياخذ|يستغرق|تستغرق|مده|يوم)|المده)"
)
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
    if not aliases or not (_TIME_QUESTION.search(query) or eligibility):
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
