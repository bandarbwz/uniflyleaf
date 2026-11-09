"""Trace the final selectable passages back to each substantive PDF page, offline."""

import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "ml/src")]
from university_api.grounded_chat import GroundedChat, passages
from university_api.hybrid_retrieval import HybridRetriever

# Page-specific development probes. Each anchor is a minimal source signal.
PROBES = """5|Where does the university describe its academic calendar?|calendar
6|Can prior work experience qualify me for admission?|APEL
7|When in the semester can I add a subject?|second
8|If the Dean accepts why I missed my final what happens?|Dean
9|For engineering undergraduates what mark range gets C minus?|45-49
10|How do credits affect cumulative GPA?|total credit hours
11|What does an incomplete grade mean for an undergraduate?|Incomplete
12|Who appoints a research student's supervisor?|Supervisor
13|Can I appeal my assessment for re-marking?|marking
14|If my overall undergraduate subject grade is F what do I repeat?|repeat
15|Can diploma credits carry over vertically towards a degree?|vertical
16|What does credit exemption mean for registration?|exemption
17|How long is a student pass normally valid for?|year
18|When should I submit my student pass renewal?|3 months
19|What must coursework degree students fulfill before conferral?|coursework
20|Can I apply for readmission after withdrawing from City U?|withdrawal
21|What should I check on the examination question paper?|correct question paper
22|What penalties apply for an academic offence?|penalty
23|What does the university code of ethics require?|ethics
24|Can students organize an activity in the university's name without permission?|permission
25|How does the university handle an accusation of student misconduct?|accused
26|How can I appeal a disciplinary committee decision in writing?|written appeal
28|Where are international tuition fee rates specified?|fee structure
29|What payment deadlines apply to local students?|local students
30|How long can a tuition refund take after finance notifies me?|6 months
31|Does the refund percentage change after classes start?|14 days
32|How can I submit a refund form online?|refund form
33|What happens if the university fails to start my course on the agreed date?|agreed start date
34|Does changing subjects after submitting the registration form incur a fee?|after the submission
35|Is there a charge for appealing for re-marking?|marking
36|What fee applies to credit transfers?|credit transfer
37|What is the daily library fine for an open collection book?|RM 1.00
38|What is the fee for replacing a lost matric card?|RM50
39|What SWIFT code is printed in the university payment instructions?|SWIFT
40|Which fees must international students pay upfront?|upfront
41|What happens to a Foundation scholarship if I do not continue to a degree?|Foundation
43|What types of disciplinary offences are minor or major?|Minor
44|What happens if I fail to attend a disciplinary hearing?|fails to attend
45|What grounds allow an appeal about misinterpretation of university rules?|misinterpretation
46|Does communicating with a student to cheat during an exam count as misconduct?|communicating
47|What is the disciplinary action for littering?|Littering
48|What does the offences table say about relationships with outsiders?|outsiders
49|What is the penalty for installing unauthorized software on a university computer?|software
50|What disciplinary action follows a criminal threat?|Criminal threat
51|Who qualifies for hostel placement?|registered students
52|Can I switch university hostels without permission?|switch hostels
53|Who approves a late return to the hostel?|approval from the warden
54|What happens when a hostel cleanliness offence is repeated?|repeated
55|When may visitors enter the hostel?|registration day
56|Who should receive a written complaint about hostel accommodation?|warden
57|What paperwork do residents need before moving out?|Hostel Exit
58|Does the university reserve the right to amend the handbook?|amend
59|What fees does the student undertake to pay in the signed declaration?|fees"""
META = {
    1: "Cover",
    2: "Contents",
    3: "Contents",
    4: "Academic divider",
    27: "Financial divider",
    42: "Disciplinary divider and heading",
}
reader = PdfReader(next((ROOT / "references").glob("*.pdf")))
search = HybridRetriever()
chat = GroundedChat(retriever=search)
questions = {int(n): (q, a) for n, q, a in (line.split("|") for line in PROBES.splitlines())}
assert set(questions) | set(META) == set(range(1, len(reader.pages) + 1))
rows = []
for page, original in enumerate(reader.pages, 1):
    text = " ".join(original.extract_text().split())
    if page in META:
        rows.append((page, META[page], "Structural page", "—"))
        continue
    question, anchor = questions[page]
    evidence, _ = chat.prepare(question, question)

    def matches(unit, anchor):
        return any(
            anchor.casefold() in " ".join(value.split()).casefold()
            for value in passages(unit).values()
        )

    hits = [u for u in evidence if u["pdf_page"] == page and matches(u, anchor)]
    present = any(u["pdf_page"] == page for u in evidence)
    result = "Anchor present" if hits else "Page only" if present else "Expected page missing"
    if not text:
        result = "PDF text unavailable"
    rows.append((page, question, result, anchor))
out = ROOT / "outputs/evaluation/hybrid-v3/handbook-page-audit.md"
count = sum(r[2] == "Anchor present" for r in rows)
out.write_text(
    "# Handbook coverage review\n\nThe local final-prompt path was exercised with one developer-written probe per substantive page. A match requires the expected page and a literal anchor in a selectable passage. Table probes only check text presence. Row alignment, full conditions, all policies on a page and generated answers require separate review. Other pages can legitimately repeat a rule.\n\n"
    + f"{count}/{len(questions)} expected page and anchor pairs reached selection. Six structural pages were inspected separately.\n\n| PDF page | Probe or page role | Packed evidence | Anchor |\n| --- | --- | --- | --- |\n"
    + "".join("| " + " | ".join(map(str, row)) + " |\n" for row in rows)
)
print(count, len(questions), out)
