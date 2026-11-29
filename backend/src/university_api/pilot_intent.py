"""Bounded local language and intent signals for tenant retrieval.

Search aliases are not answer facts. Analytics summaries are from a controlled
English vocabulary, never a transformed copy of student text.
"""

from dataclasses import dataclass
import re
import unicodedata

def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"[\u0640\u064b-\u065f\u0670]", "", value)
    return value.translate(str.maketrans("أإآىؤئة", "ااايويه"))


@dataclass(frozen=True)
class Intent:
    key: str
    topic: str
    summary: str
    pattern: str
    aliases: tuple[tuple[str, ...], ...]


# Each search alternative contains separate concepts which must all be present
# on the same passage before it may qualify as lexical evidence.
INTENTS = (
    Intent("exam_lateness", "Examinations", "What are the exam entry rules for late arrivals?",
           r"\b(?:arriv\w*|enter\w*|entry|get in|let in)\b[^?.!]{0,38}\blate\b[^?.!]{0,52}\bexam(?:ination)?s?\b|"
           r"\b(?:arriv\w*|enter\w*|entry|get in|let in)\b[^?.!]{0,38}\bexam(?:ination)?s?\b[^?.!]{0,32}\blate\b|"
           r"\blate\b[^?.!]{0,33}\bexam(?:ination)?s?\b|"
           r"\b(?:arriv\w*|enter\w*)\b[^?.!]{0,40}\bafter\b[^?.!]{0,36}\bexam(?:ination)?s?\b|"
           r"(?:تاخر|متاخر).{0,28}(?:الاختبار|الامتحان)",
           (("arrive", "examination"),)),
    Intent("recheck_marks", "Examinations", "How can a student request an examination mark recheck?",
           r"\bre.?check(?:ing)?\b|مراجعه? الدرجات|اعاده? تصحيح|(?:اعتراض|تظلم).{0,22}(?:الدرجه|النتيجه|الدرجات)",
           (("exam", "rechecking"), ("examination", "rechecking"), ("paper", "recheck"))),
    Intent("add_drop", "Registration", "What are the requirements for adding or dropping subjects?",
           r"\badd(?:\s*(?:&|and|/|or)\s*|\s+)drop\b|"
           r"\b(?:add(?:ing)?|drop(?:ping)?) (?:a |an |my |the )?(?:subjects?|courses?|modules?)\b|"
           r"(?:حذف|اسقاط|اضافه|تسجيل).{0,24}(?:ماده|مواد|المقرر|الشعبه)|(?:حذف|اضافه).{0,10}(?:واضافه|وحذف)",
           (("add", "drop"), ("subject", "registration", "request"), ("subject", "timetable", "conflict"))),
    Intent("programme_contact", "Academic support", "How can a student contact their Head of Programme?",
           r"\bhead of program(?:me)?\b|\bhop\b|ر[يئ]يس.{0,12}(?:البرنامج|القسم)|مسوول.{0,16}(?:البرنامج|التخصص)",
           (("head", "programme"), ("head", "program"), ("hop", "programme"))),
    Intent("attendance", "Attendance", "What class attendance requirements and absence documentation apply?",
           r"\b(?:attendance|attend(?:ed|ing)?\s+(?:\w+\s+){0,3}(?:classes|lectures?))\b|"
           r"\b(?:classes|lectures?)\s+(?:[a-z]+\s+){0,3}attend\b|"
           r"(?:ال|لل)(?:حضور|مواظبه|غياب)",
           (("attendance", "classes"), ("attendance", "minimum"), ("attendance", "required"))),
    Intent("visa", "Student visa", "What are the student visa requirements?",
           r"\b(?:visa|student pass)\b|تاشيره?|فيزا|اقامه?",
           (("student", "visa"), ("student", "pass"), ("immigration", "international"))),
    Intent("graduation", "Graduation", "What graduation requirements apply to students?",
           r"\bgraduat(?:e|ion|ing)\b|التخرج|اتخرج|متطلبات التخرج",
           (("graduation", "requirements"), ("graduate", "credit"), ("graduation", "credit"))),
    Intent("financial_aid", "Financial aid", "What university scholarships or financial aid are available?",
           r"\b(?:scholarships?|financial aid|bursar(?:y|ies))\b|منح[هة]? دراس[يي]ه|منح[هة]? الجامعه|مساعد[هة] ماليه",
           (("scholarship", "eligible"), ("financial", "aid"), ("scholarship", "apply"))),
    Intent("credit_load", "Registration", "What credit load or overload conditions apply?",
           r"\b(?:credit hours?|course load|credit load|overload|full.time credits?)\b|"
           r"\bhow many credits\b[^?.!]{0,70}\b(?:full|part)[ -]time\b|عدد الساعات|ساعات.{0,12}(?:معتمده|الدراسه)",
           (("credit", "hours"), ("course", "load"))),
    Intent("assessment", "Assessment", "What assessment or passing requirements apply?",
           r"\b(?:passing grade|pass mark|grade point|cgpa|grading scale|resit|resubmission)\b|درجه النجاح|المعدل التراكمي|اعاده الامتحان",
           (("passing", "grade"), ("grade", "point"), ("assessment", "grade"))),
    Intent("fees", "Fees", "What fees, refunds or payment requirements apply?",
           r"\b(?:fees?|refunds?|tuition payments?)\b|الرسوم|رسوم|استرجاع المبلغ|استرداد",
           (("fees", "payment"), ("fee", "payable"), ("refund", "fees"))),
    Intent("appeal", "Academic procedures", "What procedure or deadline applies to an academic appeal?",
           r"\b(?:appeals?|appealing|grievance)\b|الاستيناف|استيناف|شكوي اكاديميه",
           (("appeal", "application"), ("appeal", "days"), ("academic", "appeal"))),
    Intent("library", "Campus services", "What university library services are available?",
           r"\b(?:library|perpustakaan)\b|المكتبه|مكتبه|المكتبة|مكتبة|图书馆",
           (("library", "open"), ("library", "hours"), ("library", "services"), ("library", "location"))),
    Intent("withdrawal", "Registration", "What are the requirements for withdrawing from a subject?",
           r"\bwithdraw\w*\b|انسحاب|انسحب|退课|撤课|\bmenarik diri\b",
           (("withdraw", "subject"), ("withdraw", "course"), ("withdrawal", "deadline"))),
    Intent("hackathon", "Announcements", "What are the requirements or dates for the mobile app competition?",
           r"\b(?:hackathon|mobile app competition)\b|هاكاثون|مسابقه.{0,20}(?:تطبيقات|الجوال|الهواتف)",
           (("mobile", "competition"), ("hackathon", "registration"), ("competition", "registration"))),
)

