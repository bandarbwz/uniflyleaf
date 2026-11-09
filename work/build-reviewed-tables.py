"""Build supplemental search rows from the reviewed PDF and its visual transcription."""

import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from university_api.semantic_v3 import encode

out = ROOT / "data/knowledge/reviewed-tables"
pdf = ROOT / "references/131_CITYU_INTERNATIONAL_STUDENT_HANDBOOK.pdf"
reader = PdfReader(pdf)
rows = []


def add(uid, page, heading, text):
    rows.append(
        {
            "id": uid,
            "pdf_page": page,
            "title": heading,
            "chapter": "Handbook tables",
            "kind": "reviewed_table",
            "table": text,
            "quote": text,
            "warnings": [],
        }
    )


# The six columns are ordered within B1 then B2. Merged cells repeat their value.
levels = ["Low B1", "Mid B1", "High B1", "Low B2", "Mid B2", "High B2"]
for i, (test, values) in enumerate(
    [
        ("MUET", "B3.0 B3.0 B3.5 B4.0 B4.0 B4.5"),
        ("IELTS / IELTS Online", "4.0 4.5 5.0 5.5 6.0 6.5"),
        ("TOEFL iBT", "30–31 33 40 46 60 79"),
        ("TOEFL Essentials Online", "5 6.5 7.5 8 8.5 9.5"),
        ("PTE Academic / Online", "36 43 47 51 59 63"),
        (
            "Cambridge B1 Preliminary, B2 First, C1 Advanced, C2 Proficiency / Linguaskill Online",
            "140 147 154 160 169 176",
        ),
        ("Occupational English Test", "– – – 200 250 300"),
        ("ELS CIEP", "106 106 107 108 109 109"),
    ]
):
    for j, (level, value) in enumerate(zip(levels, values.split(), strict=True)):
        label = "no value listed" if value == "–" else value
        add(
            f"lang-{i}-{j}",
            17,
            "English competency equivalence",
            f"{test} | CEFR {level} | {label}",
        )

for uid, line in enumerate(
    [
        "Local students | Application and registration | Signed addendum | On registration day",
        "Local students | Semester tuition | Signed addendum | By the second week of the semester",
        "Foreign students | Application and registration fee | Signed offer letter | Before registration day in home country",
        "Foreign students | International fee | Signed offer letter | Before registration day in home country",
        "Foreign students | Annual tuition, minimum RM15,000 | Signed offer letter | Before registration day in home country",
    ]
):
    add(f"payment-{uid}", 29, "Fee deadlines", line)
add(
    "refund-general",
    30,
    "Internal and external programmes",
    "Registration, application, international student charges and tuition | Weeks 1–2 and after week 2 | No refund. The accompanying text allows discretionary appeals for part of tuition.",
)
groups = "Intensive English, Foundation and Diploma, Degree, Master plus EDD and DBA, MSBA plus PhD"
add(
    "refund-current",
    30,
    "Table A, current students",
    f"Tuition withdrawal, {groups} | Within 14 days of classes: 100% | After 14 days: 0%",
)
add(
    "refund-new",
    31,
    "Table B, new students",
    f"Tuition withdrawal, {groups} | Before classes: 90% | Within 14 days of classes: 80% | After 14 days: 0%",
)

# Use the numbered row and its category boundary, preserving penalties as a single cell.
for page, first, last in [(47, 1, 13), (48, 14, 26), (49, 27, 37), (50, 38, 42)]:
    text = reader.pages[page - 1].extract_text().split("P a g e", 1)[1]
    offset = 0
    starts = []
    for number in range(first, last + 1):
        match = re.search(r"(?m)^ *" + str(number) + r"(?=\s)", text[offset:])
        if not match:
            raise ValueError(f"Missing row {number}")
        start = offset + match.start()
        offset += match.end()
        starts.append(start)
    for number, start, end in zip(
        range(first, last + 1), starts, starts[1:] + [len(text)], strict=True
    ):
        flat = " ".join(text[start:end].split())
        category = 1 if number <= 4 else 2 if number <= 13 else 3
        if number == 15:
            row = "Clinical posting absence without valid reason or permission | Category 3 | 1 day RM50, 2 days RM100, 3 days RM150, 4 days RM200, 5 days barred from OSCE or final exam"
        else:
            offence, penalty = re.split(
                r"\s" + str(category) + r"\s+(?=Verbal|Written|Fine|Termination)",
                flat[len(str(number)) :].strip(),
                maxsplit=1,
                flags=re.IGNORECASE,
            )
            row = f"{offence} | Category {category} | {penalty}"
        add(f"offence-{number}", page, f"Disciplinary offence {number}", row)
out.mkdir(exist_ok=True)
(out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
vectors = encode([r["title"] + ": " + r["table"] for r in rows])
np.savez_compressed(out / "vectors.npz", vectors=vectors)
manifest = {
    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
    for p in [pdf, out / "rows.json", out / "vectors.npz"]
}
(out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(len(rows), "reviewed searchable rows")
