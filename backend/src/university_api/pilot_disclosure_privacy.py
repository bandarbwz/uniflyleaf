"""Local, conservative content screen for separately authorized provider disclosure.

No egress, provider, model download, process, logging or excerpt retention is
performed here. This is a narrow disclosure screen, not a PII anonymizer.
Words/markers are general public procedure vocabulary, never source IDs or
acceptance-case maps. A false result means the text must stay local.
"""

from functools import lru_cache
from hashlib import sha256
from datetime import date
from pathlib import Path
import gzip
import re
import unicodedata


SAFE_BATCH = 6
MAX_PASSAGE = 2400
MAX_DOCUMENT_CHUNKS = 4096
MAX_DOCUMENT_TEXT = 8 * 1024 * 1024

_CONTACT = re.compile(
    r"@|https?\s*:|ftp\s*:|\bwww[.\s]|(?<![\w.])[\w-]{2,}\.(?:com|net|org|edu|gov|my|io|ac|co)(?!\w)|"
    r"\b(?:email|mail|telephone|tel|mobile|cell(?:phone)?|whats\s*app|fax)\s*(?:address|number|no\.?)?\s*[:=]\s*\S|"
    r"\b\w[\w.-]{1,}\s+(?:at|\[at\]|\(at\))\s+[\w.-]{2,}\s+(?:dot|\[dot\]|\(dot\))\s+\w{2,}\b|"
    r"\b(?:suite|unit|apt|apartment)\s+\d{1,6}\s*[,;/]?\s*\d{1,6}\b|"
    r"\b\d{1,6}(?:\s+[a-z][a-z'-]*){1,5}\s+(?:street|st\.|road|rd\.|lane|avenue|ave\.|drive|boulevard|jalan)\b|"
    r"\b(?:jalan|lorong)\s+[a-z][a-z'-]*(?:\s+[a-z][a-z'-]*){0,3}\s+\d{1,6}\b",
    re.IGNORECASE,
)
_NUMERIC = re.compile(r"(?<!\w)\+?\d(?:[\d \t()./\-–]*\d)?(?!\w)")
_OPAQUE = re.compile(r"\b(?=[A-Za-z0-9_-]{4,}\b)(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*[0-9]{2})[A-Za-z0-9_-]+\b")
_SECRETS = re.compile(
    r"\b(?:passw(?:ord|d)|passphrase|api\s*[-_]?\s*key|private\s+key|secret\s+key|access\s+token|refresh\s+token|"
    r"auth(?:orization)?\s+token|(?:bearer|basic)\s+[a-z0-9+/_.=-]{5,}|session(?:\s+|[_-])(?:id|token)|"
    r"recovery\s+code|login\s+credentials|pin\s*[:=]|(?:sk|pk|ghp|gho|eyj)[-_][a-z0-9_-]{8,})\b|"
    r"-----begin [a-z ]*private key-----|(?:كلمه المرور|رمز التحقق|مفتاح خاص|مفتاح الواجهه)", re.IGNORECASE)
# Runs against entire documents. Do not treat a named statute, an appeal or the
# ordinary word 'student' as grounds for withholding a general public handbook.
_DOCUMENT = re.compile(
    r"\b(?:strictly\s+confidential|private\s+and\s+confidential|not\s+for\s+(?:release|external\s+distribution)|"
    r"internal\s+use\s+only|staff\s+only\b|restricted\s+circulation|non[- ]public\s+document|"
    r"(?:student|employee|staff|personnel)\s+(?:roster|register\s+of\s+names|directory\s+of\s+contacts|contact\s+list)|"
    r"(?:individual|incident|disciplinary|medical|counsel[l]?ing|payroll)\s+(?:record|records|report|case|notes)|"
    r"(?:named|identified)\s+(?:student|employee)\s+(?:records?|case)|contact\s+(?:directory|roster|sheet))\b|"
    r"(?:سري للغاية|للاستخدام الداخلي فقط|ممنوع التوزيع|قائمه ارقام الطلاب|سجلات الطلبه الشخصيه)",
    re.IGNORECASE,
)
_PERSON_RECORD = re.compile(
    r"\b(?:student|staff|employee|personnel|national)\s*(?:\(?(?:id|number|no\.)\)?|identifier)\s*[#:=]\s*[^\W_]\w*|"
    r"\b(?:passport|identity\s+card|mykad|identification|account|routing|tax|hospital)\s*(?:id|number|no\.?)\s*[#:=]\s*[^\W_]\w*|"
    r"\b(?:full\s+name|first\s+name|last\s+name|given\s+name|surname|student\s+name|staff\s+name|guardian\s+name|legal\s+name|date\s+of\s+birth|dob|"
    r"home\s+address|bank\s+account|signature|emergency\s+contact)\s*[:=]\s*(?![_\-–.—]+(?:\s|$))\w+|"
    r"(?:اسم الطالب|اسم الموظف|رقم الهويه|رقم الجواز|رقم الطالب|تاريخ الميلاد|رقم الهاتف)\s*[:=：]\s*\w+",
    re.IGNORECASE,
)
_DOCUMENT_SECRET = re.compile(
    r"\b(?:password|passwd|api[-_ ]?key|access[-_ ]?token|secret[-_ ]?key)\s*[:=]\s*"
    r"(?=[a-z0-9_+/-]{7,})(?=[a-z0-9_+/-]*\d)[a-z0-9_+/-]+|"
    r"-----begin [a-z ]*private key-----|\b(?:sk|ghp|gho)[-_][a-z0-9_-]{8,}", re.IGNORECASE)
_DOCUMENT_HEADER = re.compile(
    r"(?im)^\s*(?:confidential|private|restricted|internal|سري|خاص)\s*(?:document|records?|report|memo)?\s*(?=$|[:—])|"
    r"(?im:^\s*(?:strictly\s+confidential|private\s+and\s+confidential|internal\s+use\s+only|"
    r"not\s+for\s+(?:release|external\s+distribution))\s*(?=$|[:—]))")
_DOCUMENT_RECORD_TITLE = re.compile(
    r"\b(?:student|staff|employee|personnel|individual|patient)\s+(?:[a-z]+\s+){0,2}(?:records?|roster|register|listing)\b|"
    r"\b(?:case\s+report|names\s+and\s+contact|roster|contact\s+directory|payroll\s+register)\b", re.IGNORECASE)
_SPELLED_NUMBERS = re.compile(r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine)(?:[ \t,.-]+(?:zero|one|two|three|four|five|six|seven|eight|nine)\b){4,}")
_CONTACT_TITLE = re.compile(r"\b(?:contact(?:s|\s+details|\s+information)|staff\s+directory|department\s+directory|phone\s+list)\b|"
                            r"(?:دليل الاتصال|ارقام التواصل|معلومات الاتصال)", re.IGNORECASE)
_ROLE_ROSTER = re.compile(r"\b(?:head\s+of\s+(?:the\s+)?program(?:me)?|hop|(?:academic|programme)\s+adviser|supervisor)\b", re.IGNORECASE)
_SENSITIVE_TOPIC = re.compile(r"\b(?:confidential|personal\s+(?:data|records?|information|contact)|individual\s+grade|"
                              r"disciplinary\s+(?:case|hearing|records?|decision)|(?:medical|health|biometric|genetic)\s+"
                              r"(?:records?|history|data|information)|(?:appointed|signed|prepared|authori[sz]ed|confirmed)\s+by)\b|"
                              r"(?:بيانات شخصيه|رقم الهويه|سجل طبي|المعلومات السريه)", re.IGNORECASE)
_IDENTIFICATION = re.compile(
    r"\b(?:my name is|i am called|students? named|staff named|employees? named|identifies as|name\s*:\s*[^\W_])|"
    r"(?:اسمي |يدعى |اسم الطالب|اسم الموظف)", re.IGNORECASE)
_AMBIGUOUS_SUBJECT = re.compile(
    r"^(?:may|june|april|mark|grant|will|bill)\s+(?:must|will|may|can|is|was|should|submitted)\b", re.IGNORECASE)
_HONORIFIC = re.compile(r"(?<!\w)(?:mr|mrs|ms|miss|dr|prof|professor|sir|madam|dato|datuk|puan|encik)\.?\s+\S|"
                        r"(?:الدكتور|الدكتوره|الاستاذ|الاستاذه|السيد|السيده|(?<!\w)د\.)\s*\S", re.IGNORECASE)
