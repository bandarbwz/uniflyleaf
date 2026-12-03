"""Local synthetic positive and negative cases for the egress privacy screen."""

from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from university_api.gemini_review import DYNAMIC_POLICY, DisclosureWithheld, approved_live_input
from university_api.pilot_disclosure_privacy import (
    bound_passages_clear, candidate_clear, passages_clear, restricted_document, reviewed_text_clear,
)


@pytest.mark.parametrize("source,language,answer", [
    ("The triangle in this puzzle is purple.", "en", "It is purple."),
    ("Students must book the laboratory before use.", "ar", "احجز المختبر مسبقًا قبل استخدامه."),
    ("Eligible students may receive a fee waiver after committee approval.", "ar",
     "قد تُعفى من الرسوم بعد موافقة اللجنة."),
    ("Students may renew a loan for two weeks.", "ar", "تقدر تمدد استعارة الكتاب لأسبوعين."),
    ("Students may request examination rechecking within three working days.", "ar",
     "إذا حاب تطلب إعادة تدقيق ورقة الامتحان، قدّم طلبك خلال ثلاثة أيام عمل."),
    ("You must submit the collection form.", "en", "You’ll need to submit the form."),
    ("The observatory uses its telescope to observe the planets.", "ar",
     "تُرصد الكواكب بواسطة المنظار في المرصد الفلكي."),
    ("Students must upload a PDF file with their application.", "ar", "أرفق ملف PDF مع طلبك."),
    ("Students may submit a form for a timetable clash between registered subjects. "
     "Processing takes three to five working days.", "ar",
     "نعم، إذا تزامن موعد مادّتين مسجّلتين، يمكنك تعبئة نموذج الإضافة والحذف. "
     "تستغرق معالجة الطلب عادةً من ثلاثة إلى خمسة أيام عمل."),
])
def test_reviewed_prose_accepts_general_lexical_forms_and_short_sentences(source, language, answer):
    assert reviewed_text_clear(answer, sources=[source], language=language)


@pytest.mark.parametrize("answer", [
    "أرسل الطلب إلى سامر الحسن.", "شارك جدول مواعيد زينب مع نور.",
    "تُعفى نوال من الرسوم بعد موافقة اللجنة.", "يُرسَل الطلب إلى د. سارة.",
    "قدّم طلبك باسم الموظف أحمد.", "تواصل مع Amina Zephyr لمراجعة الملف.",
    "Call ١٢٣٤٥٦٧٨ لمعرفة الحالة.", "رقم الهاتف: صفر واحد اثنان ثلاثة أربعة خمسة.",
    "Use this URL https://example.invalid/private.", "Staff password: synthetic-test",
    "To proceed, contact user@example.invalid.", "Student ID: C123456.",
    "Please send the form to Amina Zephyr.", "Use the source [72].", "<script>submit()</script>",
])
def test_reviewed_prose_withholds_names_identifiers_markers_and_markup(answer):
    assert not reviewed_text_clear(answer, sources=["Students may submit a form."], language="ar")
from university_api.tenant_corpus import Chunk


PUBLIC = [
    "Students may submit a late assessment appeal within five working days.",
    "Students may request a new timetable correction within five business days.",
    "Eligible students must submit the registration form within three working days.",
    "Academic appeals may be submitted to the Examination Unit within 5 working days.",
    "The application fee is RM1,000 and students must pay within ten working days.",
    "The semester registration deadline is 14 October 2026.",
]


@pytest.mark.parametrize("text", PUBLIC)
def test_generic_novel_public_rules_can_pass_without_fixture_labels(text):
    assert passages_clear([text])
    assert candidate_clear(text)


