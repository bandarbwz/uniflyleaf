"""Record honest retrieval coverage and citation checks without changing the model."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root", type=Path, default=Path.cwd())
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
if args.output.exists():
    raise SystemExit("Refusing to overwrite evaluation evidence.")
sys.path.insert(0, str(args.root / "backend/src"))
from university_api.answering_v2 import HandbookAnswerer

answerer = HandbookAnswerer(args.root / "data/knowledge/handbook-v1")
case_path = args.root / "backend/tests/fixtures/handbook-v2-evaluation.json"
specification = {
    "cases": json.loads(case_path.read_text()),
    "purpose": "Fresh v2 wording checks, authored by the same developer after development. Not an external independent benchmark. No post-result tuning.",
}
results = []
# Capture the evaluated code and cases before observing any output.
fingerprints = {
    str(path.relative_to(args.root)): hashlib.sha256(path.read_bytes()).hexdigest()
    for path in [
        case_path,
        args.root / "backend/src/university_api/retrieval_v2.json",
        args.root / "backend/src/university_api/answering_v2.py",
        args.root / "data/knowledge/handbook-v1/handbook-v1.json",
    ]
}
for question, expected_status, expected_card in specification["cases"]:
    actual = answerer.answer(question)
    correct = actual["status"] == expected_status and actual["matched_card_id"] == expected_card
    valid_citations = all(
        source["quote"]
        == answerer.bundle["pages"][source["pdf_page"] - 1]["text"][source["start"] : source["end"]]
        for source in actual["sources"]
    )
    results.append(
        {
            "question": question,
            "expected_status": expected_status,
            "expected_card": expected_card,
            "routing_correct": correct,
            "citations_match_source": valid_citations,
            "actual": actual,
        }
    )
summary = {
    "case_count": len(results),
    "exact_expected_routes": sum(r["routing_correct"] for r in results),
    "answered_cases": sum(r["actual"]["status"] == "answer" for r in results),
    "expected_answer_cases": sum(r["expected_status"] == "answer" for r in results),
    "incorrect_answer_routes": sum(
        r["actual"]["status"] == "answer" and not r["routing_correct"] for r in results
    ),
    "citation_mismatches": sum(not r["citations_match_source"] for r in results),
    "missed_reviewed_topics": sum(
        r["expected_card"] is not None and r["actual"]["matched_card_id"] is None for r in results
    ),
}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(
    json.dumps(
        {
            "purpose": specification["purpose"],
            "fingerprints": fingerprints,
            "summary": summary,
            "results": results,
        },
        indent=2,
        ensure_ascii=False,
    )
    + "\n"
)
print(json.dumps(summary, indent=2))
for result in results:
    if not result["routing_correct"]:
        print(
            "MISS:",
            result["question"],
            "->",
            result["actual"]["status"],
            result["actual"]["matched_card_id"],
        )