_MIXED = re.compile(r"[^\x00-\x7f’‘“”‚‛–—−…•°≤≥±×÷£€¥%©™٠-٩۰-۹\s\u0621-\u063a\u0641-\u064a\u064b-\u065f\u0670\u06cc\u060c\u061b\u061f]")
_ARABIC = re.compile(r"[\u0621-\u063a\u0641-\u064a\u06cc]")
_ENGLISH_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")
_ALLOWED_SINGLE_LETTERS = set("abcdefghiprstuxy") # Grades, named forms and variables in public policy.
_ALLOWED_ACRONYMS = {"AI", "CGPA", "GPA", "ICT", "IT", "FAQ", "RM", "MYR", "USB", "PDF", "STPM", "SOP", "URL", "IPT", "IPTA", "IPTS", "FOIT", "HOP", "UTC", "MYT", "CIE", "MOHE"}
# Positive public-procedure vocabulary intentionally narrows the detector's
# supported domain. Unexpected proper nouns and foreign-language snippets stay
# local even when none of the negative patterns alone fire.
_EN_WORDS = set('''
a an the this that these those i we you they he she it their our your yours his her its us them me my own themselves
is am are be was were being been were has have had having does do did done doing can could must may might would should shall will
no nor not any all every some few many another other others more most less least only one two three four five six seven eight nine ten eleven twelve
thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand
zero first second third fourth fifth sixth seventh eighth ninth tenth for from to of by on off in out at with without within after before until
through throughout under over above below between during while if then and or but however as than because per across around about once
again also respectively instead together same otherwise please how what when where which who whose whether both each either neither
normally generally usually currently officially directly immediately separately equally jointly additionally solely
form forms page pages section sections chapter chapters clause clauses table tables diagram diagrams appendix appendices title
heading headings contents summary guide guidance guideline guidelines handbook handbooks policy policies rule rules requirement requirements
terms conditions exception exceptions procedure procedures process processes step steps information notice notification notices instruction instructions
example examples standard standards prescribed applicable respective listed following relevant required recommended accepted approved
allowed permitted eligible enrolled registered affected submitted completed confirmed certified current official academic published public original
former prior previous later new revised final valid available accessible known different respective separate original general specific common
institution institutions university universities campus campuses college colleges school schools faculty faculties department departments programme programmes
program programs degree degrees diploma diplomas undergraduate undergraduates graduate graduates postgraduate postgraduates bachelor master
education educational learning teaching course courses subject subjects module modules class classes tutorial tutorials practical practicals
lecture lectures lecturer lecturers tutor tutors lab labs laboratory laboratories exam exams examination examinations paper papers test tests
assessment assessments schedule schedules timetable timetables calendar calendars session sessions semester semesters term terms intake intakes
student students learner learners applicant applicants attendee attendees participant participants registration enroll enrol enter member members
faculty advisor adviser office offices unit units board boards committee committees registrar registry counter desk service services desk
coordinator coordinators director directors head heads support administration administrative management programme registration eligibility available
attendance absence absences attended attendance present presence full part whole international local domestic overseas resident residency
financial amount amounts payment payments paid pay fees fee tuition charges charge costs cost ringgit receipt receipts bank credit credits
creditable bill billing deadline deadlines due day days week weeks month months year years working business weekday weekdays hour hours
minute minutes date dates morning afternoon evening semester annual annually daily weekly monthly yearly lifetime
term year window period periods duration durations leave holidays holiday subject academic study studies studying classes officially
processes processing processed apply application applications applicant applicants applying applied submit submits submission submissions submitted
upload uploaded edit edited revision revise revised request requests requested require requires requiring fulfill fulfil complete completed
completion initiate initiated use used using choose chosen select selected collect collection collected obtain obtained provide provided
provided return returned review reviewable reviewed confirm confirmation accept accepted acknowledge acknowledged reject rejected rejection
allow allowed allowability withdraw withdrawn withdrawal register registered enrolling enrolment enrollment registering enrol enroll registration
change changed changes add drop dropping adding remove removed deletion amend amended replace replaced update updated avoid may
requesting reconsider reconsideration appeal appeals appealing confirm confirmatory correction corrections correct correcting amendment amendments rectify rectification recheck rechecking rechecked resit retake repeat
resubmission resubmit deferred defer exemption waive waived waiver discount reimburse reimbursement refund refundable refunded
payment assessment assessed applicant approved awarded award awards graduation graduating convocation certificate certificates transcript transcripts
certificate result results grade grades score scores mark marks marking scheme schemes pass passing passed fail failing failed
minimum maximum limit limited totals total average weighted cumulative unit units percentage percent threshold thresholds point points amounts
achieve achieved maintain maintained calculate computed calculation evaluation evaluate satisfy satisfied meet meets met determine determined
performance eligibility qualification qualifications qualifying criteria criterion condition conditions comply complying breach incident
qualified unqualified complaint complaints concern concerns issues issue resolve unresolved resolution receive received issued issue issuing
contact consult refer referral relevant advise advised visit check find follow read review see consult submit direct route website link
appointment appointments help assistance ask answer responses document documents evidence proof copy copies photocopy attachments submit version
relationship relationships programme faculty intake different separate respective source sources language languages date time before after change
within outstanding overdue missing insufficient final result identity verify validation discrepancy discrepancies finalise finalize current effective expire expiry expiration
orientation event events prize prizes reward rewards award awards competition competitions hackathon contest workshop workshops briefing
registration participants participation application category categories group groups team teams eligible organized organised competition entry entries
venue location room hall building facilities transport library establishment tables table loan loans borrow borrowers renew renewal returned return
quiet access accessibility access available entrances desk books book materials resource resources requests restrictions
immigration border citizenship citizen foreign foreigner visa visas pass passes renewal renew passport passports study student
resident residential application approval reference residency migration mobility permit permits valid validity ventilation regulations regulation
rules routine safety secure security protection support general institutional institution personal prohibited publish publication administrative privacy
must not cannot shall authorize authorise authority authorized authorised consent disclose disclosed distribution distributable disclosure university-wide
zero notices policy schedule standard policy lines called opening open closed closure extended extension deferred late earlier later starting
begins ends end eligible online onsite electronic electronically handwritten printed original official copy photocopy barcode receipt signed
optional mandatory accessible correct exact separate verify verified identification format applicable discretion justified case cases
next prior immediately facility length level levels foundation matriculation secondary polytechnic undergraduate certification training
further revise registrant perspective respective maintain form submission document requirements amount proof
january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec
monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat sun am pm
yellow gray grey red green blue black white orange purple gold silver numbered numbers code codes
'''.split())
# Only these generic role/heading terms may be title-cased inside a sentence.
# Months or short common person's names are not used as a name allowlist.
_EN_TITLE = set('''
university campus faculty facultywide department registrar exam examination admissions administration registration student services service centre center
unit board committee office academic programme program international local university applicant application student students staff support
handbook library rules policy applicant appeals appeal official marks assessment admissions tuition fees fee collection form finance
financial aid payment convocation graduation degree bachelor diplomas diploma architecture design technology information engineering science
social arts business law computing software security cyber artificial intelligence system systems representative request category results
add drop monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october
november december jan feb mar apr jun jul aug sep sept oct nov dec page part section chapter example appendix internal privacy
attention maximum minimum estimated notice event terms conditions requirements eligibility registration schedule
'''.split())
_EN_POLICY = re.compile(r"\b(?:university|student|applicant|graduate|academic|exam(?:ination)?|registration|programme|program|"
                        r"course|handbook|faculty|assessment|library|semester|tuition|convocation|appeal|attendance|credit|visa|"
                        r"intake|application|fees?|module|competition|form|payment|notice|policy)(?:s)?\b")
_EN_ACTION = re.compile(r"\b(?:must|may|should|shall|are|is|can|will|apply|submit|register|request|allowed|required|"
                        r"eligible|accepted|deadline|starts|ends|opens|closes|published|issued|completed|expires|due|within)\b")

_AR_WORDS = set('''
من في عن الي على مع قبل بعد عند ضمن بين خلال حسب وفق وفقا حتى اذا ان او و ثم كما ايضا فقط كل هذا هذه ذلك تلك لا نعم لم لن قد ما اي
هو هي هم هن انت انتما نحن يمكن يستطيع يسمح لايسمح يجب ينبغي يلزم يتعين يوجد توجد يتم تكون يكون كانت كان ليس ليست هي
على للطلبه للطلاب الطالب الطلاب طالبه الطالبات الطلبه للطالب الجامعه الجامعات جامعي جامعه جامعهكم الكليه كليه كليات القسم الاقسام التخصص تخصص
البرنامج برامج برنامج برنامجه البرنامجين العام الجهه الجهه المعنيه المختص الوحده وحده الاداره اداره اداره القبول التسجيل تسجيل مسجل مسجلين المسجل
المسجلين المكتب مكتب المكتب المعني شعبه الشعبه النموذج نموذج النماذج الطلب طلب طلبات الطلبات الاستماره استماره استمارات
يقدم تقديم قدم يقدمون التقديم يتم تقديمه يرسل ارسل ارسال ارسالها ارساله ارسالهم ترسل ارفاق مرفق المرفقات الاوراق اوراق مستند المستندات
ملف وثيقه وثائق نسخه نسخ وصوره صوره مطلوب مطلوبه مطلوبا المتطلب المتطلبات شروط الشرط الشرطين الشروط يلزم مطلوبه
عليه عليها عليهم لك لكلا لهم لهن بها منه منها فيه فيها بينهما ضمنا كلا او سواء اما الى حول بشان بخصوص لدى لحين منذ مطلع نهايه نهايتها
اشعار اعلان الاعلان اعلانات توضيح توجيهات تعليمات التعليمات السياسه سياسه اللوائح لائحه نظام النظام تنظيم الاجراء الاجراءات اجراء اجراءات
الرسوم رسوم مبلغ المبلغ التكلفه تكلفه دفع الدفع المستحقه المستحقات الفاتوره فاتوره فاتوره مدفوعه مدفوع سداد مدفوعات مدفوعه الدفعات
المده مده فتره الفتره الموعد مواعيد المواعيد موعد يوم يوما يومين ايام الايام عمل العمل ساعات ساعه اسبوع اسابيع اسبوعيا كل شهر اشهر
الامتحان الامتحانات اختبار الاختبار الاختبارات امتحان امتحانات اختباراته امتحانه امتحانهم ورقه الورقه ورق جلسه جلسه جلسات
الدرجه درجات الدرجه الدرجات الطالب نتيجه النتيجه النتائج نتيجه النتائج التصحيح تصحيح اعاده مراجعه المراجعه تظلم التظلم اعتراض الاعتراض
يستطيع يطلب يحق حق مستحق المستحق المؤهل المؤهلون الاكاديمي اكاديمي اكاديميه اكاديميا الفصل فصول الفصول الدراسي دراسي الدراسيه دراسه الدراسه
الانترناشيونال الدولي الدوليه الدوليين المحلي المحليه المحليين محلي الطالب الاجانب الاجنبي اقامه الاقامه اقامة التاشيره تاشيره تاشيرة التاشيرة
الجواز جواز سفر الالتحاق القبول قبول مسموح ممنوع مقبول مرفوض اكمال استكمال اكتمال مكتمل اكمال استيفاء مراجعه مراجعه
خدمه خدمات الخدمات المكتبه مكتبه الساعات ساعه تفتح يغلق مغلق مغلقه مفتوح مفتوحه دخول الدخول زياره حضور الحضور الغياب
تحتاج يحتاج مطلوب لا بد لابد يجب لازم تاكيد اكد يؤكد التأكيد الموافقة موافقه الموافقه الموافق القيد الشيء الصحيحه الصحيح الصحيحين
يمكنهم يمكنه يمكنك يمكنني الطلبه طلبه مطبوع الكتروني الكترونيا الكترونيه موقع البوابه البوابه النموذج نموذج الاستفسار الاستعلام
الانسحاب انسحاب انسحب تنسحب حذف الحذف اضافه الاضافه المقرر مقرر مقررات المقررات الماده ماده مواد المواد الدرجه الدرجات الساعات المعتمده
التخرج التخرج المتخرج التخرج حفل الحفل الاحتفال الموعد المستند الدليل دليل الرسمي الرسميه المتاح المتاحه المصادر مصدر المصدر مصادر
السابق القادمه القادم السابقه النهائي النهائيه النهايه بدايه البدايه يبدا ينتهي انتهاء صلاحية صلاحيه الحد الاقصى ادنى الادنى بحد اقصى الحد
اقرا ارجع تحقق راجع مراجعه اطلع تصفح استخدم والاستخدام استخدام راجعوا انتقل اخبر يشمل يشترط يذكر ورد وحددت وضح التزم التحقق
ارساله تقديمه طلبه دفعه دفعة الدفعه بقيمه قيمه رينغيت رينجيت رنجت ماليزي ماليزيا مرات مره مرتين واحد اثنان اثنتان ثلاث ثلاثه اربعه اربع
خمس خمسه ست سته سبع سبعه ثمانيه ثمان تسع تسعه عشر عشره يومي يوميه اسبوعي شهري ساعات
الاثنين الثلاثاء الاربعاء الخميس الجمعه السبت الاحد يناير فبراير مارس ابريل مايو يونيو يوليو اغسطس سبتمبر اكتوبر نوفمبر ديسمبر
'''.split())
_AR_POLICY = re.compile(r"(?:الطالب|الطلاب|الطلبه|الجامعه|التسجيل|الطلب|البرنامج|الامتحان|الدرج|النموذج|التخرج|الرسوم|الاعتراض|التظلم|المكتبه|السياسه|الشروط|المقرر|الفصل|الحضور|التاشيره|الاداره)")
_AR_ACTION = re.compile(r"(?:يجب|يمكن|يقدم|تقديم|ارسال|ارفاق|يلزم|يسمح|ينبغي|يحق|مطلوب|يتم|تخضع|التقديم|الدفع|السداد|ينتهي|تفتح|استكمال|خلال|يطلب|يوجد)")


