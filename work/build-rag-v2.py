"""Build traceable source sections without changing the original PDF or baseline."""

import hashlib
import json
import re
from pathlib import Path

R = Path(__file__).resolve().parents[1]
K = R / "data/knowledge/handbook-v3/knowledge.json"
k = json.loads(K.read_text())
out = R / "data/knowledge/rag-v2"
out.mkdir(exist_ok=True)
# Boundaries are source headings, never generated question/answer templates.
bounds = {
    5: ["1. Academic Standard", "2. Academic Calendar", "3. Entry Requirement and APEL"],
    6: [
        "Accreditation of Prior Experiential Learning",
        "4. Deferment of Study",
        "5. Program Requirements",
    ],
    7: [
        "Subject Registration",
        "Adding and Dropping Subject",
        "Withdrawing from Subjects",
        "Types of Subjects",
    ],
    8: ["6. Performance Evaluation for Undergraduate Program"],
    10: ["Passing Grade for Module", "Grade Point"],
    11: ["Other Status", "3. Academic Standing", "Performance Evaluation for Postgraduate Program"],
    12: ["Structure II", "Structure III", "Other Status"],
    13: [
        "2. W (Withdrawal)",
        "3. AU (Audit)",
        "4. Academic Standing",
        "Appeals for Re-marking of Assessment",
        "9. Special Consideration and Supplementary Assessment",
    ],
    14: [
        "10. Readmission from Academic Suspension",
        "11. Repeating Subjects",
        "12. Dean’s List",
        "13. Credit Transfer",
    ],
    16: ["14. Credit Exemption", "15. Change Program", "16. Deferment of Study", "17.", "18."],
    17: ["19. Student Pass Renewal"],
    18: ["When and where to submit", "20. Law and Order", "21. Graduating"],
    19: ["22. Award of Degree", "23."],
    20: ["24. Examination Rules and Regulations"],
    21: ["25. Academic Offence"],
    22: ["Penalty"],
    23: ["26. Code of Ethics"],
    25: ["27. Procedures for Handling Student Disciplinary Cases"],
    26: ["28. IP Rights"],
    28: ["1. TUITION FEE", "2. PAYMENT TERMS"],
    30: ["2.4 Refund Policy"],
    33: ["3. PROCESSING FEE", "4.", "5.", "6."],
    34: [
        "7.0 ADD/DROP OF SUBJECTS",
        "8.0 REGISTERING SUBJECTS FROM OTHER PROGRAMMES",
        "9.0 CHANGE OF PROGRAMME",
        "10.0 LATE COURSE REGISTRATION",
        "11.0 LEAVE OF ABSENCE/DEFERMENT",
    ],
    35: [
        "13.0 SUPPLEMENTARY EXAMINATION/ASSESSMENT",
        "14.0 REPEAT OF SUBJECTS",
        "15.0 APPEAL FOR RE-MARKING",
        "16.0",
    ],
    36: ["17.0", "18.0"],
    37: [
        "19.0 LATE PAYMENT PENALTY",
        "20.0 ACADEMIC TRANSCRIPT",
        "21.0 LIBRARY FINES",
        "22.0 CHEQUE RETURNED PENALTY CHARGES",
    ],
    38: [
        "23.0 MATRIC CARD REPLACEMENT",
        "24.0 VALIDITY OF OFFER",
        "25.0 RENEWAL OF VISA",
        "26.0 INTERNATIONAL STUDENT",
    ],
    40: ["27.0"],
    41: ["Types of International Scholarship"],
    43: ["2.0", "3.0", "4.0"],
    44: [
        "5.0 PLEA OF GUILTY",
        "6.0 TRIAL PROCEEDINGS",
        "7.0 STUDENT’S EVIDENCE",
        "8.0 TRIAL REPORT",
        "9.0 APPEAL",
    ],
    45: ["10.0 PAYMENT OF FINES", "11.0 ACADEMIC OFFENCES"],
    51: ["1. HOSTEL PLACEMENT"],
    52: ["2. FACILITIES", "3. CLEANLINESS", "4."],
    53: ["Students are NOT ALLOWED to:", "There are three categories"],
    54: ["5.", "6."],
    55: ["7. VISITORS", "8. GROUP ACTIVITIES", "9. TRANSPORTATION", "10. COMPLAINTS"],
    56: [
        "11. HOW TO LODGE A COMPLAINT",
        "12. REPORT",
        "13. HOW TO LODGE A REPORT",
        "14. USAGE OF UTILITIES",
        "15. HOSTEL MANAGEMENT",
    ],
    57: ["16. CESSATION OF STUDIES", "17."],
    58: ["SPECIAL CLAUSE"],
}
units = []
missing = []
for p in k["pages"]:
    n = p["pdf_page"]
    t = p["text"]
    starts = []
    for anchor in bounds.get(n, []):
        pos = t.find(anchor)
        if pos < 0:
            missing.append([n, anchor])
            continue
        # Short numeric prefixes must begin a heading, not a number in prose.
        if len(anchor) < 6:
            continue
        starts.append((pos, anchor))
    starts = sorted(set(starts))
    body = re.search(r"\d+ \| P a g e\s*", t)
    start = body.end() if body else 0
    if not starts or starts[0][0] > start + 5:
        starts.insert(0, (start, "Page context / continuation"))
    for j, (a, title) in enumerate(starts):
        b = starts[j + 1][0] if j + 1 < len(starts) else len(t)
        if not t[a:b].strip():
            continue
        chapter = (
            "academic"
            if n < 27
            else "finance"
            if n < 42
            else "disciplinary"
            if n < 51
            else "hostel"
            if n < 59
            else "declaration"
        )
        units.append(
            {
                "id": f"u{n:02}-{j:02}",
                "pdf_page": n,
                "title": title,
                "chapter": chapter,
                "start": a,
                "end": b,
                "quote": t[a:b],
                "kind": "section",
                "related": [],
                "warnings": [],
            }
        )