@pytest.mark.parametrize("text", [
    "Students may ask Dr. Aster Zephyr about their registration next week.",
    "Students may ask Amina Zephyr about their registration next week.",
    "Amina Zephyr must submit the registration form within five working days.",
    "Students may ask amina zephyr about their registration next week.",
    "Students may email firstname.lastname＠example.invalid about the registration form.",
    "Students may email firstname at example dot invalid to submit the registration form.",
    "Students may call (012) 345 6789 to ask about the registration form.",
    "Students may text ٠١٢٣٤٥٦٧٨٩ for help with registration.",
    "Students may provide student ID S12345678 with the registration form.",
    "Students must submit the registration form for Full Name: Aster Zephyr.",
    "Students may apply under date of birth: 2010-01-05.",
    "Students may request the medical record of an applicant.",
    "Students may use the login credential password: p4ssw0rd to submit the form.",
    "Students may submit the form using code one two three four five six.",
    "Students may submit the form at 12 Cedar Lane before registration.",
    "Students may use https://example.invalid/private to submit the registration form.",
    "Students may submit the form through foo\u200b＠example.invalid.",
    "Students may submit the form to аmina by the deadline.",  # Cyrillic confusable.
    "Pelajar perlu menghantar borang dalam tiga hari bekerja.",
    "学生应该于五天内提交注册表格。",
    "Πρέπει να υποβάλετε την εγγραφή μέσα σε πέντε ημέρες.",
    "Possibly available, according to a person.",
    "Applicants may apply for Exception Name: Bright Halcyon.",
    "john smith may submit the registration form within five working days.",
    "Mark must submit the registration form within five working days.",
    "My name is Mark and I must submit the registration form.",
])
def test_contacts_identifiers_entries_and_uncertainty_stay_local(text):
    assert not passages_clear([text])
    assert not candidate_clear(text)


@pytest.mark.parametrize("value", (None, {}, 1, "", " ", [], ['a']*7, ["x"*2401], [None]))
def test_incomplete_invalid_or_overbound_input_is_withheld(value):
    assert not passages_clear(value)
    assert not candidate_clear(value)


def test_whole_batch_must_pass_without_stripping_the_sensitive_context():
    assert passages_clear(PUBLIC)
    assert not passages_clear([PUBLIC[0], "Students may call +60 123 456 789 to submit their forms."])
    assert not passages_clear(PUBLIC+PUBLIC[:1])


def test_known_arabic_policy_can_be_reviewed_but_no_names_mixed_text_or_records():
    value="يجب تقديم طلب التسجيل خلال خمسة أيام عمل."
    assert candidate_clear(value)
    assert not passages_clear([value])
    for text in ("يمكن للطالب تقديم الطلب إلى الدكتور سامر الحسن اليوم.",
                 "يجب تقديم طلب التسجيل الخاص بالطالب سامر الحسن.",
                 "يمكن تقديم طلب التسجيل عبر العنوان demo@example.invalid.",
                 "يجب تقديم طلب التسجيل خلال خمسة أيام عمل. Alice",
                 "يجب تقديم طلب التسجيل: رقم الطالب: ١٢٣٤٥٦٧٨."):
        assert not candidate_clear(text)


def test_private_document_markers_hold_even_when_selected_excerpt_looks_public():
    assert restricted_document("Confidential faculty memorandum", PUBLIC)
    assert restricted_document("Faculty report", [PUBLIC[0], "INTERNAL USE ONLY"])
    assert restricted_document("Faculty report", [PUBLIC[0], "CONFIDENTIAL"])
    assert restricted_document("FOIT Head of Programme Contacts", PUBLIC)
    assert restricted_document("HOP instructions", [PUBLIC[0], "+60 11 222 3333"])
    assert restricted_document("Student appeal records", [PUBLIC[0], "Student ID: S123456789"])
    assert restricted_document("Individual assessment record", [PUBLIC[0], "Full name: Synthetic Example"])
    assert not restricted_document("Public assessment policy", [PUBLIC[0], "Full name: Synthetic Example"])
    assert not passages_clear(["All students must submit the form with full name: Synthetic Example."])
    assert restricted_document("Orientation", [PUBLIC[0], "api_key = no-real-key-123"])
    assert restricted_document("Orientation", [])
    assert restricted_document("Orientation", ["\x00"])