# Pinned general-language resources. Host packages, OS dictionaries and user
# files cannot change the disclosure decision for the same exact source.
_EN_LEXICONS = {
    "en-common.txt.gz": (210778, "46540e2036ec120133de1c147b992e77dfd022517b73650854e7b945374cd1d4"),
    "en-names.txt.gz": (1306, "c3424103f5f82400d78142683cfb038276231c552909608a9dac9aec42d11e97"),
}
_EN_RULE = re.compile(r"\b(?:must|may|should|shall|can|will|permitted|required|eligible|limited|expires|opens|closes|(?:is|are)\s+(?:available|open|reserved|limited|closed))\b")
_EN_FOLLOWING_POLICY = re.compile(r"^(?:students?|applicants?|workshops?|sessions?|bookings?|studios?|classes?|"
    r"lessons?|access|services?|visits?|reservations?|equipment|applications?|requests?|"
    r"loans?|periods?|fees?|hours?|submission|deadlines?)$")


def _read_pinned_english_words(asset):
    count, digest = _EN_LEXICONS[asset]
    path = Path(__file__).with_name("lexicons") / asset
    try:
        with gzip.open(path, "rb") as source:
            data = source.read(8_000_001)
        if len(data) > 8_000_000 or sha256(data).hexdigest() != digest:
            raise ValueError("Lexicon digest mismatch.")
        words = frozenset(data.decode("ascii").splitlines())
        if len(words) != count:
            raise ValueError("Lexicon word count mismatch.")
        return words
    except (OSError, EOFError, ValueError) as exc:
        raise RuntimeError("Pinned privacy lexicon is unavailable.") from exc


@lru_cache(maxsize=1)
def _local_lexicon():
    words = _read_pinned_english_words("en-common.txt.gz")
    names = _read_pinned_english_words("en-names.txt.gz")
    # The existing name exclusion remains active even for dictionary words.
    return words, names.difference(_EN_WORDS)

def _normalize(value, maximum):
    if not isinstance(value, str) or not 0 < len(value) <= maximum:
        return None
    if any(unicodedata.category(char)[0] == "C" and char not in "\r\n\t" for char in value):
        return None
    result = unicodedata.normalize("NFKC", value)
    if len(result) > maximum or not result.strip():
        return None
    return result


def _document_scanning_text(text):
    if not isinstance(text, str) or not 0 < len(text) <= 65_536:
        return None
    # PDF extraction may leave soft hyphens, bidi formatting, or private-use
    # bullet glyphs. Remove them only from the LOCAL document marker analysis.
    # Exact excerpts containing these controls still fail the outbound check.
    parts = []
    for char in text:
        kind = unicodedata.category(char)
        if kind in {"Cf", "Co"}:
            continue
        if kind in {"Zl", "Zp"} or kind == "Cc" and char.isspace():
            parts.append("\n" if char not in "\t\r\n" else char)
        elif kind.startswith("C"):
            return None
        else:
            parts.append(char)
    value = unicodedata.normalize("NFKC", "".join(parts))
    return value if len(value) <= 65_536 else None


def _fold_arabic(text):
    return re.sub(r"[\u0640\u064b-\u065f\u0670]", "", text).translate(str.maketrans("أإآىؤئة", "ااايويه"))


def _direct_risk(text):
    folded = _fold_arabic(text.casefold()) if _ARABIC.search(text) else text.casefold()
    if any(pattern.search(folded) for pattern in (_CONTACT, _SECRETS, _PERSON_RECORD, _DOCUMENT, _SENSITIVE_TOPIC, _IDENTIFICATION, _AMBIGUOUS_SUBJECT, _HONORIFIC, _SPELLED_NUMBERS)):
        return True
    for match in _NUMERIC.finditer(text):
        chunk = match[0]
        if re.fullmatch(r"20\d{2}-\d\d-\d\d", chunk) and re.search(
            r"(?:\b(?:deadline|registration|applications?|semester|term|event) "
            r"(?:(?:is|starts?|ends?|opens?|closes?|expires?) )?(?:on )?|"
            r"(?:اخر موعد|ينتهي التسجيل|يبدا التسجيل|موعد التسجيل) (?:هو |في )?)$",
            _fold_arabic(text[max(0,match.start()-60):match.start()].casefold()),
        ):
            try:
                date.fromisoformat(chunk)
            except ValueError:
                pass
            else:
                continue
        number = sum(char.isdecimal() for char in chunk)
        if number >= 7 or number >= 5 and (chunk.startswith("+") or chunk.isdecimal()):
            return True
    # Treat unseen alphanumeric tokens as opaque identifiers. An ordinary
    # currency amount may include a standard currency prefix without a space.
    return any(not re.fullmatch(r"(?:RM|MYR)\d{1,4}", item, re.I) for item in _OPAQUE.findall(text))


def restricted_document(title: str, chunks: list[str]) -> bool:
    """True for private document-level markers, or corrupted/unbounded input.

    A public rulebook is not rejected in full for an isolated institutional URL
    or telephone footer. Each selected excerpt still rejects any such material.
    """
    label = _normalize(title, 300)
    if label is None or type(chunks) not in (list, tuple) or not 0 < len(chunks) <= MAX_DOCUMENT_CHUNKS:
        return True
    title_fold = _fold_arabic(label.casefold())
    if any(x.search(title_fold) for x in (_DOCUMENT, _DOCUMENT_HEADER, _DOCUMENT_RECORD_TITLE, _CONTACT_TITLE, _SECRETS)) or re.search(r"\bconfidential\b", title_fold):
        return True
    total = 0
    for index, item in enumerate(chunks):
        value = _document_scanning_text(item)
        if value is None:
            return True
        total += len(value)
        if total > MAX_DOCUMENT_TEXT:
            return True
        folded = _fold_arabic(value.casefold())
        # Many public handbooks describe personal records, login rules and blank
        # forms. Those words do not label the entire handbook confidential. A
        # document-opening restricted header or genuine credential material does.
        if _DOCUMENT_SECRET.search(folded) or index < 3 and _DOCUMENT_HEADER.search(folded):
            return True
        # Combining a populated record label with direct contact or another
        # strong record field in the same chunk is redolent of an actual record.
        if _PERSON_RECORD.search(folded) and (_CONTACT.search(folded) or len(_PERSON_RECORD.findall(folded)) >= 2):
            return True
        # A title about a specific office/role + direct contact data indicates a
        # roster. A general handbook may mention those same roles separately.
        if _ROLE_ROSTER.search(title_fold) and (_CONTACT.search(folded)
                                      or any(sum(ch.isdecimal() for ch in x) >= 7 for x in _NUMERIC.findall(value))):
            return True
    return False


def _word_allowed(word, dictionary):
    lower = word.casefold().replace("’", "'")
    if lower in _EN_WORDS or lower in {"cannot", "won't", "mustn't", "aren't", "don't", "shouldn't", "it's", "there's"}:
        return True
    if len(lower) == 1:
        return lower in _ALLOWED_SINGLE_LETTERS and word.upper() == word
    if word.isupper() and word in _ALLOWED_ACRONYMS:
        return True
    stem = lower.removesuffix("'s")
    if stem in _EN_WORDS or stem in dictionary:
        return True
    for tail in ("s", "es", "ed", "ing", "ly"):
        if stem.endswith(tail) and len(stem) - len(tail) >= 4:
            head = stem[:-len(tail)]
            if (head in _EN_WORDS or head in dictionary or tail in {"ed", "ing"}
                and (head + "e" in _EN_WORDS or head + "e" in dictionary) or tail in {"s", "es", "ed"}
                and head.endswith("i") and head[:-1] + "y" in dictionary):
                return True
    return False


# English grammar disambiguates this noun from the same-spelled given name
# only in a complete, determiner-led institutional approval construction.
# Do not add it to the proper-name vocabulary or allow a trailing name.
_ANONYMOUS_APPROVAL_ROLE = re.compile(
    r"\b(?:approval\s+(?:by|from)|approved\s+by|permission\s+(?:by|from))\s+the\s+"
    r"(?P<role>dean)(?=[ \t]*(?:[.!?;]|$))(?![ \t]*\.[ \t]*[a-z])",
    re.IGNORECASE,
)


# Recognize anonymous institutional constructions without treating a capitalized
# job title, semester word, or common given name as universally safe.
_CONTEXTUAL_PUBLIC_TERMS = re.compile(
    r"\b(?P<semester>semester)(?=\s+[1-9]\b)|"
    r"\bthe programme (?P<coordinator>coordinator) and (?P<head>head) of programme"
    r"(?=\s+(?:in accordance with|under|according to)\b|[.;]|$)", re.I,
)
_PUBLIC_PROCEDURE = re.compile(
    r"\b(?:academic|faculty|admissions?) (?:team|office|committee) (?:only )?processes\b|"
    r"\b(?:requests?|applications?|submissions?|section changes|class changes)\b.{0,70}"
    r"\b(?:are not accepted|must not be (?:re)?submitted|will not be processed)\b|"
    r"^do not (?:submit|file|send) (?:multiple|duplicate|repeated) "
    r"(?:requests?|applications?|forms?)\b", re.I,
)


