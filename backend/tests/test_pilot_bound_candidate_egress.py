"""Source-bound exceptions to private-candidate screening must remain anonymous."""
import pytest

from university_api.pilot_disclosure_privacy import candidate_clear, passages_clear


CREDIT = "Students are allowed to register for more credit hours in a semester, subject to approval from the Dean."
LOAN = "A library loan must be approved by the university committee."
LAB = "Students must obtain approval from the laboratory for equipment bookings."
TIME = "The academic team only processes timetable clashes between registered subjects. Processing takes 3 to 5 working days."


def test_public_authority_remains_anonymous_when_purpose_follows():
    assert passages_clear([CREDIT])
    candidate = "You must obtain approval from the Dean to register for more credit hours."
    assert candidate_clear(candidate, source=CREDIT)
    assert not candidate_clear(candidate, source=LOAN)
    assert not candidate_clear(candidate)


def test_unrelated_institutional_role_and_ordinary_controlled_language():
    assert candidate_clear("You must obtain approval from the university committee to renew a library loan.", source=LOAN)
    assert candidate_clear("طلبات حجز المعدات معتمدة من المختبر.", source=LAB)


@pytest.mark.parametrize("candidate", [
    "You must obtain approval from the Dean Smith to register for more credit hours.",
    "You must obtain approval from the Dean to contact Zara.",
    "You must obtain approval from the Dean to contact dean@example.invalid.",
    "You must obtain approval from the Dean to contact 012-345-6789.",
    "You must obtain approval from the Dean to use student ID X12345678.",
    "You must obtain approval from Dean to register for more credit hours.",
    "Dean must obtain approval from the committee to register for more credit hours.",
])
def test_named_people_contacts_and_unbound_authority_stay_local(candidate):
    assert not candidate_clear(candidate, source=CREDIT)


def test_arabic_agreement_on_status_and_anonymous_processing_predicate():
    candidate = "تعارض جدول المواد المسجلة من الحالات المقبولة، وتستغرق المعالجة من ٣ إلى ٥ أيام عمل."
    assert candidate_clear(candidate, source=TIME)
    assert not candidate_clear(candidate + " أرسله إلى زينب.", source=TIME)
    assert not candidate_clear("الموظفة زينب وافقت على تسجيل المواد.", source=TIME)


REGISTRATION = (
    "Students may submit an application to change their registered subjects if the class schedules clash. "
    "Processing takes 4 to 6 working days."
)
FILE = "Students must upload a PDF document with the application form."
RENEW = "Students may renew a library loan for up to fourteen days."


@pytest.mark.parametrize("source,wording", [
    (REGISTRATION, "عند تعارض مواعيد المحاضرات، يمكنك تقديم طلب تعديل المواد."),
    (REGISTRATION, "يمكنك تقديم طلب تغيير المواد إذا تعارضت مواعيدها."),
    (RENEW, "يمكن للطلاب تجديد إعارتهم من المكتبة."),
    (LAB, "يجب الحصول على موافقة المختبر قبل حجز المعدات."),
    (LAB, "يجب أن تحصل على الموافقة قبل حجز المعدات."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days."),
    (FILE, "يجب تقديم طلب التسجيل بصيغة PDF."),
    (CREDIT, "You may register for more credit hours with the Dean’s approval."),
    (CREDIT, "You need the Dean's approval to register for more credit hours."),
])
def test_public_restatements_clear_only_with_their_bound_source(source, wording):
    assert passages_clear([source])
    assert candidate_clear(wording, source=source)
    assert not candidate_clear(wording)
    assert not candidate_clear(wording, source="A library loan must be returned within ten days.")


@pytest.mark.parametrize("source,wording", [
    (REGISTRATION, "يمكنك تقديم طلب تغيير المواد إذا تعارضت مواعيد زينب."),
    (REGISTRATION, "يمكنك تقديم طلب الموظفة زينب لتعديل المواد."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days. Student ID: X12345678."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days. د. سامر."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days. الاسم: نور."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days. demo@example.invalid"),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days. https://example.invalid/private"),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days. Authorization: Bearer abc0123456789"),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ calendar days."),
    (REGISTRATION, "يجب تقديم طلب التسجيل إلى working days."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working daysXYZ."),
    (REGISTRATION, "تستغرق معالجة الطلب من ٤ إلى ٦ working days\u202e."),
    (FILE, "يجب تقديم طلب التسجيل بصيغة PDF باسم علي."),
    (FILE, "يجب تقديم طلب التسجيل بصيغة StudentPortal."),
    (FILE, "يجب تقديم طلب التسجيل بصيغة PDF-A11119."),
    (CREDIT, "You need the Dean Smith's approval to register for more credit hours."),
    (CREDIT, "You need Dean's approval to register for more credit hours."),
    (CREDIT, "You need the Dean's approval from Pat to register for more credit hours."),
    (CREDIT, "You may register for more credit hours with the Dean's approval for Amina."),
    (LOAN, "You need the Dean's approval to register for more credit hours."),
    (RENEW, "يجب تسجيل اسم الطالبة نور لإعارتها من المكتبة."),
])
def test_phrase_or_public_unit_cannot_disclose_private_or_unbound_words(source, wording):
    assert not candidate_clear(wording, source=source)


def test_bounded_mixed_language_quantities_remain_available_to_the_independent_corrector():
    from university_api.pilot_answer_contract import inspect_answer_draft

    text = "تستغرق معالجة الطلب من ٤ إلى ٦ working days."
    candidate = {"text": text, "sources": ["s1"]}
    assert inspect_answer_draft({"claims": [candidate]}, {"s1": REGISTRATION}) == ((candidate,), "draft_valid")
    changed = {**candidate, "text": text.replace("٦", "٩")}
    assert inspect_answer_draft({"claims": [changed]}, {"s1": REGISTRATION}) == ((changed,), "draft_valid")
    assert not candidate_clear(text + " رقم الطالب: ١٢٣٤٥٦٧٨٩", source=REGISTRATION)