def test_general_handbook_not_restricted_by_footer_blank_form_or_term_student():
    contents=[*PUBLIC,"Public University general switchboard: +60 12 333 4444", "Student ID: _______",
              "Instructions on creating a secure password for the student portal."]
    assert not restricted_document("Student Handbook", contents)
    assert not passages_clear([contents[-3]])
    assert not passages_clear([contents[-1]])


@pytest.mark.parametrize("text", [
    "Pottery studios may be reserved for no more than three hours.",
    "Telescope bookings are available through the observatory desk.",
    "Telescope bookings may be requested by graduate students.",
    "Students may reserve equipment for the astronomy workshop using the library form.",
    "Aquarium workshops may be reserved during university orientation.",
])
def test_bundled_lexicon_allows_new_public_topics_without_source_specific_words(text):
    assert passages_clear([text])
    assert candidate_clear(text)


def test_general_handbook_can_describe_privacy_without_holding_every_page():
    statement="Student consent applies to handling confidential personal records."
    assert not restricted_document("General University Handbook", [PUBLIC[0], statement, PUBLIC[1]])
    assert not passages_clear([statement])


def test_pdf_layout_controls_in_one_page_do_not_classify_the_entire_handbook():
    extracted = "Students may submit\u200b the registration form during working hours."
    assert not restricted_document("General University Handbook", [PUBLIC[0], extracted, PUBLIC[1]])
    assert not passages_clear([extracted])
    assert restricted_document("University Document", ["Internal Use O\u200bnly", extracted])


def managed(text, *, source_id="title", university="university", document="doc", version=2, page=4,
            external_restricted=False):
    return Chunk(university, document, version, source_id, page, "Synthetic Policy", "test",
                 source_id, "deadline", (text,), "managed_pdf", external_restricted)


@pytest.mark.parametrize(("heading", "body"), [
    ("Registration deadlines:", "Eligible students must submit the registration form within five working days."),
    ("Telescope booking requirements:", "Telescope bookings may be requested by graduate students for research, if equipment is available."),
    ("Pottery studio rules:", "Students may reserve a pottery studio for three hours."),
])
def test_explicit_public_heading_requires_related_clear_prose_on_same_immutable_page(heading, body):
    title = managed(heading)
    paragraph = managed(body, source_id="paragraph")
    assert not passages_clear([heading])
    assert not candidate_clear(heading)
    assert not bound_passages_clear([title], "en")
    assert bound_passages_clear([paragraph], "en")
    assert bound_passages_clear([title, paragraph], "en")
    assert bound_passages_clear([paragraph, title], "en")


@pytest.mark.parametrize("changes", [
    {"university_id": "second university"}, {"document_id": "second document"}, {"version": 3},
    {"page": 5}, {"external_restricted": True}, {"kind": "event"},
])
def test_heading_cannot_borrow_a_rule_from_wrong_tenant_version_page_or_nonmanaged_text(changes):
    title = managed("Telescope booking deadlines:")
    paragraph = managed("Telescope bookings are available through the observatory desk.", source_id="paragraph")
    assert not bound_passages_clear([title, replace(paragraph, **changes)], "en")


@pytest.mark.parametrize("heading", [
    "Registration deadlines.",  # Not marked structurally.
    "Unless the registration deadline:", "Registration deadlines only:",
    "Except for registration deadlines:", "No registration deadline:",
    "Registration deadlines until April:", "Registration deadline within three working days.",
    "Amina Zephyr registration deadlines:", "Grant registration deadlines:",
    "Registration deadlines for Dr. Aster Zephyr:", "Registration deadlines +60 123 456 789:",
    "Registration deadlines ab@example.invalid:", "Student ID: S12345678",
    "Confidential registration deadlines:", "Unknownquostra registration schedule:",
    "Registration deadlines: if the form arrives before the due date",
    "Registration deadlines: call the Registry", "Student requirements:",
    "Rules and procedures:", "Registration Deadlines:",  # Unverified Title Case.
    "Pottery registration deadlines:",  # Not all substantive heading terms are corroborated.
])
def test_fragments_unsafe_unknown_or_unrelated_headings_do_not_receive_short_text_exemption(heading):
    rule = managed(PUBLIC[2], source_id="paragraph")
    assert not bound_passages_clear([managed(heading), rule], "en")


