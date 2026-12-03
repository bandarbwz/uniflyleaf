"""Local, tenant-bound Academic Catalog and deterministic source suggestions."""

from datetime import date
from difflib import SequenceMatcher
import os
import re
import unicodedata

from university_api.pilot_access import PilotError, uuid_value
from university_api.pilot_intent import academic_intents, normalize as normalize_question


ACADEMIC_ROUTES = re.compile(
    r"(?:academic-context|admin/academic(?:/(?:entries(?:/[^/]+)?|confirmed-context|extract|suggestions/[^/]+))?)"
)
MARKERS = re.compile(
    r"\b(Faculty|Programme|Program|Intake)[ \t]*:[ \t]*"
    r"([^.!?;\n]+?)(?=\s+(?:Faculty|Programme|Program|Intake)[ \t]*:|[.!?;\n]|$)",
    re.IGNORECASE,
)
FACULTY_HEADING = re.compile(r"(?m)^\s*(Faculty of\s+[\w &–-]{3,90})\s*$")
IMAGE_FACULTY_HEADING = re.compile(
    r"Faculty of [^\W\d_][^\W_]*(?:[ \t]+[&\w'’–-]+){1,13}(?:[ \t]+\([A-Z]{2,10}\))?",
    re.IGNORECASE,
)
IMAGE_PROGRAMME_HEADING = re.compile(
    r"(?:Bachelor|Master|Diploma|Doctor|Doctorate|Foundation) (?:of|in) "
    r"[^\W\d_][ &()+\w'’–-]{6,125}", re.IGNORECASE,
)
TITLE_ABBREVIATION = re.compile(r"[ \t]+\(([A-Z]{2,10})\)$")
TITLE_LIST_PREFIX = re.compile(r"^\d{1,2}[.)]?[ \t]+")
TITLE_PROSE = re.compile(
    r"^(?:(?:students?|applicants?|candidates?) (?:who|must|may|will|shall|are|should|can)\b"
    r"|(?:this|the) (?:programme|program|intake) (?:is|will|requires|shall)\b)", re.IGNORECASE,
)
SCOPE_NOUN = r"(?:programmes?|programs?|facult(?:y|ies)|departments?|intakes?|majors?|speciali[sz]ations?|cohorts?|degree)"
SCOPE_AR_STEM = r"(?:برنامج|تخصص|كليه|قسم|دفعه|مسار)"
SCOPE_NOUN_AR = rf"(?:(?:ال|لل)?{SCOPE_AR_STEM})"
CONTEXT_CUE = re.compile(
    rf"\b(?:my|our)\s+(?:(?:own|current|particular|specific|selected|chosen|respective|actual|primary"
    rf"|secondary|enrolled|degree|academic|study)\s+){{0,4}}{SCOPE_NOUN}\b|"
    rf"\bmy own degree\b|\b{SCOPE_NOUN}\s+(?:i|we)\s+(?:(?:am|are)\s+)?"
    rf"(?:study|studying|joined|enrolled|enrolling|attend)\b|"
    r"\b(?:program|fakulti|ambilan)\s+saya\b|\b[ولب]?(?:برنامجي|برنامجنا|تخصصي|تخصصنا|كليتي|كليتنا|"
    r"دفعتي|دفعتنا|قسمي|قسمنا|مساري|مسارنا)\b|"
    rf"\b{SCOPE_NOUN_AR}\s+(?:اللي|الي|الذي|التي)\s+(?:انا\s+)?"
    rf"(?:ادرس|ندرس|انتمي|انتميت|مسجل|مسجله|التحقت|انضممت)\b|"
    rf"\b{SCOPE_NOUN_AR}\s+(?:(?:المحدد|المعين|الحالي|الخاص)\s+)?(?:تبعي|تبعنا|بتاعي|"
    r"بتاعتي|متاعي|الخاص بي|الخاص بنا)\b|我的(?:专业|学院|入学批次)",
    re.IGNORECASE,
)
NAMED_OR_INDEXICAL_SCOPE = re.compile(
    rf"\b(?:for|under|within|in|to|about|by)\s+(?:(?:the|this|that|which|a particular|a specific|"
    rf"my|our)\s+)?(?:[a-z0-9]+\s+){{0,4}}{SCOPE_NOUN}\b|"
    rf"\b(?:for|in|under)\s+(?:a\s+|the\s+)?(?:bachelor|master|diploma|doctorate|foundation)\s+(?:in|of)\b|"
    rf"\b(?:في|ضمن|حسب|لطلبه|للطلبه|للطلاب|لطلاب|لطالبات|للطالبات|عن|مع)\s*{SCOPE_NOUN_AR}\b|"
    rf"\b(?:ل|لل){SCOPE_AR_STEM}\b",
    re.IGNORECASE,
)
SCOPED_POLICY_DETAIL = re.compile(
    r"\b(?:requirements?|checklist|eligib\w*|steps?|rules?|polic\w*|deadline\w*|fees?|schedule|"
    r"procedur\w*|registr\w*|enrol\w*|prerequisite\w*|forms?|documents?|does it apply|"
    r"add drop|study load|credits?|approval|assess\w*|transfer\w*)\b|"
    r"(?:متطلبات|اشتراطات|شروط|اهليه|خطوات|اجراء|الموعد|موعد|مواعيد|السياسه|الرسوم|"
    r"تسجيل|التسجيل|حذف|اضافه|الانضمام|الالتحاق|النموذج|نموذج|المستندات|تنطبق)",
    re.IGNORECASE,
)
GENERAL_DENOMINATOR = re.compile(
    rf"\b(?:university wide|whole university|campus wide|institution wide|university in general)\b|"
    rf"\b(?:all|every|each|any|across)\s+(?:the\s+)?{SCOPE_NOUN}\b|"
    rf"\b(?:regardless of|irrespective of|common to)\s+(?:(?:the|your|their)\s+)?{SCOPE_NOUN}\b|"
    r"(?:لكل|لجميع|جميع|كل|عبر|بغض النظر عن)\s*(?:ال)?(?:برامج|برنامج|تخصصات|تخصص|كليات|"
    r"كليه|اقسام|قسم|دفعات|دفعه)|(?:على مستوى|في عموم)\s*الجامعه",
    re.IGNORECASE,
)