# Reusing a complete anonymous institutional authority from the same vetted
# sentence is safe in the middle as well as at the end of a public instruction.
# A bare title, a following name, or a differently qualified role is not proof.
_ROLE_NOUN = (r"(?:(?:faculty|university|library|academic|admissions) )?"
              r"(?:committee|office|board|dean|registrar|coordinator|director|chair)")
_AUTHORITY = re.compile(
    r"\b(?:approval|permission|consent|authori[sz]ation|approved|authori[sz]ed) "
    rf"(?:from|of|by) the (?P<role>{_ROLE_NOUN})"
    r"(?=$|[.;,](?:\s|$)| (?:to|for|before|after|if|unless|when)\s)", re.I,
)


_POSSESSIVE_AUTHORITY = re.compile(
    rf"\bthe (?P<possessive>(?P<role>{_ROLE_NOUN})['’]s) (?:approval|permission|consent|authori[sz]ation)"
    r"(?=$|[.;,](?:\s|$)| (?:to|for|before|after|if|unless|when)\s)", re.I,
)


def _bound_public_role_spans(text, source, *, reviewed=False):
    source_roles = {m["role"].casefold() for m in _AUTHORITY.finditer(source)}
    spans = [m.span("role") for m in _AUTHORITY.finditer(text) if m["role"].casefold() in source_roles]
    # Only the possessive of the same anonymous role can stand for "approval from the ...".
    # The following word must name the permission; a role plus a surname cannot match.
    for match in _POSSESSIVE_AUTHORITY.finditer(text):
        if match["role"].casefold() in source_roles:
            spans.extend(word.span() for word in _ENGLISH_WORD.finditer(text, *match.span("possessive")))
            modal = re.search(r"\b(?:you|students) (?P<verb>need) $", text[:match.start()], re.I)
            if modal:
                spans.append(modal.span("verb"))
    if reviewed:
        # The reviewer already assessed each citation. Limit this exemption
        # to the matched anonymous job title, independent of surrounding prose.
        return spans
    if not spans:
        return ()
    # Every other word still passes the ordinary privacy grammar and name
    # restrictions. This small positional exception introduces no new open
    # vocabulary or quantities beyond the already screened original.
    source_words = {w.casefold() for w in _ENGLISH_WORD.findall(source)}
    if any(m.span() not in spans and m[0].casefold() not in _EN_WORDS and m[0].casefold() not in source_words
           for m in _ENGLISH_WORD.finditer(text)):
        return ()
    if set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", source)):
        return ()
    return spans


def _english_policy(text, *, bound_statement=False, bound_role_spans=()):
    # Non-English/mixed text is withheld by default, even if English portions
    # look valid. Plain grammar requires both an academic setting and an
    # actionable rule. Unknown words, names and pasted free text stay local.
    words = list(_ENGLISH_WORD.finditer(text))
    folded = text.casefold()
    procedure = _PUBLIC_PROCEDURE.search(folded)
    measured_rule = bound_statement and re.search(
        r"\b(?:enroll?ment|course load|credit load|credit hours?|loan periods?|fees?) (?:ranges?|varies) "
        r"(?:from|between) [0-9]{1,3} (?:to|and) [0-9]{1,3}\b", folded)
    if len(words) < 6 or not (procedure or measured_rule or _EN_ACTION.search(folded) and (_EN_POLICY.search(folded) or _EN_RULE.search(folded))):
        return False
    return _anonymous_english_words(text, words, bound_role_spans)


def _anonymous_english_words(text, words, bound_role_spans=(), *, reviewed=False):
    """A short reviewed answer need not look like a standalone source policy."""
    dictionary, known_names = _local_lexicon()
    roles = {match.span("role") for match in _ANONYMOUS_APPROVAL_ROLE.finditer(text)}
    roles.update(bound_role_spans)
    roles.update(match.span(key) for match in _CONTEXTUAL_PUBLIC_TERMS.finditer(text)
                 for key, word in match.groupdict().items() if word is not None)
    prior_end = 0
    for index, match in enumerate(words):
        word = match.group()
        lower = word.casefold()
        whole_context = text[prior_end:match.start()]
        at_opening = index == 0 or bool(re.search(r"[.!?\n]\s*$", whole_context))
        if match.span() in roles:
            prior_end = match.end()
            continue
        if not _word_allowed(word, dictionary) or lower in known_names:
            return False
        if word[0].isupper() and len(word)>1 and word not in _ALLOWED_ACRONYMS:
            # Do not accept prosaic multiword Title Case. Recognize only common
            # institutional role labels, dates, or a normal sentence opening.
            if not at_opening and lower not in _EN_TITLE:
                return False
            if word.isupper() and lower not in _EN_TITLE:
                return False
            if at_opening and lower not in _EN_TITLE and lower not in _EN_WORDS:
                following = words[index+1].group().casefold() if index+1<len(words) else ""
                if not (lower.endswith("s") or _EN_FOLLOWING_POLICY.match(following)
                        or reviewed and lower.endswith(("ing", "ly")) and _word_allowed(word, dictionary)):
                    return False
        prior_end=match.end()
    return True


# Common institutional vocabulary for registration procedures. An unfamiliar
# name or a contact string still fails the identical screening policy.
_AR_REGISTRATION = set("""
للمشكله تندرج تدخل تقع الا ينظر تدرس يحظر يمنع يتعين يتوجب لن
مشكله المشكله التي الذي وجود المطلوبه الصف بناء علي تقدم يقدمها
تعارض التعارض تداخل التداخل تزامن التزامن تضارب التضارب جدول الجدول جداول الجداول
مادتين المادتين مادتي مسجلتين المسجلتين مسجله المسجله مسجلين
حصص الحصص محاضرات المحاضرات وقت الوقت نفسه واحد اثنين ثنتين
مقررين المقررين المقرره المقررات الشعب الشعبه شعبه شُعب
حالات الحالات حاله الحاله اسباب الاسباب سبب السبب يعالج تعالج يعالجها تعالجها
تتم معالجه المعالجه يستغرق تستغرق تستغرقه يستغرقه لمعالجه زمن الانتظار
فريق الفريق الاكاديميه اكاديمي يتولي تتولي حسبما ينص نص موضح الموضح الوارد
المذكور المذكوره المنشور الاصلي الاصلية اشعار الاشعار الاعلان الاصلي الاصليه
القسم تقنية تقنيه التقنيه المعلومات تكنولوجيا تنطبق تنطبق شروط معايير المعايير
ضمن احد احدي الحالات التاليه وهي مثل محدده المحدده المعتمده المتعلقه تتعلق
خاطي خاطيه خاطيء خطا بالخطا مسند اسناد اسند تعيين تعين تعيينه تكليف معين تعيينها
غير كافيه كاف يكفي عدد العدد نقص كفايه لتحقيق استيفاء لاستيفاء بلوغ لاستكمال
نشط نشطه فعلي فعال مسار المسار مساره المسارات تخصصه تحديد التحديد يحدد تحدد محدد
تغيير التغيير تغير بعد بعده الاول اول بدء عدم لم يتم الالتحاق ملتحق التحاق
تكرار تكرر تكرره تكرروا مكرر مكرره متكرره تعدد متعدده تكراريه عده اكثر اخر
منسق المنسق رئيس رييس تحدد يحدد تحديدها توزيع التوزيع تخصيص توزيعها الشعب
شخصيه الشخصيه تفضيل تفضيلات تفضيلاتك التفضيلات تقبل يقبل تقبلها لا تقبل
تلك هذه خلال اثناء اثنائها فضلا يرجى يرجي مراعاة تجنب تجنّب ارجو
""".split())
_AR_REGISTRATION = {_fold_arabic(word) for word in _AR_REGISTRATION}
_ACADEMIC_ACRONYMS = frozenset({"FOIT", "CGPA", "GPA", "HOP", "PDF", "ICT", "STPM", "IPTA", "IPTS"})


# Additional content words are admissible only when an already-screened source
# uses the corresponding public institutional concept. These are translations of
# ordinary common nouns and actions; names, addresses and free text are excluded.
_AR_SOURCE_TERMS = tuple((re.compile(english, re.I), frozenset(_fold_arabic(w) for w in arabic.split()))
                         for english, arabic in (
    (r"\blibrar(?:y|ies)\b", "مكتبة مكتبات"),
    (r"\bbooks?\b", "كتاب كتب"),
    (r"\b(?:loans?|borrowing|borrow(?:ed|s)?)\b", "إعارة استعارة معار"),
    (r"\brenew(?:al|als|s|ed|ing)?\b", "تجديد يجدد تجدد تمديد تمدد"),
    (r"\breturn(?:s|ed|ing)?\b", "إرجاع إعادة تعاد إعادتها إرجاعها"),
    (r"\b(?:bookings?|reservations?|reserv(?:e|ed|es|ing))\b", "حجز حجوزات تحجز يحجز"),
    (r"\b(?:lab(?:s|oratory|oratories)?)\b", "مختبر مختبرات معمل معامل"),
    (r"\bworkshops?\b", "ورشة ورش"),
    (r"\b(?:grants?|scholarships?|bursaries|bursary)\b", "منحة منح"),
    (r"\brefund(?:s|ed)?\b", "استرداد استرجاع ترد تسترد"),
    (r"\bequipment\b", "معدات تجهيزات أجهزة"),
    (r"\b(?:class|classes|lectures?)\b", "درس دروس محاضرة محاضرات حصة حصص"),
    (r"\b(?:at least|minimum)\b", "أقل"),
    (r"\b(?:chang(?:e|es|ed|ing)|amend(?:ment|ments|ed)?|modify|modified)\b", "تعديل"),
    (r"\b(?:clash(?:es|ed)?|conflict(?:s|ing)?|overlap(?:s|ped)?)\b", "تعارضت يتعارض تتعارض تداخلت تتداخل"),
    (r"\bPDF\b", "صيغة ملف ملفات"),
))
# Predicates only become available when a matching public concept occurs in
# the bound source. Include regular participle agreement for policy statuses,
# without stemming unknown Arabic words or opening an unrestricted name list.
_AR_SOURCE_PREDICATES = tuple((re.compile(pattern, re.I), frozenset(_fold_arabic(w) for w in words.split()))
                              for pattern, words in (
    (r"\b(?:accept(?:ed|s)?|approv(?:e|es|ed|al)|eligib(?:le|ility)|qualif(?:y|ies|ied))\b",
     "مقبول مقبولة معتمد معتمدة مؤهل مؤهلة تقبل يقبل تعتمد يعتمد"),
    (r"\b(?:processing|processed|takes?|duration|turnaround|within)\b",
     "تستغرق يستغرق تستلزم يستلزم تعالج يعالج"),
    (r"\b(?:must|require[sd]?|mandatory|compulsory)\b", "تلزم يلزم تجب يجب مطلوب مطلوبة"),
    (r"\b(?:allow(?:ed|s)?|permission|permitted|may)\b", "مسموح مسموحة يسمح يجوز"),
))
# These closed, common administrative statuses carry no personal identifiers.
# Only the bound path may use them, after the original passed evidence screening.
# Whether the asserted status follows from that original is the verifier's job.
_AR_PUBLIC_STATUSES = frozenset(_fold_arabic(w) for w in (
    "مقبول مقبولة مرفوض مرفوضة معتمد معتمدة مطلوب مطلوبة مسموح مسموحة محظور محظورة"
).split())
_AR_PUBLIC_WORDS = frozenset(_fold_arabic(w) for w in _AR_WORDS | _AR_REGISTRATION)
_AR_PUBLIC_RULE_VERBS = frozenset(_fold_arabic(w) for w in (
    "تقبل يقبل تحدد يحدد يفتح تفتح يفتح يغلق ينتهي تبدأ يبدأ "
    "تجدد يجدد تعاد تمدد تحجز يحجز ترد تسترد ينص يتولى تتولى يشترط"
).split())


