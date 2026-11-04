"""Build a reviewed broad knowledge collection without altering source or ML data."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

from pypdf import PdfReader

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root", type=Path, default=Path.cwd())
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
root = args.root
out = args.output
if out.exists():
    raise SystemExit("Refusing to overwrite a knowledge version.")
old = json.loads((root / "data/knowledge/handbook-v1/handbook-v1.json").read_text())
source = old["source"]
pdf = root / "references" / source["filename"]
if hashlib.sha256(pdf.read_bytes()).hexdigest() != source["sha256"]:
    raise RuntimeError("Original handbook changed.")
pages = [
    {"pdf_page": i, "printed_page": str(i), "text": re.sub(r"\s+", " ", p.extract_text()).strip()}
    for i, p in enumerate(PdfReader(pdf).pages, 1)
]
reviews = list(csv.DictReader((root / "data/review/record_review_v3.csv").open()))
families = list(csv.DictReader((root / "data/review/semantic_groups_v3.csv").open()))
cards = []
mapping = {}


def add(key, title, numbers, status, answer, next_step, questions, family_ids):
    """Keep source text immutable; display prose and suggested next steps are separate."""
    evidence = []
    for number in numbers:
        original = pages[number - 1]["text"]
        evidence.append(
            {
                "pdf_page": number,
                "printed_page": str(number),
                "start": 0,
                "end": len(original),
                "quote": original,
            }
        )
    cards.append(
        {
            "id": key,
            "title": title,
            "status": status,
            "response": answer,
            "next_step": next_step,
            "questions": list(dict.fromkeys(questions)),
            "families": family_ids,
            "evidence": evidence,
            "review_status": "agent_reviewed_against_supplied_handbook",
            "next_step_kind": "recommended_action_based_on_cited_process",
        }
    )


for line in (root / "data/knowledge/handbook-v3-review.tsv").read_text().splitlines():
    if not line or line.startswith("#"):
        continue
    ids, title, page_ids, status, answer, next_step = line.split("|")
    family_ids = [f"F{int(i):03}" for i in ids.split(",")]
    key = family_ids[0]
    for family in family_ids:
        if family in mapping:
            raise RuntimeError("Duplicate family mapping.")
        mapping[family] = key
    questions = [r["question"] for r in reviews if r["family_id"] in family_ids]
    add(
        key,
        title,
        [int(n) for n in page_ids.split(",")],
        status,
        answer,
        next_step,
        questions,
        family_ids,
    )

if set(mapping) != {r["family_id"] for r in families}:
    raise RuntimeError("Every reviewed family must have an explicit disposition.")
for line in (root / "data/knowledge/handbook-v3-extra.tsv").read_text().splitlines():
    if not line or line.startswith("#"):
        continue
    key, title, page_ids, status, answer, next_step, *questions = line.split("|")
    add(key, title, [int(n) for n in page_ids.split(",")], status, answer, next_step, questions, [])
# These two independently reviewed v1 cards cover financial topics outside the CSV families.
for card in old["cards"]:
    if card["id"] in {"library", "matric-card"}:
        add(
            card["id"],
            card["title"],
            [x["pdf_page"] for x in card["evidence"]],
            card["status"],
            card["response"],
            "Confirm the current charge and request procedure with the university.",
            card["questions"],
            [],
        )

# Source values are transcribed from the visually checked page 9 table.
# Architecture B+ is intentionally NOT silently repaired to B-.
tables = {
    "undergraduate": [
        ("A", 80, 100, 4.00),
        ("A-", 75, 79, 3.67),
        ("B+", 70, 74, 3.33),
        ("B", 65, 69, 3.00),
        ("B-", 60, 64, 2.67),
        ("C+", 55, 59, 2.33),
        ("C", 50, 54, 2.00),
        ("C-", 45, 49, 1.67),
        ("D", 40, 44, 1.00),
        ("F", 0, 39, 0.00),
    ],
    "master": [
        ("A", 80, 100, 4.00),
        ("A-", 70, 79, 3.67),
        ("B+", 65, 69, 3.33),
        ("B", 60, 64, 3.00),
        ("B-", 55, 59, 2.97),
        ("C+", 50, 54, 2.33),
        ("C", 45, 49, 2.00),
        ("D", 40, 44, 1.33),
        ("F", 0, 39, 0.00),
    ],
    "dba": [
        ("A", 85, 100, 4.00),
        ("A-", 80, 84, 3.67),
        ("B+", 75, 79, 3.33),
        ("B", 70, 74, 3.00),
        ("B-", 65, 69, 2.97),
        ("C+", 60, 64, 2.33),
        ("C", 55, 59, 2.00),
        ("C-", 50, 54, 1.67),
        ("D+", 45, 49, 1.33),
        ("D", 40, 44, 1.00),
        ("F", 0, 39, 0.00),
    ],
}
tables["engineering"] = list(tables["undergraduate"])
tables["architecture"] = [
    ("A", 80, 100, 4.00),
    ("A-", 75, 79, 3.67),
    ("B+", 70, 74, 3.33),
    ("B", 65, 69, 3.00),
    ("B+", 60, 64, 2.67),
    ("C+", 55, 59, 2.33),
    ("C", 50, 54, 2.00),
    ("MF", 45, 49, 1.67),
    ("F", 0, 44, 0.00),
]
page_audit = []
for page in pages:
    n = page["pdf_page"]
    ids = [c["id"] for c in cards if any(e["pdf_page"] == n for e in c["evidence"])]
    page_audit.append(
        {
            "pdf_page": n,
            "card_ids": ids,
            "disposition": "reviewed_answer_or_explicit_limitation"
            if ids
            else "cover_contents_or_section_divider",
        }
    )
bundle = {
    "schema_version": 3,
    "knowledge_version": "handbook-v3",
    "source": source,
    "pages": pages,
    "cards": cards,
    "grade_tables": tables,
    "family_mapping": mapping,
    "page_audit": page_audit,
    "limitations": [
        "Current policy and contact applicability unverified.",
        "A mapped topic does not mean every question can be answered.",
        "Announcements are undated and do not override handbook provisions.",
    ],
}
out.mkdir(parents=True)
raw = (json.dumps(bundle, ensure_ascii=False, indent=2) + "\n").encode()
(out / "knowledge.json").write_bytes(raw)
manifest = {
    "knowledge_sha256": hashlib.sha256(raw).hexdigest(),
    "source_sha256": source["sha256"],
    "families": len(mapping),
    "cards": len(cards),
    "pages": len(pages),
    "review_csv_sha256": hashlib.sha256(
        (root / "data/review/record_review_v3.csv").read_bytes()
    ).hexdigest(),
}
(out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
(out / "coverage.json").write_text(
    json.dumps({"families": mapping, "pages": page_audit}, indent=2) + "\n"
)
print(json.dumps(manifest, indent=2))