# These cues only decide whether to ask for clarification. They never identify
# an enrolled programme, change a profile, or authorize a scoped source.
PROGRAMME_OFFICE = re.compile(
    r"\bhead of (?:the )?program(?:me)?\b|\bhop\b|"
    r"ر[يئ]يس.{0,14}(?:البرنامج|القسم|التخصص|برنامجي|تخصصي)|"
    r"مس[وؤ]ول.{0,14}(?:البرنامج|القسم|التخصص|برنامجي|تخصصي)|"
    r"\bketua program\b|专业负责人|院系负责人"
)
PROGRAMME_CONTACT = re.compile(
    r"\b(?:who|whose|which|where|contact|email|phone|call|reach|listing|entry)\b|"
    r"(?:مين|من هو|من هي|وين|اين|اي |اتواصل|تواصل|اتصل|اتوجه)|"
    r"\b(?:siapa|hubungi|mana)\b|(?:谁|哪位|联系|邮箱|电话)"
)
PROGRAMME_GENERAL = re.compile(
    r"\b(?:stand for|definition(?: of)?|meaning of|meaning|role of|duties of)\b|"
    r"\b(?:university wide|whole university|all programmes)\b|"
    r"(?:ما معني|ايش معني|وش معني|اختصار|تعريف|دور رئيس|دليل عام)|"
    r"\b(?:maksud|definisi|peranan)\b|(?:是什么|什么意思|职责)"
)


