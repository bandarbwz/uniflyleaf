"""Build a source-verified, reviewed initial handbook knowledge collection."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from pypdf import PdfReader

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root", type=Path, default=Path.cwd())
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
ROOT = args.root
OUT = args.output
if OUT.exists():
    raise SystemExit("Refusing to overwrite existing knowledge output.")
SOURCE = "131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf"
EXPECTED = "ef932fdd8cc0e9a014e3b6a5b8e1de25c7b24c940b253d760a8bb513cf0c9cd8"
pdf = ROOT / "references" / SOURCE
if hashlib.sha256(pdf.read_bytes()).hexdigest() != EXPECTED:
    raise RuntimeError("Source PDF checksum mismatch.")
pages = [
    {"pdf_page": i, "printed_page": str(i), "text": re.sub(r"\s+", " ", p.extract_text()).strip()}
    for i, p in enumerate(PdfReader(pdf).pages, 1)
]
if len(pages) != 59:
    raise RuntimeError("Unexpected source page count.")
cards = []


def evidence(page, start, end):
    """Retain exact normalized text and offsets, including the end marker."""
    text = pages[page - 1]["text"]
    left = text.index(start)
    right = text.index(end, left) + len(end)
    return {
        "pdf_page": page,
        "printed_page": str(page),
        "start": left,
        "end": right,
        "quote": text[left:right],
    }


def card(key, title, questions, terms, text, refs, status="answer", guard=False):
    """Only explicitly reviewed cards can be selected for a user response."""
    cards.append(
        {
            "id": key,
            "title": title,
            "questions": questions.split("|"),
            "topic_terms": terms.split("|"),
            "response": text,
            "status": status,
            "priority_guard": guard,
            "evidence": refs,
            "review_status": "reviewed",
            "audience": "As scoped in the cited international student handbook passage",
        }
    )


card(
    "calendar",
    "Normal academic semesters",
    "Which months do semesters start?|How many semesters are there each academic year?|What are the normal semester months?",
    "semester|semesters|academic year",
    "The handbook lists three normal semesters: January, May and September. The academic schedule is subject to amendment; it does not establish an exact current start date.",
    [evidence(5, "2. Academic Calendar", "*Subject to amendment")],
)
card(
    "entry",
    "Programme entry requirements",
    "What are the admission entry requirements?|What qualifications do I need to apply for a programme?",
    "admission|entry|qualifications",
    "Which programme are you applying for? The handbook says entry requirements differ by programme and directs applicants to the university website or counsellor for the exact requirements. It does not give a universal threshold here.",
    [evidence(5, "3. Entry Requirement", "Nursing Board Malaysia, etc.).")],
    "clarification",
)
card(
    "apel",
    "APEL admission",
    "What is APEL?|Who can apply for APEL?|Can international students use APEL?",
    "apel",
    "APEL recognises learning gained through formal, non-formal and informal experience. This handbook restricts the provision to Malaysian nationals, requires MQA assessment, and says eligibility does not guarantee admission. Professional programmes retain their professional-body requirements.",
    [evidence(6, "APEL is an accepted", "respective professional bodies.")],
)
card(
    "registration",
    "Semester subject registration",
    "When do I register subjects each semester?|How many credit hours can full time or part time students register?|What is the late subject registration penalty?",
    "register|registration|credit hours",
    "Register and validate subjects in the first week of each semester. The handbook gives 12–18 credit hours for full-time students and 3–9 for part-time students; extra credit hours require the Dean's approval. It lists a RM100 penalty for missing new-semester subject registration. Separate academic-probation limits may apply.",
    [evidence(7, "Subject Registration", "Registration for the new semester.")],
)
card(
    "add-drop",
    "Adding and dropping subjects",
    "When can I add or drop a subject?|What is the add drop period?|What is the penalty fee for adding or dropping a subject?",
    "add|drop|dropping|adding",
    "Page 7 places adding/dropping subjects within the second week of the semester. Page 34 specifies the last working day of the add/drop period, a RM100-per-subject penalty after submitting the registration form to Registry, and 100% of the course fee for dropping after the period. Confirm the semester's actual dates with Registry.",
    [
        evidence(7, "Adding and Dropping Subject", "second (2) weeks of the semester."),
        evidence(34, "7.0 ADD/DROP", "100% of the course fee."),
    ],
)
card(
    "subject-withdrawal-conflict",
    "Conflicting subject-withdrawal timing",
    "When can I withdraw from a subject?|What does W withdrawal mean?|Does withdrawing affect GPA?",
    "withdraw|withdrawal|withdrawing",
    "I cannot give one reliable subject-withdrawal deadline: page 7 says after the first week until revision week, while pages 11 and 13 say after the fourth week until revision week. Confirm the applicable timing with the university. Page 7 says subject fees must still be settled; pages 11 and 13 say W is excluded from GPA.",
    [
        evidence(7, "Withdrawing from Subjects", "fees for the said subject."),
        evidence(11, "2. W (Withdrawal)", "not be calculated in the GPA."),
        evidence(13, "2. W (Withdrawal)", "not be calculated in the GPA."),
    ],
    "unsupported",
    True,
)
card(
    "deferment",
    "Deferment limits and timing conflict",
    "How long can I defer my studies?|When can I apply for deferment?|What are the deferment rules?",
    "defer|deferment|deferred|leave of absence",
    "The handbook states a maximum of two consecutive deferred semesters and six semesters overall; international students need a valid reason. I cannot confirm one application window: pages 6/16 say only two weeks after registration week, whereas page 34 discusses a financial condition before week 2. Ask the university to clarify the applicable procedure.",
    [
        evidence(6, "4. Deferment of Study", "courses offered."),
        evidence(34, "11.0 LEAVE OF ABSENCE/DEFERMENT", "100% of the course fee."),
    ],
    "unsupported",
    True,
)
card(
    "attendance",
    "Class attendance requirement",
    "What is the minimum class attendance?|What documents support my absence?|Do I need a medical certificate for absence?",
    "attendance|absence|absent|medical certificate",
    "The handbook expects attendance at a minimum of 85% of all classes. Absences must be substantiated with supporting documents, medical certificates or their equivalent.",
    [evidence(16, "17. Attendance", "medical certificates or their equivalent.")],
)
card(
    "renewal",
    "Student-pass renewal",
    "When should I renew my student pass?|Where do I submit my visa renewal application?|What GPA and attendance are needed for student pass renewal?",
    "student pass|visa|renewal|renew",
    "Submit the renewal application at least three months before the student pass expires to the Visa Unit: One Stop Centre, Level M, Block A, Petaling Jaya, or One Stop Centre, Ground Floor, Cyberjaya campus. The handbook says renewal will not be supported for poor class attendance or academic results below GPA 2.0. This is the supplied handbook's guidance, not confirmation of current immigration requirements.",
    [evidence(18, "When and where", "Academic result below GPA 2.0")],
)
card(
    "programme-change",
    "Changing programme",
    "Can I change my programme?|Can grades transfer when changing programme?|Do international students need a new visa when changing programme?",
    "change programme|changing programme|change program|changing program",
    "Students may apply to change programme. Relevant previous-subject grades may transfer and count towards GPA/CGPA with the respective School's approval. International students must file a new complete application and reapply for the student visa.",
    [evidence(16, "15. Change Program", "reapply for the Student Visa.")],
)
card(
    "graduation",
    "Graduation context",
    "What are the graduation requirements?|How many credits do I need to graduate?|What CGPA is required for graduation?",
    "graduation|graduate|graduating",
    "Which programme and study level are you asking about? Page 18 distinguishes undergraduate and postgraduate requirements. It requires the undergraduate programme's minimum credits but gives no universal credit total. A programme-specific answer needs the relevant programme requirements.",
    [evidence(18, "21. Graduating", "Structure III – Degree by Coursework")],
    "clarification",
)
card(
    "probation",
    "Academic probation depends on study level",
    "How many credits can I register on academic probation?|What happens if my CGPA is low?|What is academic probation?",
    "probation|academic standing|cgpa",
    "Are you an undergraduate or a postgraduate student, and which postgraduate structure applies? The cited passages give different probation credit limits: 9 for undergraduate students and 6 for postgraduate Structures II/III. I need that context before applying a limit to you.",
    [
        evidence(11, "Academic Probation", "continue in Satisfactory Academic Standing."),
        evidence(13, "Structure II & III", "continue in Satisfactory Academic Standing."),
    ],
    "clarification",
)
card(
    "appeal",
    "Assessment remarking appeal",
    "How do I appeal my examination grade?|When can I apply for remarking?|What is the remarking appeal deadline?",
    "remarking|re marking|appeal",
    "The handbook says to complete the “Appeal on Examination Grade” form and apply to the Registry Department within seven days after final examination results are announced. The decision after review is final.",
    [evidence(13, "Appeals for Re-marking of Assessment", "considered final.")],
)
card(
    "exemption",
    "Credit exemption application",
    "How do I apply for credit exemption?|When is the credit exemption deadline?|What documents and fees are needed for credit exemption?",
    "credit exemption|exempt",
    "Page 35 says first-year students apply in Semester 2, once during their study, by the second Friday of Semester 2. Obtain the form from Admissions and submit it to the Faculty with RM50 per subject (non-refundable), the syllabus and marking system, and a copy of the relevant qualification. After acceptance, a separate non-refundable exemption fee is due: 40% of the subject fee or the exam fee, whichever is higher. The policy in force when the claim is submitted applies.",
    [evidence(35, "CREDIT EXEMPTION FEE", "time you submit your claim.")],
)
card(
    "refund-conflict",
    "Refund scope and conflicting provisions",
    "Can I get a tuition fee refund?|What is the refund amount?|How do refunds work?",
    "refund|refundable|refunded",
    "I cannot promise a refund amount or eligibility from this handbook alone. Pages 29–32 distinguish student status, year and programme, and contain a no-refund table alongside percentage-refund tables with unclear overlap. Confirm your case with the university's Finance/Bursar office. Page 32 mentions the online refund form in the Student Portal.",
    [
        evidence(29, "Foreign students who have not completed", "not entitled to any refund."),
        evidence(30, "2.4 Refund Policy", "Table B – New Student"),
        evidence(32, "In order to expedite", "via the Student Portal."),
    ],
    "unsupported",
    True,
)
card(
    "iep-fee",
    "IEP fee is not specified",
    "How much does the intensive English programme cost?|What is the IEP fee?",
    "iep|intensive english",
    "The handbook refers the Intensive English Programme fee to the separate Foreign Students Fee Structure; it does not give the exact IEP amount in this passage.",
    [evidence(33, "6.0 INTENSIVE ENGLISH PROGRAMME", "Table of Foreign Students Fee Structure.")],
    "unsupported",
)
card(
    "matric-card",
    "Lost matric-card replacement",
    "How much is a lost student matric card replacement?|What if my student card is stolen?",
    "card",
    "The handbook lists RM50 for replacing a lost or misplaced matric card, or RM20 when a police report proves theft.",
    [evidence(38, "23.0 MATRIC CARD REPLACEMENT", "for each replacement.")],
)
card(
    "library",
    "Library overdue and replacement charges",
    "What is the overdue library fine?|When are library borrowing privileges suspended?|What happens if I lose a borrowed library book?",
    "library|borrowed|borrowing",
    "For the Open Collection, the handbook lists RM1 per overdue day. Borrowing is suspended at RM10 or more in charges, including unpaid bills and accumulating overdue charges. A lost or damaged borrowed item incurs its price, a RM30 processing fee and any outstanding fines.",
    [evidence(37, "21.0 LIBRARY FINES", "Any outstanding fines")],
)
card(
    "hostel-visitors",
    "Hostel visiting restrictions and timing ambiguity",
    "Can visitors visit my hostel?|Can my family stay overnight in the hostel?|What are hostel visiting hours?",
    "visitor|visitors|visit|visiting|family",
    "Page 55 restricts visitors to close family, requires registration with hostel management/warden, allows at most three visitors if necessary, and forbids overnight stays. The timing is unclear: it says registration day only but also lists weekend visiting hours. Confirm permitted visit dates and times with the warden before arranging a visit.",
    [evidence(55, "7. VISITORS", "2 hours per visit at night.")],
    "unsupported",
    True,
)
card(
    "hostel-pets",
    "Pets in the hostel",
    "Can I keep a pet in the hostel?|Are animals allowed in student accommodation?",
    "pet|pets|animals",
    "The handbook prohibits keeping animals, including pets, in the hostel.",
    [evidence(53, "Students are NOT ALLOWED to:", "Keep animals, including pets.")],
)
card(
    "hostel-curfew",
    "Hostel hours and returning late",
    "What is the hostel curfew?|Can I return late to the hostel?|What time does the hostel close?",
    "hostel|curfew",
    "The handbook lists hostel hours of 8 am–10 pm Monday–Friday and 8 am–11 pm Saturday–Sunday. Returning later requires the warden's approval. For an emergency causing a late return, inform the warden and provide a supporting letter or documentation.",
    [
        evidence(52, "HOSTEL TIME", "11.00 PM"),
        evidence(53, "Students must get approval", "documentation is required."),
    ],
)
card(
    "hostel-complaint",
    "Reporting hostel problems",
    "How do I lodge a hostel complaint?|Who do I report damaged hostel furniture to?|Where do I report lost belongings in the hostel?",
    "hostel|warden",
    "Lodge a complaint verbally or in writing with the hostel management office or directly with the hostel warden. Formal reports can be made in writing to either. The handbook includes loss/damage of appliances or furniture and lost personal belongings among reportable issues.",
    [
        evidence(56, "11. HOW TO LODGE A COMPLAINT", "directly to the hostel warden."),
        evidence(56, "12. REPORT", "directly to the hostel warden."),
    ],
)
card(
    "hostel-exit",
    "Leaving hostel after studies",
    "How do I leave the hostel after graduation?|Do I need a hostel exit form?|Can I move out of the hostel after withdrawal?",
    "hostel|exit form|move out",
    "On graduation or withdrawal, complete the Hostel Exit form and submit it to the warden. The handbook requires approval from hostel management or the warden before leaving or withdrawing from the hostel unit.",
    [evidence(57, "16. CESSATION OF STUDIES", "possible.")],
)
card(
    "hostel-utilities",
    "Hostel water and electricity",
    "Who pays for hostel water and electricity?|Are hostel utilities paid by residents?",
    "utilities|electricity|water",
    "The handbook says residents of the unit bear utility costs, effective from the May 2012 intake onwards. It advises conserving water and electricity and switching appliances and faucets off when the unit is vacant.",
    [evidence(56, "14. USAGE OF UTILITIES", "during weekends).")],
)
card(
    "hostel-cleaning",
    "Hostel cleaning schedule",
    "How often must we clean the hostel?|Does my hostel unit need a duty roster?",
    "clean|cleaning|cleanliness|roster",
    "Every unit must have a duty roster. The handbook requires cleaning at least twice weekly, on Monday and Thursday, and disposing of rubbish in the common bin every day.",
    [evidence(52, "3. CLEANLINESS", "unit does not meet the required level.")],
)
card(
    "hostel-activities",
    "Hostel group activity approval",
    "Can I hold a birthday party in the hostel?|How do I get approval for hostel group activities?",
    "birthday|party|activities|activity",
    "Group activities such as feasts, birthday celebrations and group holidays require written approval from management, the hostel supervisor or warden. Apply seven days before the activity.",
    [evidence(55, "8. GROUP ACTIVITIES", "date of the activity.")],
)

OUT.mkdir(exist_ok=True)
bundle = {
    "schema_version": 1,
    "knowledge_version": "handbook-v1",
    "source": {
        "source_id": "cityu-handbook-v5",
        "filename": SOURCE,
        "sha256": EXPECTED,
        "version": "v5.10122025",
        "page_count": 59,
        "current_applicability_verified": False,
    },
    "pages": pages,
    "cards": cards,
}
raw = (json.dumps(bundle, ensure_ascii=False, indent=2) + "\n").encode()
(OUT / "handbook-v1.json").write_bytes(raw)
(OUT / "manifest.json").write_text(
    json.dumps(
        {
            "schema_version": 1,
            "bundle": "handbook-v1.json",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "source_sha256": EXPECTED,
            "card_count": len(cards),
            "page_count": 59,
        },
        indent=2,
    )
    + "\n"
)
print("Created", len(cards), "reviewed cards and", len(pages), "source pages")
