"""Build-time RAG and privacy smoke test using local ONNX and synthetic sources only."""

import os
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from university_api.gemini_review import approved_live_input, prepare_answer_evidence
from university_api.pilot_disclosure_privacy import bound_passages_clear
from university_api.pilot_question_intent import review_aspects
from university_api.pilot_provider_contract import ProviderFailure
from university_api.tenant_corpus import Chunk, LANGUAGES, build_tenant_index, select_evidence

TENANT = "render-lexicon-smoke"
TITLE = "Example University International Student Handbook"


def passage(cid, page, position, text, document="published", title=TITLE, *, restricted=False):
    return Chunk(TENANT, document, 1, cid, page, title, "managed:" + document, cid,
                 "deadline", (text,) * len(LANGUAGES), "managed_pdf", restricted, position)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def main(require_linux):
    check(not require_linux or sys.platform == "linux", "Expected a Linux build environment.")
    check(os.environ.get("HANDBOOK_RUNTIME") == "onnx", "Expected hosted ONNX retrieval.")
    rows = (
        passage("entry", 20, 4, "Students who arrive within the first thirty minutes after the commencement of the examination will be allowed to take the examination."),
        passage("timing", 20, 5, "However, no additional time will be given to these students."),
        passage("restriction", 20, 7, "Students who arrive more than thirty minutes after the examination has commenced will not be allowed to take the examination."),
        passage("appeal", 21, 8, "Students may submit an examination appeal form within seven days."),
        passage("library", 22, 9, "The university library is open on weekdays during university terms."),
        passage("registration", 7, 10, "Adding and Dropping Subject Students may add or drop subjects within the fifth (5) week of the semester."),
        passage("processing", 29, 11, "The academic office processes add/drop requests within three working days."),
        passage("attendance", 16, 12, "Students are expected to attend a minimum of 77% of all classes."),
        passage("visa", 13, 13, "Visa students must achieve a minimum of 92% attendance."),
        passage("wrong-edition", 4, 0, "Students may arrive late for the examination without losing time.", "other-edition", "Example University Local Student Handbook"),
    )
    corpus = {c.id: c for c in rows}
    revisions = (("published", 1, "fixture"), ("other-edition", 1, "fixture"))
    index = build_tenant_index(TENANT, revisions, rows, True)
    store = SimpleNamespace(university=TENANT, university_display_name="Example University")
    by_page = {c.id: (c.document_id, c.version) for c in rows}

    def admit(_, ids):
        return set(ids) <= {"entry", "timing", "restriction", "library", "registration", "attendance"}

    runtime = SimpleNamespace(authorize_evidence=admit)
    cases = (
        ("What does the International Student Handbook say about arriving late to an exam? "
         "Will I get extra time to finish? Please cite the handbook page.", 20),
        ("According to the International Student Handbook, can I arrive late to the exam? Do I get more time?", 20),
        ("According to the International Student Handbook, what are the rules for arriving late to the examination?", 20),
        ("When is the library open? Please cite the corresponding section in the International Student Handbook.", 22),
        ("How long after the semester starts can I add or drop a subject? Please cite the page in the International Student Handbook.", 7),
        ("According to the International Student Handbook, when can I drop a subject during the semester?", 7),
        ("What proportion of classes do I need to attend as an international student at Example University? "
         "Please cite the exact PDF page in the International Student Handbook.", 16),
    )
    expected_ids = {20: {"entry", "timing", "restriction"}, 22: {"library"}, 7: {"registration"}, 16: {"attendance"}}
    for index_case, (question, page) in enumerate(cases, 1):
        evidence = select_evidence(TENANT, [True], {}, question, "", set(),
                                   owner_publications_only=True, prepared=(corpus, index))
        expected = expected_ids[page]
        check({c.id for c in evidence} == expected, f"Policy smoke case {index_case} returned incorrect evidence.")
        try:
            wire, intent = approved_live_input(TENANT, evidence, "en", None, question=question,
                                               application_runtime=runtime, store=store)
        except ProviderFailure as exc:
            raise RuntimeError(f"Policy smoke case {index_case} was withheld: {exc.code}.") from exc
        _, review, bindings = prepare_answer_evidence(wire, intent, "en", 768, "openai/gpt-oss-120b", by_page)
        check({item["pdf_page"] for item in review} == {page}, f"Policy smoke case {index_case} has invalid citations.")
        check({item for ids in bindings.values() for item in ids} == expected,
              f"Policy smoke case {index_case} lost evidence during packing.")
        if index_case <= 2:
            check("Is additional time available in this situation?" in review_aspects(intent).values(),
                  "Compound examination question lost the second review objective.")
        if page == 7:
            check(any("registration window" in objective for objective in review_aspects(intent).values()),
                  "Registration window was confused with processing time.")
        if page == 16:
            check(any("percentage" in objective for objective in review_aspects(intent).values()),
                  "The attendance question lost its requested percentage objective.")
    reviewed_forms = (
        (passage("devices", 24, 1, "Students must not bring a programmable calculator into the examination hall unless allowed by the Chief Invigilator."),
         "Can I bring a programmable calculator into the examination hall?"),
        (passage("student-pass", 25, 2, "Students should submit the application to the Visa Unit before their student pass expires."),
         "Where should I submit the application for student pass renewal?"),
        (passage("merit", 29, 3, "Merit Scholarship Terms and conditions: ● This scholarship only covers tuition fee and does not include equipment fees ● The student must maintain a minimum GPA of 3.10 each semester."),
         "Does the merit scholarship cover equipment fees?"),
    )
    for item, question in reviewed_forms:
        local_only = SimpleNamespace(authorize_evidence=lambda _, ids: ids == [item.id])
        wire, intent = approved_live_input(TENANT, (item,), "en", None, question=question,
                                          application_runtime=local_only, store=store)
        packed, _, _ = prepare_answer_evidence(wire, intent, "en", 768, "openai/gpt-oss-120b",
                                               {item.id: (item.document_id, item.version)})
        check(len(packed) == 1 and packed[0]["pdf_page"] == item.page
              and packed[0]["text"] == item.wording("en"), "Public form lost its original PDF binding.")
    blocked = (
        passage("named", 1, 1, "Student Maria Smith must arrive early for the examination."),
        passage("contact", 1, 1, "Students must contact staff at test@example.invalid to register."),
        passage("locked", 1, 1, rows[0].wording("en"), restricted=True),
        passage("named-exam", 1, 1,
                "Students must not bring a programmable calculator unless allowed by the Chief Invigilator Jane Doe."),
        passage("named-heading", 1, 1,
                "Maria Smith Dropping Subject Students may add or drop subjects within the fifth week of the semester."),
    )
    check(all(not bound_passages_clear((row,), "en") for row in blocked),
          "Privacy smoke test accepted a named, contact-bearing, or restricted passage.")
    print(f"HOSTED_POLICY_LEXICON_OK platform={sys.platform} runtime=onnx "
          f"variants={len(cases) + len(reviewed_forms)} negative_privacy={len(blocked)} provider_calls=0", flush=True)


if __name__ == "__main__":
    main("--require-linux" in sys.argv)