AMBIGUOUS_PROGRAMME = {
    "en": ("Which of your confirmed programmes does this question concern? "
           "I cannot select a programme for this conversation yet, so I won't assume one."),
    "ar": ("عن أيٍّ من برامجك المؤكدة تسأل؟ لا يمكنني اختيار برنامج لهذه المحادثة بعد، "
           "لذلك لن أفترض برنامجًا نيابةً عنك."),
    "ms": ("Soalan ini berkaitan dengan program anda yang mana? Saya belum boleh memilih program "
           "untuk perbualan ini, jadi saya tidak akan menganggap mana-mana program."),
    "zh": ("这个问题涉及你已经确认的哪个专业？目前无法为本次对话选择专业，因此我不会替你假定。"),
}


def needs_programme_context(question):
    """Detect an explicit scope request or a personalized programme-office lookup."""
    normalized = " ".join(re.findall(r"[^\W_]+", normalize_question(question)))
    if CONTEXT_CUE.search(normalized):
        return True
    if GENERAL_DENOMINATOR.search(normalized) or PROGRAMME_GENERAL.search(normalized):
        return False
    return bool(
        PROGRAMME_OFFICE.search(normalized) and PROGRAMME_CONTACT.search(normalized)
        or SCOPED_POLICY_DETAIL.search(normalized) and NAMED_OR_INDEXICAL_SCOPE.search(normalized)
    )


def error(status, code, message):
    return PilotError(status, code, message)


def invalid(message="Check the academic fields and dates."):
    return error(400, "invalid_input", message)