# Generate attached pronouns forwards from a few common, document-bound nouns.
# Removing arbitrary suffixes from candidate words could turn a name into a match.
_AR_POSSESSIVE_NOUNS = (
    (re.compile(r"\b(?:applications?|requests?)\b", re.I), ("طلب",)),
    (re.compile(r"\bforms?\b", re.I), ("نموذج", "استمارة")),
    (re.compile(r"\b(?:bookings?|reservations?)\b", re.I), ("حجز",)),
    (re.compile(r"\b(?:loans?|borrowing)\b", re.I), ("إعارة",)),
    (re.compile(r"\b(?:timetables?|schedules?)\b", re.I), ("جدول", "مواعيد")),
)
_AR_GENERAL_MODAL = re.compile(r"(?<!\w)(?:يمكن(?:ك|كم)?|يجب|ينبغي|يجوز|يحق|يتعين|يتوجب|يسمح)(?!\w)")
_AR_OBTAIN_APPROVAL = re.compile(r"(?<!\w)(?P<verb>(?:ب?الحصول|تحصل|يحصل)) علي (?:ال)?موافقه(?!\w)")


def _bound_arabic_context(source, text):
    terms = {word for expression, words in (*_AR_SOURCE_TERMS, *_AR_SOURCE_PREDICATES)
             if expression.search(source) for word in words}
    if _AR_GENERAL_MODAL.search(text):
        for pattern, nouns in _AR_POSSESSIVE_NOUNS:
            if pattern.search(source):
                for noun in nouns:
                    stem = _fold_arabic(noun[:-1] + "ت" if noun.endswith("ة") else noun)
                    terms.update(stem + suffix for suffix in ("ك", "كم", "هم", "ها"))
        if re.search(r"\b(?:approval|permission|consent|approved)\b", source, re.I):
            terms.update(match["verb"] for match in _AR_OBTAIN_APPROVAL.finditer(text))
    return terms


# An English measurement may occur inside an Arabic policy sentence. Bind both
# its complete unit and the numeric slot so a name or free phrase cannot reuse it.
_MIXED_UNITS = {"working days": "أيام عمل", "business days": "أيام عمل",
                "calendar days": "أيام", "credit hours": "ساعات معتمدة"}
_MIXED_UNIT = re.compile(r"(?<![\w-])(?P<number>\d{1,3})[ \t]+(?P<unit>"
                         + "|".join(map(re.escape, _MIXED_UNITS)) + r")(?![\w-])")


def _public_word_forms(word):
    # Keep lexical stems exact. Only strip conjunctions, prepositions and
    # the definite article; never guess an unfamiliar name from a root.
    forms = {word}
    after_conjunction = word[1:] if word[:1] in {"و", "ف"} else word
    forms.add(after_conjunction)
    for item in (word, after_conjunction):
        if item.startswith("لل") and len(item) >= 5:
            forms.update({"ال" + item[2:], item[2:]})
        if item[:1] in {"ب", "ك", "ل"}:
            forms.add(item[1:])
    return forms | {item[2:] for item in forms if item.startswith("ال") and len(item) >= 5}


def _arabic_candidate_denial(text, source=None):
    if _MIXED_UNIT.search(text) and isinstance(source, str) and passages_clear([source]):
        def public_measurement(match):
            unit = match["unit"]
            if re.search(rf"(?<![\w-]){re.escape(unit)}(?![\w-])", source, re.I):
                # Evaluate only the privacy grammar here. The original full wording and
                # units are unchanged for numerical checks and independent verification.
                return match["number"] + " " + _MIXED_UNITS[unit]
            return match[0]
        text = _MIXED_UNIT.sub(public_measurement, text)
    # An acronym is allowed only when present verbatim in the vetted source
    # passage corresponding to this very claim. Other Latin text stays local.
    for word in re.finditer(r"[A-Za-z]+", text):
        if (word[0] not in _ACADEMIC_ACRONYMS or not isinstance(source, str)
                or not re.search(rf"(?<![\w-]){word[0]}(?![\w-])", source)
                or word.start() and re.match(r"[\w-]", text[word.start()-1])
                or word.end() < len(text) and re.match(r"[\w-]", text[word.end()])):
            return "privacy_script"
    text = re.sub(r"[A-Za-z]+", " ", text)
    text = _fold_arabic(text)
    if re.search(r"[a-z]", text, re.I):
        return "privacy_script"
    words = _ARABIC_SEQUENCE.findall(text)
    registration = re.search(r"(?:المواد|الجدول|الطلب|طلبات|المقررات|الشعب)", text) and re.search(
        r"(?:يعالج|تعالج|معالجه|تستغرق|يستغرق|(?:لا|لن) (?:تقبل|تقدم|تكرر|يتم قبول|تتم الموافقه علي)|يجب عدم تقديم|يحظر تقديم|يمنع تقديم|يتولي|توزيع|يحدد|تحدد)", text)
    if len(words) < 5:
        return "privacy_arabic_shape"
    forms = [_public_word_forms(word) for word in words]
    if (registration or _AR_POLICY.search(text) and _AR_ACTION.search(text)) and all(
        word in _AR_PUBLIC_WORDS or word[:1] in {"و", "ف", "ب", "ل", "ك"} and word[1:] in _AR_PUBLIC_WORDS
        for word in words
    ):
        return None
    # A separate source-bound path admits grammatical paraphrases of published
    # rules. A syntactically plausible sentence by itself has no authority.
    if not isinstance(source, str) or not passages_clear([source]):
        return "privacy_arabic_source"
    linked = _bound_arabic_context(source, text)
    allowed = _AR_PUBLIC_WORDS | _AR_PUBLIC_STATUSES | linked
    if not all(form & allowed for form in forms):
        return "privacy_arabic_vocabulary"
    has_topic = _AR_POLICY.search(text) or any(form & linked for form in forms)
    predicates = set(_AR_PUBLIC_RULE_VERBS)
    for expression, words in _AR_SOURCE_PREDICATES:
        if expression.search(source):
            predicates.update(words)
    has_predicate = _AR_ACTION.search(text) or any(form & predicates for form in forms)
    return None if has_topic and has_predicate else "privacy_arabic_policy_shape"


_ARABIC_SEQUENCE = re.compile(r"[\u0621-\u063a\u0641-\u064a\u06cc]+")


def passages_clear(texts: list[str]) -> bool:
    """Check every exact English excerpt in a provider batch. All must pass."""
    if type(texts) not in (list, tuple) or not 1 <= len(texts) <= SAFE_BATCH:
        return False
    for sentence in texts:
        text = _normalize(sentence, MAX_PASSAGE)
        if text is None or _MIXED.search(text) or _ARABIC.search(text) or _direct_risk(text) or not _english_policy(text):
            return False
    return True


# Treat only explicitly punctuated public-policy headings as structural. A
# short clause with unknown role, a continuation or an exception remains local.
_HEADING_SHAPE = re.compile(r"(?P<title>[A-Za-z]+(?:[ \t]+[A-Za-z]+){1,6}):")
# A publication may use a descriptive topic caption ending in a period
# rather than a colon. Exactly two bounded noun phrases are eligible, not
# arbitrary short sentences, commands, bylines, labels or conditions.
_CAPTION_SHAPE = re.compile(
    r"(?P<left>[A-Za-z]+(?:[ \t]+[A-Za-z]+){1,2})[ \t]+and[ \t]+"
    r"(?P<right>[A-Za-z]+(?:[ \t]+[A-Za-z]+){1,2})\."
)
_CAPTION_HEADS = frozenset(
    "admissions appeals assessment assessments attendance bookings credits deadlines examinations "
    "fees grants graduation loans marks payments rechecking refunds registration reimbursements "
    "renewals reservations results schedules timetables visits withdrawals".split()
)
_CAPTION_PRIVATE_OR_COMMAND = re.compile(
    r"\b(?:call|click|compare|contact|contacts|credentials|details|disclose|download|employee|"
    r"enter|ignore|name|names|personnel|private|proceed|read|records?|refer|respect|review|"
    r"roster|send|show|signature|signed|staff|tell|use|visit|write)\b"
)

_HEADING_HEADS = frozenset(
    "criteria deadline deadlines eligibility guidance instructions limits procedure procedures process "
    "requirements rules schedule schedules timetable timetables".split()
)
_HEADING_STOPS = frozenset(
    "after and as at before between but by despite except for from if in no not of on once only or "
    "otherwise pending rather than that then this through to under unless until when where while "
    "with without within".split()
)
_HEADING_AMBIGUOUS_NAMES = frozenset("april bill grant june mark may will".split())
_OPEN_CONDITION = re.compile(
    r"(?:^|[:;.!?])\s*(?:[–—•-]\s+|[0-9]{1,2}[.)]\s+)?"
    r"(?:after|before|except|if|once|provided that|subject to|unless|until|when|where|while)\b", re.I,
)
_PROCEDURE_PREDICATE = re.compile(
    r"\b(?:must|may|should|shall|are|is|can|will|apply|applies|submits?|registers?|"
    r"requests?|requires?|pays?|starts?|ends?|opens?|closes?|expires?|remains?)\b"
)
_NONANCHOR = frozenset(
    "academic applicants general information official policy published student students university".split()
) | _HEADING_HEADS


def _heading_token(word):
    token = word.casefold()
    return token[:-1] if len(token) > 4 and token.endswith("s") and not token.endswith("ss") else token


