"""Delivery tests exercise a failed model rendering without any provider."""
import pytest

from university_api.pilot_answer_contract import review_span_id, reviewed_answer
from university_api.pilot_delivery_evidence import recover_policy_passage
from university_api.pilot_disclosure_privacy import reviewed_delivery_clear, reviewed_text_clear
from university_api.pilot_question_intent import review_aspects

PROCEDURE = ("Submit the form referenced on the original notice for a subject-registration or class-schedule "
             "issue that falls within these FOIT criteria.")
CRITERIA = ("The academic team only processes these reasons: a timetable clash between registered subjects; "
            "an incorrect assigned module; insufficient registered subjects to meet credit hours; no active "
            "subject enrollment; an undecided specialization or track in Semester 1; or a change of "
            "specialization or track in Semester 1. The notice states processing takes 3 to 5 working days.")
PUBLIC_POLICY = {"s1": PROCEDURE, "s2": CRITERIA}
OBJECTIVES = {"a1": "Does this situation qualify?", "a2": "Required action, form or route?",
              "a3": "Processing time and unit?"}


def finalize(rows, *, evidence=PUBLIC_POLICY, language="ar", aspects=OBJECTIVES):
    bindings = {alias: (f"asset-v1-p1-{alias}",) for alias in evidence}
    spans = {alias: review_span_id(alias, 1, text, location=("asset", 1), bindings=bindings[alias])
             for alias, text in evidence.items()}
    verdict = {"aspects": [
        {"id": key, "state": "supported", "text": text,
         "citations": [spans.get(alias, "p" + "0" * 12) for alias in cited]}
        for key, text, *cited in rows
    ]}
    return reviewed_answer(verdict, (), evidence, bindings, language, aspects=aspects, span_ids=spans)


@pytest.mark.parametrize("blocked", [
    "اسم الطالب: هناء المثال. يستغرق الطلب من ٣ إلى ٥ أيام عمل.",
    "راجِع الدكتور سامر ثم امسح رمز الاستجابة لتقديم الطلب.",
    "يستغرق الطلب من ثلاثة إلى خمسة أيام عمل. راسل hidden@example.invalid.",
    "تُعالَج الطلبات خلال ٣ إلى ٥ أيام عمل، رمز التحقق ١٢٣٤٥٦.",
    "أرفق هذا الملف [3] لتسريع معالجة الطلب.",
    "يمكنك تقديـم الطلب عبر الاستمارة. رقم الطالب: ٠١٢٣٤٥٦٧٨.",
])
def test_varied_rejected_wording_recovers_whole_source_without_reusing_rejected_text(blocked):
    rows = [("a1", blocked, "s2"), ("a2", blocked, "s1"), ("a3", blocked, "s2")]
    (text, ids), checks = finalize(rows)
    assert not checks and ids == ("asset-v1-p1-s2", "asset-v1-p1-s1")
    assert "تعارض في الجدول بين مقررات مسجّلة" in text
    assert text.count("الفصل الدراسي الأول") == 2 and "لا يعالج الفريق الأكاديمي إلا" in text
    assert "النموذج المشار إليه في الإعلان الأصلي إذا" in text
    assert text.count("من 3 إلى 5 أيام عمل") == 1 and "لم أتمكن" not in text
    assert all(secret not in text for secret in (blocked, "هناء", "سامر", "@", "١٢٣٤٥٦", "<", "[3]"))


@pytest.mark.parametrize("kind,mode,minimum,maximum", [
    ("registration", "working", 2, 8), ("appeal", "calendar", 10, 12), ("renewal", "working", 7, 9),
])
def test_localized_ranges_and_request_category_come_from_complete_source(kind, mode, minimum, maximum):
    source = f"All {kind} requests are processed within {minimum}–{maximum} {mode} days."
    answer = recover_policy_passage(source, "ar")
    assert answer and f"من {minimum} إلى {maximum}" in answer
    assert ("أيام عمل" if mode == "working" else "تقويمياً") in answer
    assert recover_policy_passage(source + " Except during the semester break.", "ar") is None
    assert recover_policy_passage(source.replace(" days.", " days, except during the semester break."), "ar") is None


@pytest.mark.parametrize("unsupported", [
    "Requests will be considered only when the faculty has published the relevant form.",
    CRITERIA.replace(" in Semester 1; or", " after Semester 1; or"),
    PROCEDURE + " Do not apply during the examination period.",
])
def test_unknown_cited_condition_is_reported_instead_of_dropped_from_recovery(unsupported):
    sent = "يمكن تجديد إعارة المكتبة لمدة ١٤ يوماً."
    evidence = {"s1": "Students may renew a library loan for 14 days.", "s2": unsupported}
    (text, ids), checks = finalize(
        [("a1", sent, "s1"), ("a2", "اسم الطالب: هناء.", "s2")], evidence=evidence,
    )
    assert not checks and ids == ("asset-v1-p1-s1",)
    assert text.startswith(sent + " [1]") and "لم أتمكن من تأكيد الإجراء المطلوب" in text
    assert "هناء" not in text


def test_cross_source_witness_is_never_used_for_recovery():
    assert finalize([("a1", "عنوان المنزل: واقع خاص.", "foreign")]) == (None, ("source_binding",))
    assert finalize([("a1", "اسم الطالب: هناء.", "s1")],
                    evidence={"s1": "Student name: Hanan Example. Students must submit the form."}) == (
        None, ("privacy_claim",)
    )


@pytest.mark.parametrize("title,other_title", [
    ("Faculty of Information Technology", "Faculty of Information Technology Hanan"),
    ("Office of Academic Services", "Office of Academic Services Hanan"),
    ("Department of Applied Sciences", "Department of Applied Sciences Hanan"),
])
def test_contextual_units_preserve_public_titles_and_reject_appended_names(title, other_title):
    source = f"Students must submit the form to the {title}."
    for prefix in ("قدّم الطلب إلى ", "يمكنك تقديم الطلب إلى ", "يمكن للطلاب تقديم طلب إلى "):
        assert reviewed_text_clear(prefix + title + ".", sources=[source], language="ar")
        assert not reviewed_text_clear(prefix + other_title + ".", sources=[source], language="ar")


@pytest.mark.parametrize("text", [
    "اسم الموظف: سميرة المثال.",
    "رقم الطالب: ١٢٣٤٥٦.",
    "رقم جواز الطالب 12345678.",
    "اسم الطالب هناء المثال.",
    "بيانات شخصية.",
    "رمز التحقق ١٢٣٤٥٦.",
    "راسل sara@example.invalid.",
    "اثنان ثلاثة أربعة خمسة ستة سبعة.",
])
def test_direct_protections_also_apply_to_joined_delivery(text):
    assert not reviewed_delivery_clear(text)


def test_real_question_aspects_still_cover_eligibility_form_and_duration():
    assert list(review_aspects("add drop | FOIT | Processing time. Timetable clash. Procedure. Permission. "
                               "Subjects. Timetable.").values()) == list(OBJECTIVES.values())