def test_approved_heading_does_not_hide_contacts_records_or_applicable_conditions():
    heading = managed("Registration deadlines:")
    body = managed(PUBLIC[2], source_id="paragraph")
    for text in (
        "Unless the applicant has a waiver.",
        "If the registration form is late:",
        "Student name: Synthetic Person.",
        "Students may call (012) 345 6789 to request a registration form.",
    ):
        assert not bound_passages_clear([heading, body, managed(text, source_id="other")], "en")
    assert not bound_passages_clear([heading, managed(PUBLIC[0], source_id="unrelated")], "en")
    complete = "If the result appears incorrect, students may submit a formal registration appeal."
    partial = "If the registration document is complete."
    assert bound_passages_clear([heading, managed(complete, source_id="complete")], "en")
    assert not bound_passages_clear([heading, body, managed(partial, source_id="partial")], "en")



def test_live_format2_receives_exact_group_with_original_ids_page_and_conditions(monkeypatch):
    models = {"groq": "openai/gpt-oss-120b", "gemini": "gemini-2.5-flash"}
    manifest = {"university_id": "university", "models": models, "source_disclosure_policy": DYNAMIC_POLICY}
    runtime = SimpleNamespace(manifest_format=2, university="university", models=models)
    settings = {"PILOT_ALLOW_LIVE_PROVIDERS": "true", "PILOT_PROVIDER_MODE": "live",
                "PILOT_GROQ_MODEL": models["groq"], "PILOT_GEMINI_MODEL": models["gemini"],
                "PILOT_APPROVED_PROVIDER_EVIDENCE": json.dumps(manifest)}
    for key, value in settings.items():
        monkeypatch.setenv(key, value)

    title = "Registration deadlines:"
    rule = "If registration opens early, students may still submit the form within three working days."
    question = "How soon can I submit my registration form after opening?"
    heading = managed(title)
    body = managed(rule, source_id="paragraph")
    args = ("en", None)
    package, abstract = approved_live_input("university", [heading, body], *args, question=question, live_run=runtime)
    assert abstract and abstract != question
    assert package == [
        {"source_id": "title", "pdf_page": 4, "text": title},
        {"source_id": "paragraph", "pdf_page": 4, "text": rule},
    ]
    with pytest.raises(DisclosureWithheld):
        approved_live_input("university", [heading, replace(body, version=3)], *args,
                            question=question, live_run=runtime)



@pytest.mark.parametrize(("caption", "rule"), [
    ("Library loans and telescope bookings.",
     "Students may request library loans and telescope bookings using the library form."),
    ("Assessment appeals and tuition refunds.",
     "Students may request assessment appeals and tuition refunds within five working days."),
    ("Studio reservations and attendance records reviews.", None),  # Inexact grammar/record label.
])
def test_two_topic_policy_caption_requires_the_exact_same_page_rule(caption, rule):
    title = managed(caption)
    approved = managed(rule or PUBLIC[2], source_id="rule")
    assert not passages_clear([caption]) and not candidate_clear(caption)
    assert not bound_passages_clear([title], "en")
    assert bound_passages_clear([title, approved], "en") is (rule is not None)
    assert not bound_passages_clear([title, replace(approved, page=5)], "en")


@pytest.mark.parametrize("caption", [
    "Loan renewals and fees.",  # Missing second modifier in the rule.
    "Unknownquostra loans and telescope bookings.",
    "Amina Zephyr loans and telescope bookings.",
    "Grant loans and telescope bookings.",
    "Private loans and telescope bookings.",
    "Student records and telescope bookings.",
    "Library loans and staff addresses.",
    "Library loans and telescope bookings for Dr. Aster Zephyr.",
    "Library loans and telescope bookings at +60 14 555 5678.",
    "Library loans and telescope bookings only.",
    "Library loans and telescope bookings if overdue.",
    "Library loans and telescope bookings unless exempt.",
    "Review loans and telescope bookings.",
    "Submit loans and telescope bookings.",
    "Library loans and telescope bookings?",
])
def test_caption_cannot_novel_disclose_person_data_commands_or_dangling_conditions(caption):
    paragraph = managed("Students may request library loans and telescope bookings using the library form.",
                        source_id="paragraph")
    assert not bound_passages_clear([managed(caption), paragraph], "en")