# Long prose sections get exact sentence-boundary child spans with parent context.
# Do not split financial/disciplinary tables into falsely independent numeric rows.
parents = list(units)
for u in parents:
    if len(u["quote"].encode()) <= 1900 or u["pdf_page"] in {9, 29, 30, 31, 47, 48, 49, 50}:
        continue
    text = u["quote"]
    starts = [0] + [m.end() for m in re.finditer(r"[.;]\s+(?=[A-Z(•●])", text)] + [len(text)]
    a = 0
    for b in starts[1:]:
        if b - a < 650 and b != len(text):
            continue
        if b - a <= 1500:
            child = dict(
                u,
                warnings=[],
                id=u["id"] + "c" + str(a),
                start=u["start"] + a,
                end=u["start"] + b,
                quote=text[a:b],
                parent=u["id"],
                parent_context=text[: min(len(text), 400)],
                kind="section_excerpt",
            )
            units.append(child)
        a = b
# Structured, visually reviewed table rows supplement (never replace) exact page evidence.
labels = {
    "undergraduate": "Foundation, Diploma and Bachelor (general)",
    "engineering": "Bachelor of Mechanical/Civil Engineering (Hons) and Diploma in Nursing",
    "architecture": "Bachelor of Science (Hons) Architectural Design",
    "master": "Master by coursework",
    "dba": "DBA/EdD",
}
for name, table in k["grade_tables"].items():
    lines = []
    for grade, lo, hi, point in table:
        status = (
            (
                "Fail Level 1"
                if grade == "MF"
                else "Fail Level 2"
                if grade == "F"
                else "Pass or better"
            )
            if name == "architecture"
            else (
                "Fail (repeat paper)"
                if name == "engineering" and lo < 50
                else "Fail"
                if (name == "undergraduate" and lo < 40)
                or (name == "master" and lo < 60)
                or (name == "dba" and lo < 70)
                else "Pass or better"
            )
        )
        lines.append(f"{lo}-{hi} marks | {grade} | {point:.2f} points | {status}")
    units.append(
        {
            "id": f"grade-{name}",
            "pdf_page": 9,
            "title": "Grading: " + labels[name],
            "chapter": "academic",
            "kind": "reviewed_table",
            "quote": k["pages"][8]["text"],
            "start": 0,
            "end": len(k["pages"][8]["text"]),
            "table": "\n".join(lines),
            "related": [],
            "warnings": [
                "Page 10 and page 14 give a blanket undergraduate D rule; page 9 has programme-specific failures. Do not silently resolve this conflict."
            ],
        }
    )
# Add context and source conflicts as metadata, never as unsupported source quotations.
for u in units:
    n = u["pdf_page"]
    title = u["title"]
    if n in {9, 10, 14} and (
        "Grad" in title or "Repeating" in title or u["kind"] == "reviewed_table"
    ):
        u["warnings"] = [
            "Conflict: programme-specific grading p9 versus blanket undergraduate D statements pp10,14. Explain scope and ask university to confirm applicability."
        ]
    if n == 55 and title == "7. VISITORS":
        u["warnings"] = [
            "Source conflict within this section: registration-day-only and weekend hours. Student cannot determine which policy prevails; consult warden."
        ]
    if n == 7 and "Withdrawing" in title:
        u["warnings"] = [
            "Withdrawal timing conflicts with pages 11 and 13 (first versus fourth week)."
        ]
    if n == 22:
        u["warnings"] = [
            "Academic misconduct context: penalties require a disciplinary finding, not merely a failed grade."
        ]
    if n in {29, 30, 31, 47, 48, 49, 50}:
        u["warnings"].append(
            "Complex table layout not independently transcribed in this index. Do not infer row/column relationships from flattened text."
        )
    if n in {12, 13}:
        u["warnings"].append(
            "Postgraduate structures/context: do not assume this section applies to all undergraduates; compare page 11."
        )
    if n in {17, 18}:
        u["warnings"].append(
            "Historical supplied handbook only; current immigration applicability unverified."
        )
    # Nearby continuation is available to search/read, but not silently merged as one quote.
    u["related"] = [
        v["id"] for v in units if v["kind"] == "section" and abs(v["pdf_page"] - n) == 1
    ][:12]
source = {
    "source": k["source"],
    "knowledge_sha256": hashlib.sha256(K.read_bytes()).hexdigest(),
    "units": units,
    "coverage": {
        "pages": 59,
        "text_only_limitations": "Image-only content and unreviewed complex tables require source inspection; not complete visual extraction.",
        "missing_heading_anchors": missing,
    },
    "table_review": "Page 9 visual review; preserve apparent B+ / 2.67 and 2.97 source anomalies.",
}
(out / "units.json").write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n")
(out / "manifest.json").write_text(
    json.dumps(
        {
            "version": "rag-v2",
            "source_sha256": k["source"]["sha256"],
            "knowledge_sha256": source["knowledge_sha256"],
            "units_sha256": hashlib.sha256((out / "units.json").read_bytes()).hexdigest(),
            "unit_count": len(units),
        },
        indent=2,
    )
    + "\n"
)
print(len(units), "units; missing anchors", missing)
