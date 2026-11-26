"""Local rendering of complete, already-reviewed policy passages."""

import re

from university_api.pilot_disclosure_privacy import reviewed_delivery_clear, reviewed_text_clear
from university_api.pilot_intent import original_language

_NUMBER = r"[0-9]{1,3}"
_RANGE = rf"(?P<low>{_NUMBER})\s*(?:to|and|[-–—])\s*(?P<high>{_NUMBER})"
_PERIOD = re.compile(
    r"(?P<reported>The notice states )?(?:(?P<within>all (?:(?P<category>registration|appeal|renewal) )?"
    r"requests (?:will be|are) processed within )|"
    r"(?:request )?processing takes )"
    + _RANGE + r" (?P<unit>working|calendar) days", re.I,
)
_CREDITS = re.compile(
    r"(?:the )?(?:total |usual |normal )?credit hours for (?P<mode>full|part)[ -]time students "
    r"(?:are|is) (?:between )?" + _RANGE + r" credit hours?", re.I,
)
_FORM = re.compile(
    r"Submit the form referenced on the original notice for a subject[- ]registration or class[- ]schedule "
    r"issue that falls within these (?P<scope>[A-Z]{2,8}) criteria",
)
_ELIGIBILITY = re.compile(r"The academic team only processes these reasons: (?P<criteria>[^.!?]+)", re.I)
# Complete criteria, including their modifiers. Never translate just the noun of
# an unrecognized criterion or skip an unrecognized item in a closed list.
_CRITERIA = {
    "a timetable clash between registered subjects": "تعارض في الجدول بين مقررات مسجّلة",
    "an incorrect assigned module": "إسناد مقرر غير صحيح",
    "insufficient registered subjects to meet credit hours": "عدم كفاية المقررات المسجّلة لاستيفاء الساعات المعتمدة",
    "no active subject enrollment": "عدم وجود تسجيل نشط في أي مقرر",
    "an undecided specialization or track in semester 1": "عدم تحديد التخصص أو المسار في الفصل الدراسي الأول",
    "a change of specialization or track in semester 1": "تغيير التخصص أو المسار في الفصل الدراسي الأول",
}
_EXACT_CLAUSES = {
    "do not submit multiple requests during that period": "لا تقدّم أكثر من طلب خلال تلك المدة",
    "class or section changes based on personal preferences are not accepted":
        "لا تُقبل طلبات تغيير مواعيد الحصص أو الشعب لأسباب تتعلق بالتفضيلات الشخصية",
    "students are allowed to register for more credit hours in a semester, subject to approval from the dean":
        "يمكن للطلاب تسجيل ساعات معتمدة إضافية في الفصل الدراسي بعد الحصول على موافقة العميد",
}
_STOP_LIST_FRAGMENT = re.compile(r"(?i)^\s*(?:and|or|if|except|unless|otherwise|however|this exception)\b")


def _arabic_statement(statement):
    exact = _EXACT_CLAUSES.get(statement.casefold())
    if exact:
        return exact
    period = _PERIOD.fullmatch(statement)
    if period:
        duration = f"من {period['low']} إلى {period['high']}"
        plural = int(period["high"]) <= 10
        if period["unit"].lower() == "working":
            unit = "أيام عمل" if plural else "يوم عمل"
        else:
            unit = "أيام تقويمية" if plural else "يوماً تقويمياً"
        if period["within"]:
            category = {"registration": " التسجيل", "appeal": " الاعتراض", "renewal": " التجديد"}.get(
                (period["category"] or "").casefold(), "",
            )
            requests = f"طلبات{category}" if category else "الطلبات"
            return f"تُعالَج جميع {requests} خلال مدة تتراوح {duration} {unit}"
        attribution = "بحسب الإعلان، " if period["reported"] else ""
        return f"{attribution}تستغرق معالجة الطلبات {duration} {unit}"
    credits = _CREDITS.fullmatch(statement)
    if credits:
        mode = "الكامل" if credits["mode"].lower() == "full" else "الجزئي"
        return f"إجمالي الساعات للطلاب بدوام {mode} يتراوح من {credits['low']} إلى {credits['high']} ساعة معتمدة"
    form = _FORM.fullmatch(statement)
    if form:
        return ("قدّم الطلب عبر النموذج المشار إليه في الإعلان الأصلي إذا كانت مشكلة تسجيل المقررات "
                f"أو الجدول الدراسي تندرج ضمن معايير {form['scope']} المذكورة فيه")
    eligibility = _ELIGIBILITY.fullmatch(statement)
    if eligibility:
        criteria = re.split(r";\s*(?:or\s+)?", eligibility["criteria"].casefold())
        if all(item in _CRITERIA for item in criteria):
            return "لا يعالج الفريق الأكاديمي إلا الطلبات للأسباب التالية: " + "، أو ".join(
                _CRITERIA[item] for item in criteria
            )
    return None


def recover_policy_passage(source, language):
    """Render a whole cited passage. Unknown text, conditions or clauses prevent translation."""
    source_language = original_language(source)
    if (source_language == language and not _STOP_LIST_FRAGMENT.match(source)
            and not source.rstrip().endswith(":")
            and reviewed_text_clear(source, sources=[source], language=language)):
        return source
    if language != "ar" or not reviewed_delivery_clear(source):
        return None
    statements = re.split(r"(?<=[.!?])\s+", " ".join(source.split()))
    rendered = [_arabic_statement(statement.removesuffix(".")) for statement in statements]
    if any(sentence is None for sentence in rendered):
        return None
    return ". ".join(rendered) + "."