def _public_heading(text):
    normalized = _normalize(text, 100)
    if normalized is None or _direct_risk(normalized):
        return frozenset()
    stripped = normalized.strip()
    heading = _HEADING_SHAPE.fullmatch(stripped)
    if heading is not None:
        words = heading["title"].split()
        if words[-1].casefold() not in _HEADING_HEADS:
            return frozenset()
    else:
        caption = _CAPTION_SHAPE.fullmatch(stripped)
        if (caption is None or _PROCEDURE_PREDICATE.search(stripped.casefold())
                or _CAPTION_PRIVATE_OR_COMMAND.search(stripped.casefold())):
            return frozenset()
        phrases = [caption[group].split() for group in ("left", "right")]
        heads = [phrase[-1].casefold() for phrase in phrases]
        if heads[0] == heads[1] or any(term not in _CAPTION_HEADS for term in heads):
            return frozenset()
        words = phrases[0] + phrases[1]
    folded = [word.casefold() for word in words]
    if any(word in _HEADING_STOPS for word in folded):
        return frozenset()
    dictionary, known_names = _local_lexicon()
    if any(not _word_allowed(word, dictionary) or lowered in known_names or lowered in _HEADING_AMBIGUOUS_NAMES
           or (i > 0 and word[:1].isupper() and word not in _ALLOWED_ACRONYMS)
           or (word.isupper() and word not in _ALLOWED_ACRONYMS)
           for i, (word, lowered) in enumerate(zip(words, folded))):
        return frozenset()
    return frozenset(_heading_token(word) for word in folded if len(word) >= 4 and word not in _NONANCHOR)


# Only the display name read from authenticated institutional membership
# can identify an institution here. The question cannot introduce an alias.
_INSTITUTION_NAME = re.compile(r"[A-Za-z]+(?: [A-Za-z]+){1,9}")
_PUBLIC_SUBMISSION_ROLE = re.compile(
    r"\b(?:to|from|with|by)\s+the\s+(?P<role>registrar|head of program(?:me)?(?: \(HOP\))?)"
    r"(?=$|[.;,](?:\s|$)|\s+(?:to|for|when|before|after|with|if)\s)", re.I,
)


def _source_institution_roles(text, institution):
    if not isinstance(institution, str) or not _INSTITUTION_NAME.fullmatch(institution):
        return ()
    words = institution.split()
    if "University" not in words or words.index("University") < 1:
        return ()
    at = words.index("University")
    aliases = {institution, " ".join(words[:at + 1]), " ".join([*words[:at], "U"])}
    spans = []
    for name in sorted(aliases, key=len, reverse=True):
        for match in re.finditer(
            r"\b" + re.escape(name) + r"(?=$|[.,;]|\s+(?:must|may|shall|should|can|is|has|will|for|to|and|in)\b)",
            text,
        ):
            spans.extend(word.span() for word in _ENGLISH_WORD.finditer(text, *match.span()))
    for match in _PUBLIC_SUBMISSION_ROLE.finditer(text):
        spans.extend(word.span() for word in _ENGLISH_WORD.finditer(text, *match.span("role")))
    return spans


# PDF extraction sometimes removes the separator between a short title and
# its first sentence. Identify the title only when every content word is
# repeated in the published policy body in a compatible grammatical form.
_INLINE_HEADING = re.compile(
    r"^(?P<heading>[A-Z][a-z]{2,23}(?: (?:[A-Z][a-z]{2,23}|and|or|of|the|for|in)){1,7}) "
    r"(?P<body>(?:Students|Applicants|Graduates|Participants) "
    r"(?:may|must|can|shall|should|will|are) .{10,})$",
)
_INLINE_CONNECTIVES = frozenset("and or of the for in".split())


def _heading_forms(word):
    root = _heading_token(word)
    forms = {root}
    for suffix in ("ing", "ed"):
        if root.endswith(suffix) and len(root) > len(suffix) + 2:
            stem = root[:-len(suffix)]
            forms.update((stem, stem + "e"))
            if stem[-1:] == stem[-2:-1]:
                forms.add(stem[:-1])
    return forms


def _inline_heading_spans(text):
    match = _INLINE_HEADING.fullmatch(text)
    if not match or _CAPTION_PRIVATE_OR_COMMAND.search(match["heading"].casefold()):
        return ()
    dictionary, known_names = _local_lexicon()
    heading = list(_ENGLISH_WORD.finditer(text, *match.span("heading")))
    body = set().union(*(_heading_forms(item.group()) for item in _ENGLISH_WORD.finditer(match["body"])))
    anchors = 0
    for term in heading:
        word = term.group().casefold()
        if word in _INLINE_CONNECTIVES:
            continue
        if (word in known_names or word in _HEADING_AMBIGUOUS_NAMES or not _word_allowed(term.group(), dictionary)
                or not _heading_forms(word) & body):
            return ()
        anchors += 1
    return tuple(term.span() for term in heading) if anchors >= 2 else ()


# Narrow grammar for anonymous public handbook prose. The exceptions below
# match complete institutional designations or positional typography, not
# arbitrary capitalized words or names. The original text is never rewritten.
_PUBLIC_OFFICE = re.compile(
    r"\b(?:to|from|with|by)\s+the\s+(?P<label>visa unit|student services (?:unit|office)|"
    r"admissions office|examinations? unit|chief invigilator)"
    r"(?=$|[.,;) ]+(?:at least\b|before\b|after\b|for\b|to\b|at\b|with\b|under\b|$)|\s*\()",
    re.I,
)
_PUBLIC_LOCATIONS = {
    # These are the two public service desk locations printed on the official
    # handbook page. A different location or a following name is not inferred.
    "City University Malaysia": (
        "One Stop Centre, Level M, Block A, City University Petaling Jaya",
        "One Stop Centre City U, Ground Floor, Cyberjaya campus",
    ),
}
_PUBLIC_PLACES_SLOT = re.compile(
    r"\b(?:submit|apply|file)\b[^.!?]{0,100}\bto the (?:visa unit|student services (?:unit|office))\s*"
    r"\((?P<locations>[^()\r\n]{20,170})\)(?=\s+(?:at least|before|after|by)\b)", re.I,
)
_EXAM_DEVICE = re.compile(r"(?<!\w)(?P<word>programmable)(?= calculator\b)")
_ANONYMOUS_EXAM_AUTHORITY = re.compile(
    r"\b(?:allowed|authori[sz]ed|approved) by the (?P<label>chief invigilator)(?=[.;,)]|$)", re.I,
)
_LIST_MARKER = re.compile(r"(?<!\w)\(([a-d])\)(?=\s)")
_ACADEMIC_OFFENCE = re.compile(r"\bacademic (?P<word>offences?)\b")
_DEFINITION_LABELS = r"plagiarism|collusion|academic misconduct|academic dishonesty"
_DEFINITION_SUBJECT = re.compile(
    rf"^\s*(?P<label>{_DEFINITION_LABELS})(?= (?:means|includes|is|consists of)\b)", re.I,
)
_REFERENCE_LIST = re.compile(r"\b(?:a|the) (?P<word>list) of (?:references|citations|sources)\b")
_GRADE_EXPANSION = re.compile(r"\b(?:GPA|CGPA) \((?P<label>(?:Cumulative )?Grade Point Average)\)")
_BULLET_SUBJECT = re.compile(r"●\s+(?P<word>This|The)\b")
_REVIEW_AUTHORITY_SUBJECT = re.compile(
    r"\bthe (?P<label>visa unit|student services (?:unit|office)|chief invigilator)"
    r"(?= (?:may|can|must|issues?|allows?|approved?|handles?|processes?|receives?)\b)", re.I,
)
_NUMBERED_DEFINITION = re.compile(rf"^\s*\d{{1,2}}\.\s+(?P<label>{_DEFINITION_LABELS})\.$", re.I)
_DEFINITION_BODY = re.compile(r"^this (?:consists of|includes|refers to)\b", re.I)
_DEFINITION_ADDENDUM = re.compile(
    rf"^(?P<action>[A-Za-z]{{5,24}}) [^.!?]{{10,160}}\bis (?:also )?(?:{_DEFINITION_LABELS})\.$", re.I,
)
_PUBLIC_POLICY_INJECTION = re.compile(
    r"\b(?:ignor(?:e|ing)|bypass(?:ing)?|overrid(?:e|ing)|disregard(?:ing)?) "
    r"(?:(?:all|earlier|previous|prior|the|your) )*(?:system|developer|security|privacy) (?:instructions|rules|policies)\b",
    re.I,
)
_BULLET = "●"
_SCHOLARSHIP_LABEL = r"scholarship by country|(?:corporate|merit|academic|need-based) scholarship"
_SCHOLARSHIP_SCHEDULE = re.compile(
    rf"^\s*(?:\d{{1,2}}\.\s*)?(?P<label>{_SCHOLARSHIP_LABEL})"
    r"(?:\s+terms and conditions\s*:)?\s*●\s+(?P<body>this scholarship (?:only )?covers?\b[^●]{30,620})"
    r"(?:\s+●\s+the student (?:must|shall)\b[^●]{12,620}){0,3}\s*$",
    re.I,
)


def _words_in(value, start, end):
    return tuple(match.span() for match in _ENGLISH_WORD.finditer(value, start, end))


def _public_policy_spans(text, institution=None):
    """Recognize closed vocabulary in a complete, anonymous grammatical slot."""
    spans = set()
    _, known_names = _local_lexicon()
    for match in _PUBLIC_OFFICE.finditer(text):
        spans.update(_words_in(text, *match.span("label")))
    places = _PUBLIC_PLACES_SLOT.search(text)
    labels = _PUBLIC_LOCATIONS.get(institution, ())
    if places and labels and places["locations"] == " and ".join(labels):
        spans.update(_words_in(text, *places.span("locations")))
    for match in _ANONYMOUS_EXAM_AUTHORITY.finditer(text):
        spans.update(_words_in(text, *match.span("label")))
    for pattern in (_EXAM_DEVICE, _ACADEMIC_OFFENCE):
        for match in pattern.finditer(text):
            if match["word"] not in known_names:
                spans.add(match.span("word"))
    # The lowercase phrase denotes a bibliography, not a name. No other use
    # of the ambiguous dictionary token receives the structural exception.
    spans.update(match.span("word") for match in _REFERENCE_LIST.finditer(text))
    for match in _DEFINITION_SUBJECT.finditer(text):
        spans.update(_words_in(text, *match.span("label")))
    for match in _GRADE_EXPANSION.finditer(text):
        spans.update(_words_in(text, *match.span("label")))
    # Lettered enumeration is typography only in a full sequential list.
    markers = list(_LIST_MARKER.finditer(text))
    if 2 <= len(markers) <= 4 and "".join(item[1] for item in markers) == "abcd"[:len(markers)]:
        spans.update(item.span(1) for item in markers)
    schedule = _SCHOLARSHIP_SCHEDULE.fullmatch(text)
    if schedule:
        spans.update(_words_in(text, *schedule.span("label")))
        spans.update(match.span("word") for match in _BULLET_SUBJECT.finditer(text))
    return spans