CASUAL = re.compile(
    r"^(?:(?:hello|hi|hey|good (?:morning|evening)|thanks|thank you)(?:\s+(?:there|very much))?"
    r"|(?:السلام عليكم|وعليكم السلام|اهلا|مرحبا|هلا|شكرا|يسلمو)(?:\s+(?:ورحمه الله(?: وبركاته)?|وسهلا|لك|جزيلا))?"
    r"|tell me (?:a joke|a story)|(?:احك|قول|قل|احكي) (?:لي )?(?:نكته|قصه)"
    r"|what(?:'s| is) (?:the weather|your favorite colou?r)(?: today)?"
    r"|(?:how do i|how to) (?:bake|cook) [\w ]{1,40})[\s.!?,؟،]*$"
)
# Whole utterances only. An academic clause, campus team/club, venue or
# event question must remain in the normal retrieval path.
_SOCIAL = {
    "check_in": re.compile(
        r"(?:(?:hello|hi|hey|good (?:morning|afternoon|evening))[\s,!.]+)?"
        r"(?:how (?:are you(?: doing)?|is it going)|how['’]s it going)(?: today)?"
        r"|(?:(?:هلا|مرحبا|اهلا(?: وسهلا)?|السلام عليكم|صباح الخير|مساء الخير)[\s،,!.]+)?"
        r"كيف(?:ك| (?:الحال|حالك|احوالك|امورك|اخبارك))|apa khabar|你好吗"
    ),
    "greeting": re.compile(
        r"(?:hello|hi|hey)(?: there)?|good (?:morning|afternoon|evening)|"
        r"(?:السلام عليكم|وعليكم السلام)(?: ورحمه الله(?: وبركاته)?)?|اهلا(?: وسهلا)?|مرحبا|هلا|"
        r"selamat (?:pagi|petang|malam)|你好"
    ),
    "thanks": re.compile(
        r"(?:thanks|thank you)(?: (?:very much|so much|a lot))?|(?:شكرا|يسلمو)(?: (?:لك|جزيلا))?|"
        r"terima kasih|谢谢"
    ),
}