def safe_string(value, maximum, *, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or "\0" in value or len(value.strip()) > maximum:
        raise invalid()
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise invalid() from None
    value = value.strip()
    if not optional and not value:
        raise invalid()
    return value or None


def dated(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise invalid()
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise invalid() from None


def normalized(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def academic_fields(body):
    if not isinstance(body, dict) or set(body) != {
        "kind", "name", "code", "aliases", "status", "parent_id", "starts_on", "ends_on"
    }:
        raise invalid()
    if (body["kind"] not in ("faculty", "programme", "intake") or body["status"] not in ("active", "inactive", "archived")
            or not isinstance(body["aliases"], list) or len(body["aliases"]) > 16):
        raise invalid()
    return {
        "kind": body["kind"], "status": body["status"], "name": safe_string(body["name"], 160),
        "code": safe_string(body["code"], 40, optional=True),
        "aliases": [safe_string(alias, 160) for alias in body["aliases"]],
        "parent_id": uuid_value(body["parent_id"]) if body["parent_id"] else None,
        "starts_on": dated(body["starts_on"]), "ends_on": dated(body["ends_on"]),
    }


def positive(value):
    if type(value) is not int or not 1 <= value <= 2147483647:
        raise invalid()
    return value


def printed_title(display):
    abbreviation = TITLE_ABBREVIATION.search(display)
    if not abbreviation:
        return display
    name = display[:abbreviation.start()]
    words = normalized(name).split()
    initials = {"".join(word[0] for word in words).upper(),
                "".join(word[0] for word in words if word not in ("of", "in", "the", "and")).upper()}
    if abbreviation.group(1) in initials:
        return name
    return display


def reviewed_image_headings(text):
    """Conservative complete printed headings only; never infer relationships from names."""
    headings = []
    for line in text.splitlines(keepends=True):
        display = TITLE_LIST_PREFIX.sub("", line.strip())
        if len(display) > 300 or re.search(r"\d{4}|@|https?://", display):
            continue
        if IMAGE_FACULTY_HEADING.fullmatch(display):
            headings.append(("faculty", printed_title(display), display))
            continue
        titles = re.split(r"[ \t]+/[ \t]+", display)
        if len(titles) <= 2 and all(IMAGE_PROGRAMME_HEADING.fullmatch(title) for title in titles):
            # A slash only marks separate printed programme titles. No alias is inferred.
            headings.extend(("programme", printed_title(title), title) for title in titles)
    return headings


def academic_candidates(detail):
    """Recognize explicit labels and verified printed headings. No AI/provider."""
    sources = detail["pages"] or [{"page": None, "text": detail["body"]}]
    result = []
    unique = set()
    for page in sources:
        hints = {}
        matches = [(match.start(), match.group(1).lower(), match.group(2), match.group(0), False)
                   for match in MARKERS.finditer(page["text"])]
        matches += [(match.start(), "faculty", match.group(1), match.group(0), False)
                    for match in FACULTY_HEADING.finditer(page["text"])]
        printed_faculty = None
        if (detail.get("kind") == "image" and detail.get("status") == "published"
                and detail.get("extraction") == "extracted" and page.get("method") == "administrator_verified"):
            headings = reviewed_image_headings(page["text"])
            faculty = {normalized(name): name for kind, name, _ in headings if kind == "faculty"}
            # Include explicit labels when deciding if the same image is ambiguous.
            faculty.update({normalized(name): name for _, kind, name, _, _ in matches if kind == "faculty"})
            printed_faculty = next(iter(faculty.values())) if len(faculty) == 1 else None
            matches.extend((len(page["text"])+offset, kind, name, evidence, True)
                           for offset, (kind, name, evidence) in enumerate(headings))
        for _, kind, name, evidence, printed in sorted(matches):
            kind = "programme" if kind == "program" else kind
            name = " ".join(name.split()).strip(" :–-")
            key = kind, normalized(name), page["page"]
            if (not 2 <= len(name) <= 140 or key in unique or not key[1]
                    or not name[0].isalpha() or ":" in name or TITLE_PROSE.match(name)):
                continue
            parent = "faculty" if kind == "programme" else "programme" if kind == "intake" else None
            result.append({"kind": kind, "name": name,
                           "proposed_parent": printed_faculty if printed and kind == "programme" else hints.get(parent),
                           "supporting_text": " ".join(evidence.split())[:400], "page": page["page"]})
            unique.add(key)
            hints[kind] = name
            if len(result) == 81:
                raise invalid("Too many labeled candidates. Use a smaller source for extraction.")
    return result


def catalogue(store):
    payload = store.rpc("pilot_academic_catalog", store.university)
    payload["sources"] = []
    if payload["can_extract"]:
        from university_api.pilot_knowledge import catalogue_response

        payload["sources"] = [
            {key: row[key] for key in ("id", "version", "title", "kind", "status")}
            for row in catalogue_response(store)["sources"] if "version" in row
        ]
    return payload


def similar_rows(store, fields, entity):
    entries = store.rpc("pilot_academic_catalog", store.university)["entries"]
    target = normalized(fields["name"])
    return [{"id": entry["id"], "name": entry["name"], "status": entry["status"]}
            for entry in entries if entry["id"] != entity and entry["kind"] == fields["kind"]
            and any(SequenceMatcher(None, target, normalized(name)).ratio() >= .82
                    for name in [entry["name"], *entry["aliases"]])][:10]


def profile_fields(body):
    if not isinstance(body, dict) or set(body) != {"student", "programme", "intake", "additional", "confirmed"}:
        raise invalid()
    if body["confirmed"] is not True or not isinstance(body["additional"], list) or len(body["additional"]) > 9:
        raise invalid("Confirm the academic context with one primary programme and intake.")
    additional = []
    for entry in body["additional"]:
        if not isinstance(entry, dict) or set(entry) != {"programme", "intake"}:
            raise invalid()
        additional.append({key: uuid_value(value) for key, value in entry.items()})
    return {"p_user": uuid_value(body["student"]), "p_primary": uuid_value(body["programme"]),
            "p_intake": uuid_value(body["intake"]), "p_additional": additional}


def handle_academic(handler, store, path, read_body):
    if path == "academic-context" and handler.command == "GET":
        return handler.send_json(200, store.rpc("pilot_academic_context", store.university))
    if handler.command == "GET" and path == "admin/academic":
        store.require_admin(store.university)
        return handler.send_json(200, catalogue(store))
    if handler.command != "POST" or not path.startswith("admin/academic/"):
        raise error(404, "knowledge_unavailable", "This academic route is unavailable.")
    store.require_admin(store.university)
    tail = path.split("/")[2:]
    body = read_body(handler)
    if tail[0] == "entries":
        entity = uuid_value(tail[1]) if len(tail) == 2 else None
        if set(body) != ({"fields", "revision"} if entity else {"fields"}):
            raise invalid()
        fields = academic_fields(body["fields"])
        response = store.rpc("pilot_academic_save", store.university, p_id=entity,
                             p_revision=positive(body["revision"]) if entity else None, p_fields=fields)
        response["similar"] = similar_rows(store, fields, response["entry"]["id"])
        return handler.send_json(200 if entity else 201, response)
    if tail[0] == "confirmed-context":
        return handler.send_json(200, store.rpc("pilot_academic_confirm", store.university, **profile_fields(body)))
    if tail[0] == "extract":
        access = store.rpc("pilot_academic_catalog", store.university)
        if not access["can_extract"]:
            raise error(403, "forbidden", "Extraction requires catalogue management and Knowledge Base access.")
        if set(body) != {"document_id", "version"}:
            raise invalid()
        worker = os.getenv("PILOT_KNOWLEDGE_UPLOAD_SECRET", "")
        if not 24 <= len(worker) <= 128:
            raise error(503, "unavailable", "Local academic extraction is unavailable.")
        from university_api.pilot_knowledge import registered_detail

        document, version = uuid_value(body["document_id"]), positive(body["version"])
        detail = registered_detail(store, document, version)
        return handler.send_json(200, store.rpc("pilot_academic_extract", store.university, p_document=document,
            p_version=version, p_worker=worker, p_items=academic_candidates(detail)))
    if tail[0] == "suggestions" and len(tail) == 2:
        action = body.get("action")
        if action not in ("approve", "edit", "reject") or set(body) != (
            {"action", "fields"} if action in ("approve","edit") else {"action"}
        ):
            raise invalid()
        return handler.send_json(200, store.rpc("pilot_academic_review_suggestion", store.university,
            p_id=uuid_value(tail[1]), p_action=action, p_fields=academic_fields(body["fields"]) if action in ("approve","edit") else None))
    raise error(404, "knowledge_unavailable", "This academic route is unavailable.")


def overlaps(left, right, parents):
    if not left or not right:
        return True

    def ancestry(entry):
        result = {entry}
        parent = parents.get(entry)
        while parent is not None and parent not in result:
            result.add(parent)
            parent = parents.get(parent)
        return result

    return any(entry in ancestry(other) or other in ancestry(entry) for entry in left for other in right)

# A short utterance may resolve a pending conversational question. These
# expressions route the turn only. A matched word has no authorization value.
_AUDIENCE_REPLY_EN = re.compile(
    r"(?:(?:yes|actually|i mean|well|thanks|to clarify|i think|i believe)\s+)*(?:(?:i am|i m|im|as|i registered as|i am registered as|"
    r"my status is|my profile says|it says)\s+)?(?:an? |the )?(?:local|international|domestic|overseas)"
    r"(?: (?:university |full time |part time )?student)?(?: (?:here|at this university|in my profile|by the way))?"
    r"(?: (?:please continue|does that help|what about my question|what s next|can you check(?: again)?))?"
)
_AUDIENCE_REPLY_AR = re.compile(
    r"(?:(?:نعم|اي|ايوه|اقصد|فعلا|تمام|بس|انا|مسجل|مسجله|ك|كطالب|كطالبه|طالب|طالبه|من|الطلاب|الطلبه)\s*)*"
    r"(?:محلي(?:ه|ين|ون)?|دولي(?:ه|ين|ون)?|وافد(?:ه|ين)?|اجنبي(?:ه)?|international|local)"
    r"(?:\s+(?:student|في الجامعه|حسب ملفي|حسب تسجيلي|تقدر تكمل|ممكن تكمل|كمل|وش المطلوب))?"
)
_UPDATE_REPLY = re.compile(
    r"(?:(?:ok|okay|yes|thanks) )?(?:please )?(?:continue|go ahead|try again|check (?:my profile|again)|"
    r"resume(?: my question)?|(?:i(?: ve| have)? |we )?(?:just |already )?(?:confirmed|updated|fixed|verified)"
    r"(?: (?:it|my (?:student |academic )?(?:profile|status|programme|program|intake)))?|"
    r"my (?:student |academic )?(?:profile|status) (?:has been|is|was) (?:updated|confirmed|verified)|"
    r"(?:i (?:don t|do not) know|not sure|i m not sure|how (?:do|can) i (?:check|confirm|update|verify)(?: it| my profile)?|"
    r"what do you mean|where (?:do|can) i check(?: my (?:profile|status))?|"
    r"who (?:can confirm (?:it|my status)|should i contact)))"
    r"|(?:(?:تمام|طيب|نعم) )?(?:كمل|كملي|متابعه|تابع|جرب مره ثانيه|تحقق مره ثانيه|"
    r"(?:تم (?:تحديث|تاكيد)|(?:انا )?(?:حدثت|اكدت))(?: (?:الملف|ملفي|بياناتي|حالتي|الملف الاكاديمي))?|"
    r"ما (?:ادري|اعرف)|ماني متاكد|مو متاكد|وش تقصد|ما المقصود|كيف (?:اتحقق|اتاكد|احدث ملفي)|"
    r"مين (?:يقدر ياكد|اتواصل معه))"
)


def clarification_reply(text, reason):
    normalized = " ".join(re.findall(r"[^\W_]+", normalize_question(text)))
    normalized = normalized.removesuffix(" please")
    if _UPDATE_REPLY.fullmatch(normalized):
        return True
    return reason in ("student_audience", "audience_confirmation") and bool(
        _AUDIENCE_REPLY_EN.fullmatch(normalized) or _AUDIENCE_REPLY_AR.fullmatch(normalized)
    )


AUDIENCE_MESSAGES = {
    "student_audience": {
        "en": "Are you registered as a local or international student?",
        "ar": "هل أنت مسجّل في الجامعة كطالب محلي أم دولي؟",
        "ms": "Adakah anda berdaftar sebagai pelajar tempatan atau antarabangsa?",
        "zh": "你在学校登记的是本地学生还是国际学生？",
    },
    "audience_confirmation": {
        "en": "Your student profile still needs confirmation. Please ask your university administrator to confirm your status, then reply here to continue.",
        "ar": "فئة الطالب غير مؤكدة في ملفك الجامعي. اطلب من إدارة الجامعة تأكيدها، ثم اكتب «متابعة» هنا لأكمل إجابتك.",
        "ms": "Status pelajar anda belum disahkan. Minta pentadbir universiti mengesahkannya, kemudian sambung di sini.",
        "zh": "你的学生身份尚未确认。请联系学校管理员核实，再回到这里继续。",
    },
}


def audience_policy_topics(question):
    """Trusted, non-identifying subject keys for the worker-only routing hint."""
    keys = {intent.key for intent in academic_intents(question)}
    if "library" in keys:
        keys.remove("library")
        query = normalize_question(question)
        if re.search(r"hours|open|clos|تفتح|تغلق|دوام|ساعات عمل", query):
            keys.add("library_hours")
        if re.search(r"borrow|renew|overdue|loan|اعار|استعار|تجديد", query):
            keys.add("library_borrow")
    return sorted(keys)