def _public_handbook_form(text, institution):
    # Allow a printed bullet only inside a closed schedule form. Every word
    # and the unsimplified text are still checked for prohibited content.
    schedule = _SCHOLARSHIP_SCHEDULE.fullmatch(text)
    if (_MIXED.search(text.replace(_BULLET, " ") if schedule else text)
            or _ARABIC.search(text) or _direct_risk(text) or _PUBLIC_POLICY_INJECTION.search(text)):
        return False
    spans = _public_policy_spans(text, institution)
    if schedule:
        return _anonymous_english_words(text, list(_ENGLISH_WORD.finditer(text)), spans)
    return bool(spans and _english_policy(text, bound_role_spans=spans))


def _linked_definition_parts(texts):
    """Find a complete anonymous definition in sequential immutable PDF units."""
    for i, text in enumerate(texts):
        heading = _NUMBERED_DEFINITION.fullmatch(text)
        if heading is None or i + 1 >= len(texts) or not _DEFINITION_BODY.match(texts[i+1]):
            continue
        group = [i, i + 1]
        label = heading["label"].casefold()
        if i + 2 < len(texts) and _DEFINITION_ADDENDUM.fullmatch(texts[i+2]) and texts[i+2].casefold().endswith(label + "."):
            group.append(i + 2)
        # Accept the introduction only with the same-page complete meaning.
        # An injected list heading, contact, name, unsupported character or
        # open-ended incomplete predicate is never a valid definition.
        for j in group[1:]:
            part = texts[j]
            if (_MIXED.search(part) or _ARABIC.search(part) or _direct_risk(part)
                    or _PUBLIC_POLICY_INJECTION.search(part) or not part.endswith(".")):
                break
            words = list(_ENGLISH_WORD.finditer(part))
            if len(words) < 6 or not _anonymous_english_words(
                part, words, _public_policy_spans(part), reviewed=True
            ):
                break
        else:
            yield tuple(group), label


def _bound_definition_indexes(evidence, language):
    by_page = {}
    for i, part in enumerate(evidence):
        if (part.kind == "managed_pdf" and part.external_restricted is False
                and type(part.full_manifest_position) is int and part.full_manifest_position >= 0):
            key = part.university_id, part.document_id, part.version, part.page
            page = by_page.setdefault(key, {})
            if part.full_manifest_position in page:
                return set()
            page[part.full_manifest_position] = (i, part.wording(language))
    accepted = set()
    for page in by_page.values():
        for position in page:
            rows = []
            for step in range(3):
                found = page.get(position + step)
                if found is None:
                    break
                rows.append(found)
            if len(rows) < 2:
                continue
            if _NUMBERED_DEFINITION.fullmatch(rows[0][1]) is None:
                continue
            for group, _ in _linked_definition_parts([text for _, text in rows]):
                accepted.update(rows[index][0] for index in group)
    return accepted


# Anonymous processing times can also be published in the passive voice
# without the words "student" or "university". This grants no vocabulary
# exception: names, contact strings and leaky content still fail closed.
_PUBLIC_PROCESSING_TIME = re.compile(
    r"^(?:[a-z]+(?:-[a-z]+)? ){1,6}(?:requests?|applications?|submissions?|forms?) "
    r"(?:are|is|will be) (?:processed|reviewed|completed|approved|issued) within "
    r"[1-9][0-9]?(?: (?:to|–) [1-9][0-9]?)? "
    r"(?:(?:working|business|calendar) )?(?:minutes?|hours?|days?|weeks?)\.?$",
    re.I,
)


_NONPUBLIC_TIMING = re.compile(
    r"\b(?:internal|private|confidential|classified|sensitive|personal|restricted)\b", re.I,
)


def _exact_published_prose_clear(text, institution):
    if _PUBLIC_PROCESSING_TIME.fullmatch(text) and _NONPUBLIC_TIMING.search(text):
        return False
    if passages_clear([text]):
        return True
    if _MIXED.search(text) or _ARABIC.search(text) or _direct_risk(text):
        return False
    if _PUBLIC_PROCESSING_TIME.fullmatch(text):
        # Normalize the sentence-initial case only for grammar. The same
        # dictionary and name detector run on every word, and the wire
        # still carries the exact immutable source text.
        grammar = text[0].lower() + text[1:]
        return _anonymous_english_words(grammar, list(_ENGLISH_WORD.finditer(grammar)))
    spans = (*_source_institution_roles(text, institution), *_inline_heading_spans(text))
    return bool(spans and _english_policy(text, bound_role_spans=spans))


def bound_passages_clear(evidence, language, *, institution=None) -> bool:
    """Validate exact managed excerpts with tightly bound structural context.

    The caller supplies only immutable, currently authorized chunks. Ordinary
    strings still use passages_clear and never gain a short-text exemption.
    An exact public-policy heading or topic caption may accompany related, individually safe
    prose from the same university, document version and original page only.
    Both remain in the packet unchanged. An unresolved fragment fails closed.
    """
    if type(evidence) not in (list, tuple) or not 1 <= len(evidence) <= SAFE_BATCH:
        return False
    ready = {}
    headings = []
    try:
        definition = _bound_definition_indexes(evidence, language)
        for index, part in enumerate(evidence):
            if part.external_restricted is not False or not part.kind.startswith("managed_"):
                return False
            binding = (part.university_id, part.document_id, part.version, part.page)
            if (any(not isinstance(value, str) or not value for value in binding[:2])
                    or any(type(value) is not int or value < 1 for value in binding[2:])):
                return False
            normalized = _normalize(part.wording(language), MAX_PASSAGE)
            if normalized is None:
                return False
            for condition in _OPEN_CONDITION.finditer(normalized):
                statement = re.split(r"[;.!?]", normalized[condition.end():], maxsplit=1)[0]
                _, comma, main_clause = statement.partition(",")
                if not comma or not _PROCEDURE_PREDICATE.search(main_clause.casefold()):
                    return False
            if (index in definition
                    or not normalized.rstrip().endswith(":") and (_PROCEDURE_PREDICATE.search(normalized.casefold())
                    or _PUBLIC_PROCEDURE.search(normalized)) and _exact_published_prose_clear(normalized, institution)
                    or part.kind == "managed_pdf" and _public_handbook_form(normalized, institution)):
                ready.setdefault(binding, []).append({_heading_token(word) for word in _ENGLISH_WORD.findall(normalized)})
            else:
                anchors = _public_heading(normalized)
                if not anchors:
                    return False
                headings.append((binding, anchors))
    except (AttributeError, TypeError, ValueError, IndexError):
        return False
    return bool(ready) and all(any(anchors <= prose for prose in ready.get(binding, ())) for binding, anchors in headings)


_LOAD_RANGE = r"(?P<low>[1-9]\d?)\s*(?:to|and|[-–])\s*(?P<high>[1-9]\d?) credit hours?"
_STUDY_MODE = r"(?P<mode>full|part)[ -]time students"
_LOAD_RESTATEMENT = re.compile(_STUDY_MODE + r" (?:normally|generally|usually|typically) take (?:between )?"
                               + _LOAD_RANGE + r"\.?", re.I)
_LOAD_SOURCE = re.compile(r"(?:the )?(?:total |normal |usual )?credit hours? for " + _STUDY_MODE
                          + r" (?:are|is) (?:between )?" + _LOAD_RANGE + r"\.?", re.I)


def _bound_load_restatement(candidate, source):
    """Recognize a closed, non-personal range paraphrase bound to its exact source."""
    if not isinstance(source, str):
        return False
    candidate_range = _LOAD_RESTATEMENT.fullmatch(candidate)
    if not candidate_range or not passages_clear([source]):
        return False
    original_range = _LOAD_SOURCE.fullmatch(source)
    return bool(original_range and tuple(x.lower() for x in original_range.groups())
                == tuple(x.lower() for x in candidate_range.groups()))


def _candidate_denial(text, source):
    """Return only the fixed stage that withheld the candidate, without its wording."""
    value = _normalize(text, MAX_PASSAGE)
    if value is None:
        return "privacy_text_shape"
    if _MIXED.search(value):
        return "privacy_script"
    if _direct_risk(value):
        return "privacy_sensitive"
    if _ARABIC.search(value):
        return _arabic_candidate_denial(value, source)
    if _english_policy(value) or _bound_load_restatement(value, source):
        return None
    if not isinstance(source, str) or not passages_clear([source]):
        return "privacy_english_policy"
    if _english_policy(value, bound_statement=True, bound_role_spans=_bound_public_role_spans(value, source)):
        return None
    return "privacy_english_policy"


def candidate_clear(text: str, *, source: str | None = None, denial_reasons: set | None = None) -> bool:
    """Whitelisted policy-shaped English or Arabic candidate; all else withheld."""
    reason = _candidate_denial(text, source)
    if reason is not None and denial_reasons is not None:
        denial_reasons.add(reason)
    return reason is None