@pytest.mark.parametrize("text,source,expected", [
    ("يجب تقديم طلب التسجيل خلال خمسة أيام عمل.", PUBLIC[0], None),
    (PUBLIC[0], PUBLIC[0], None),
    ("", PUBLIC[0], "privacy_text_shape"),
    ("申请课程", PUBLIC[0], "privacy_script"),
    ("marker@example.invalid", None, "privacy_sensitive"),
    ("مراجعة الطلب.", PUBLIC[0], "privacy_arabic_shape"),
    ("يجب تقديم طلب التسجيل خلال خمسة أيام عمل. TEST", PUBLIC[0], "privacy_script"),
    ("يمكن طلب الحجز في الجامعة اليوم.", None, "privacy_arabic_source"),
    ("يجب تقديم طلب الحجز كامليغاً خلال سبعة أيام.", PUBLIC[0], "privacy_arabic_vocabulary"),
    ("من المواد في الجدول ومن الطلب.", PUBLIC[0], "privacy_arabic_policy_shape"),
    ("private synthetic surname Zephyrox", PUBLIC[0], "privacy_english_policy"),
])
def test_disclosure_stage_is_fixed_and_decisions_preserve_the_original_policy(text, source, expected, capsys):
    from university_api.pilot_provider_contract import ProviderFailure

    reasons = set()
    assert candidate_clear(text, source=source) is (expected is None)
    assert candidate_clear(text, source=source, denial_reasons=reasons) is (expected is None)
    assert reasons == ({expected} if expected else set())
    assert all(ProviderFailure("candidate_disclosure_withheld", diagnostic=value).diagnostic == value
               for value in reasons)
    assert ProviderFailure("candidate_disclosure_withheld", diagnostic="unsafe marker@example.invalid").diagnostic is None
    assert capsys.readouterr() == ("", "")


def test_all_withheld_claims_yield_only_stage_codes_without_source_or_candidate_details():
    from university_api.pilot_answer_contract import inspect_answer_draft

    sources = {"s1": PUBLIC[0]}
    draft = {"claims": [
        {"text": "مراجعة الطلب.", "sources": ["s1"]},
        {"text": "من المواد في الجدول ومن الطلب.", "sources": ["s1"]},
    ]}
    reasons = set()
    expected = (), "candidate_disclosure_withheld"
    assert inspect_answer_draft(draft, sources) == expected
    assert inspect_answer_draft(draft, sources, privacy_reasons=reasons) == expected
    assert reasons == {"privacy_arabic_shape", "privacy_arabic_policy_shape"}
    safe = {"text": "يجب تقديم طلب التسجيل خلال خمسة أيام عمل.", "sources": ["s1"]}
    draft["claims"].append(safe)
    sources["s1"] = "Students must submit the registration form within five working days."
    expected = (safe,), "draft_valid"
    assert inspect_answer_draft(draft, sources) == expected
    assert inspect_answer_draft(draft, sources, privacy_reasons=set()) == expected



def test_supplied_lexicon_is_verified_and_never_falls_back_to_system_words(monkeypatch):
    from io import BytesIO
    from university_api import pilot_disclosure_privacy as privacy

    assert {"commencement", "arrive", "additional"} <= privacy._local_lexicon()[0]
    assert {"maria", "ahmed"} <= privacy._local_lexicon()[1]
    monkeypatch.setattr(privacy.gzip, "open", lambda *args, **kwargs: BytesIO(b"tampered\n"))
    with pytest.raises(RuntimeError, match="Pinned privacy lexicon is unavailable"):
        privacy._read_pinned_english_words("en-common.txt.gz")