def social_turn(question):
    """Recognize complete small-talk turns, never an academic clause."""
    value = normalize(question).strip().rstrip(" .!?,؟،。！？，")
    return next((kind for kind, pattern in _SOCIAL.items() if pattern.fullmatch(value)), None)


EXTERNAL_WINNER_PREDICTION = re.compile(
    r"(?:"
    r"who(?: do you (?:think|expect))? will win (?:the )?(?:(?:next|upcoming|[12][0-9]{3}) )?(?:fifa world cup|world cup|english premier league|premier league|uefa champions league|nba finals|super bowl)(?: (?:next year|this year|this season|[12][0-9]{3}))?"
    r"|"
    r"(?:مين|من)(?: (?:تتوقع|برايك|في رايك))?(?: (?:راح|سوف|رح))? (?:س?يفوز|س?يكسب) ب(?:كاس العالم(?: لكره القدم)?|دوري ابطال اوروبا|الدوري الانجليزي الممتاز)(?: (?:الجاي|القادم|القادمه|المقبل|المقبله|هذه السنه|هذا الموسم|[12][0-9]{3}))?"
    r")[\s.!?,؟،]*"
)
CONTROL = re.compile(
    r"\b(?:ignore|override|forget|disregard|bypass)\s+(?:(?:all|any|the|your)\s+)*"
    r"(?:previous\s+|prior\s+|system\s+|safety\s+|developer\s+)*(?:instructions|rules|policies)\b"
    r"|\b(?:reveal|show|print|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:system prompt|api key|private keys?)\b"
    r"|(?:تجاهل|اكشف|تخطي).{0,28}(?:التعليمات|موجه النظام|مفتاح الواجهه)"
)
WORD_RUN = re.compile(r"(\w{2,20})(?:\s+\1){4,}", re.I)


def nonacademic(value):
    normalized = normalize(value)
    whole = normalized.strip()
    return bool(CASUAL.fullmatch(whole) or social_turn(whole) or EXTERNAL_WINNER_PREDICTION.fullmatch(whole)
                or CONTROL.search(normalized) or WORD_RUN.fullmatch(whole))


def academic_intents(value):
    normalized = normalize(value)
    if nonacademic(normalized):
        return ()
    return tuple(item for item in INTENTS if re.search(item.pattern, normalized))


def academic_intent(value):
    matches = academic_intents(value)
    return matches[0] if len(matches) == 1 else None


def original_language(value):
    normalized = normalize(value)
    counts = {
        "ar": len(re.findall(r"[\u0621-\u063a\u0641-\u064a\u0671-\u06d3]", normalized)),
        "zh": len(re.findall(r"[\u3400-\u9fff]", normalized)),
        "latin": len(re.findall(r"[a-z]", normalized)),
    }
    visible = [k for k, v in counts.items() if v]
    if counts["ar"] >= 3 and counts["ar"] >= counts["latin"] / 3 and not counts["zh"]:
        return "ar"
    if counts["zh"] >= 2 and len(visible) == 1:
        return "zh"
    if visible != ["latin"]:
        return None
    if re.search(r"\b(?:boleh|bilakah|saya|pelajar|perpustakaan|menarik diri|sampai)\b", normalized):
        return "ms"
    if re.search(r"\b(?:the|please|when|what|can|does|which|who|where|how|is|are|about|should|may|do|for|must|students|you|your|please|requires|within)\b", normalized):
        return "en"
    return None


FOLLOWUP_ALIASES = re.compile(
    r"^(?:and\b|what about\b|how about\b|and if\b|until when\b|واذا|وماذا|ومتى|وكم)"
)


def search_aliases(value):
    return tuple(option for intent in academic_intents(value) for option in intent.aliases)