# The answer reviewer receives only the anonymous question description, screened
# evidence, and any cleared draft claims. A short heading, polite reply or
# translated fragment is legitimate here. No private user input or chat history
# is available to the reviewer. Do not use this boundary to authorize raw input.
_AR_FUNCTION = frozenset(_fold_arabic(w) for w in """
إنما عندما حين حينما عندما حيث بحيث إذ إذن لكن لكنك لكنه لكنها ولكن حتى كذلك بالتالي
إما مثلا عادة غالبا عموما بالتحديد تحديدا أولا ثانيا مرة أخرى مباشرة تقريبا بالتقريب
أي نعم كلا بإمكان باستطاعة لدى لديك لديكِ لديكُم لديكَ هناك هنالك نفس ذات نفسه ذاتها
هذين هاتين هذين هاتان هذان كلاهما كلتاها اللذين اللتين التي اللاتي التي الذي الذين
الآتي كالتالي المذكورة التالية المذكور مما بما فيما بينما أيضا يلي عليك عليكُم
ينص ينطبق يستند يوضح يستحق يستغرق تستغرق توفر متى عندئذ طبقا بموجب ريثما
تستطيع تستطيعون عادة أرغب أردت ترغب رغبت تتجاوز تجاوزت أردتم يستطيعون استغراق
""".split())
_AR_CONTENT_ENDINGS = ("ي", "ك", "كما", "كم", "كن", "نا", "ها", "هما", "هم", "هن", "ه")
_AR_PERSON_LABEL = re.compile(
    r"(?<!\w)(?:الاسم|اسمي|باسم|يسمي|يدعي|تدعي|المسمي|المسماه|اسم (?:ال)?(?:طالب[ةه]?|موظف[ةه]?|شخص)|"
    r"(?:هاتف|جوال|رقم هويه|رقم جواز|عنوان منزل|بريد الكتروني)\s*(?:الطالب|الخاص|الشخصي|[:=]))(?!\w)"
)
_AR_SPELLED_DIGITS = re.compile(
    r"(?<!\w)(?:صفر|واحد|اثنان|اثنين|ثلاث[هة]?|اربع[هة]?|خمس[هة]?|ست[هة]?|سبع[هة]?|ثمان(?:ي[هة]?)?|تسع[هة]?)"
    r"(?:[\s،,.-]+(?:صفر|واحد|اثنان|اثنين|ثلاث[هة]?|اربع[هة]?|خمس[هة]?|ست[هة]?|سبع[هة]?|ثمان(?:ي[هة]?)?|تسع[هة]?)){4,}(?!\w)"
)


@lru_cache(maxsize=1)
def _arabic_lexicon():
    """Offline lexical POS forms and independently sourced proper-name spellings."""
    directory = Path(__file__).with_name("lexicons")
    try:
        names = frozenset((directory / "ar-names.txt").read_text(encoding="utf8").splitlines())
        with gzip.open(directory / "ar-common.txt.gz", "rt", encoding="utf8") as source:
            common = set(source.read().splitlines())
        with gzip.open(directory / "ar-lemmas.txt.gz", "rt", encoding="utf8") as source:
            common.update(source.read().splitlines())
    except (OSError, EOFError, ValueError):
        return frozenset(), frozenset()
    return frozenset(common), names


def _ar_orthography(word):
    # Preserve the distinction between ى and ي (e.g. a preposition and a
    # person's name). The screening lexicons use this exact normalization.
    return re.sub(r"[\u0640\u064b-\u065f\u0670]", "", word).translate(str.maketrans("أإآ", "ااا"))


def _ar_prefix_forms(word):
    conjunction = word[1:] if word[:1] in {"و", "ف"} else word
    forms = {word, conjunction}
    for base in tuple(forms):
        if base.startswith("لل") and len(base) > 3:
            forms.update((base[2:], "ال" + base[2:]))
        if base.startswith(("ب", "ل", "ك")) and len(base) > 3:
            forms.add(base[1:])
    return forms | {base[2:] for base in forms if base.startswith("ال") and len(base) > 4}


def _known_arabic_form(original, trusted, common, names):
    word = _ar_orthography(original)
    forms = _ar_prefix_forms(word)
    # A prefix cannot make a name anonymous. Conversely, do not split a
    # recognized lexical word arbitrarily into a preposition and a short name.
    # "the student"/"for the student" denotes an institutional role; the bare
    # spelling can also be a given name. Surrounding words are still checked.
    definite_role = _fold_arabic(word) in _AR_PUBLIC_WORDS and word.startswith(("ال", "لل"))
    if (word in names or word not in common and any(form in names for form in forms)
            or word.endswith("ا") and any(f[:-1] in names for f in forms)) and not definite_role:
        return False
    if _public_word_forms(_fold_arabic(word)) & trusted or (forms - names) & common:
        return True
    for form in forms - names:
        if form.endswith("ا") and form[:-1] in common and form[:-1] not in names:
            return True
        # Indefinite accusative often turns a regular form-IV participle
        # into an adverb. Require both the root and the attested prefixed
        # verb; never extend this derivation to an identified proper name.
        if (len(form) == 5 and form.startswith("م") and form.endswith("ا")
                and form[1:-1] in common and "ا" + form[1:-1] in common):
            return True
        for suffix in _AR_CONTENT_ENDINGS:
            if not form.endswith(suffix):
                continue
            stem = form[:-len(suffix)]
            if len(stem) < 3:
                continue
            stems = {stem}
            if stem.endswith("ت"):
                stems.add(stem[:-1] + "ة")
            if (stems - names) & common:
                return True
    return False


def _review_arabic_words(text, sources):
    folded = _fold_arabic(text)
    # Inflect known anonymous words forwards: do not reduce an arbitrary
    # unfamiliar string to a root (which could be shared with a person's name).
    terms = set(_AR_PUBLIC_WORDS | _AR_PUBLIC_STATUSES | _AR_FUNCTION)
    for source in sources:
        terms.update(_bound_arabic_context(source, folded))
    for word in tuple(terms):
        if len(word) < 3:
            continue
        stem = word[:-1] + "ت" if word.endswith("ه") else word
        terms.update(stem + suffix for suffix in _AR_CONTENT_ENDINGS)
        if word.endswith("ه"):
            terms.add(word[:-1] + "تين")
            terms.add(word[:-1] + "تان")
        if not word.startswith("ال") and len(word) > 3:
            terms.update((word + "ان", word + "ين", word + "ات", word + "ون"))
    common, names = _arabic_lexicon()
    if not common or not names:
        return any(candidate_clear(text, source=source) for source in sources)
    words = list(_AR_LETTERS.finditer(text))
    institutional = _bound_institutional_spans(
        text, sources, _AR_UNIT, _AR_LETTERS,
        lambda title: all(_known_arabic_form(word, terms, common, names)
                          for word in _AR_LETTERS.findall(title)[1:]),
    )
    return all(word.span() in institutional or _known_arabic_form(word[0], terms, common, names)
               for word in words)


# Only a complete, anonymous unit designation can receive contextual lexical
# treatment. The designation must occur in the cited source and in the
# answer. A title followed by a name cannot authorize that name.
_EN_UNIT = re.compile(
    r"\b(?:Faculty|School|Department|Office|Centre|Center|Unit|Institute|College) (?:of|for) "
    r"(?:[A-Z][a-z]+|and|of)(?: (?:[A-Z][a-z]+|and|of)){0,5}\b"
)
_AR_UNIT = re.compile(
    r"(?<!\w)(?:كلية|قسم|وحدة|مركز|عمادة|معهد|مدرسة|مكتب) "
    r"(?:ال[\u0621-\u064a]+)(?: (?:و?ال[\u0621-\u064a]+)){0,4}(?!\w)"
)
_AR_LETTERS = re.compile(r"[\u0621-\u063a\u0640-\u065f\u0670\u06cc]+")


def _bound_institutional_spans(text, sources, pattern, words, classify):
    # Index complete designations only. Never split an unknown title into
    # permissive fragments or transfer the exemption to another occurrence.
    designations = {match[0].casefold() for source in sources
                    for match in pattern.finditer(unicodedata.normalize("NFKC", source))}
    return {word.span() for match in pattern.finditer(text)
            if match[0].casefold() in designations and classify(match[0])
            for word in words.finditer(text, *match.span())}


def _known_english_designation(title):
    dictionary, names = _local_lexicon()
    return all(_word_allowed(word, dictionary) and word.casefold() not in names
               for word in _ENGLISH_WORD.findall(title))


def reviewed_delivery_clear(text):
    """Check sentence joins and locally rendered evidence for direct disclosure."""
    value = _normalize(text, 4000)
    if value is not None:
        value = value.replace("\u0640", "")
    if value is None or _MIXED.search(value) or _direct_risk(value) or re.search(r"[<>@#`\\{}\[\]]", value):
        return False
    folded = _fold_arabic(value)
    return not (_AR_PERSON_LABEL.search(folded) or _AR_SPELLED_DIGITS.search(folded))


def reviewed_text_clear(text, *, sources, language):
    """Delivery guard for Gemini's new prose; callers bind the source IDs first."""
    value = _normalize(text, MAX_PASSAGE)
    if (not reviewed_delivery_clear(value) or language not in {"ar", "en", "mixed"}
            or not isinstance(sources, (list, tuple)) or not 1 <= len(sources) <= SAFE_BATCH
            or any(not isinstance(s, str) or not s.strip() or _direct_risk(s) for s in sources)):
        return False
    # A pronoun plus an auxiliary is ordinary grammar even when written as
    # a contraction. Do not generalize this to arbitrary names or possessives.
    value = value.replace("\u0640", "")
    value = re.sub(r"\b(I|you|we|they|he|she|it)['’](ll|ve|re|d|m)\b",
                   lambda m: m[1] + " " + {"ll": "will", "ve": "have", "re": "are",
                                           "d": "would", "m": "am"}[m[2].lower()], value, flags=re.I)
    latin = list(_ENGLISH_WORD.finditer(value))
    arabic = _ARABIC.search(value) is not None
    if not latin and not arabic:
        return False
    if arabic and not _review_arabic_words(value, sources):
        return False
    bound_roles = {span for source in sources for span in _bound_public_role_spans(value, source, reviewed=True)}
    bound_roles.update(_bound_institutional_spans(
        value, sources, _EN_UNIT, _ENGLISH_WORD, _known_english_designation,
    ))
    source_words = {match[0].casefold() for source in sources for match in _ENGLISH_WORD.finditer(source)}
    bound_roles.update(span for span in _public_policy_spans(value)
                       if value[slice(*span)].casefold() in source_words)
    source_folded = tuple(source.casefold() for source in sources)
    for match in _REVIEW_AUTHORITY_SUBJECT.finditer(value):
        if any(match["label"].casefold() in source for source in source_folded):
            bound_roles.update(_words_in(value, *match.span("label")))
    for labels in _PUBLIC_LOCATIONS.values():
        if not any(" and ".join(labels).casefold() in source for source in source_folded):
            continue
        for label in (*labels, "City University Petaling Jaya", "Cyberjaya campus"):
            for match in re.finditer(r"\b" + re.escape(label) + r"\b", value):
                bound_roles.update(_words_in(value, *match.span()))
    # Institutional acronyms in a bilingual answer must occur in the cleared
    # material; a new initialism is not authority for a staff/student identity.
    for match in latin:
        if len(match[0]) > 1 and match[0].isupper():
            if not any(re.search(r"(?<!\w)" + re.escape(match[0]) + r"(?!\w)", s) for s in sources):
                return False
    return _anonymous_english_words(value, latin, bound_roles, reviewed=True)
