"""Record broad answer routing and source evidence separately from ML accuracy."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
if args.output.exists():
    raise SystemExit("Refusing to overwrite observed evaluation evidence.")
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend/src"))
from university_api.answering_v4 import HandbookAnswerer

case_file = root / "backend/tests/fixtures/handbook-v3-evaluation.json"
cases = json.loads(case_file.read_text())
files = [
    case_file,
    root / "backend/src/university_api/answering_v4.py",
    root / "backend/src/university_api/answering_v3.py",
    root / "backend/src/university_api/understanding.py",
    root / "backend/src/university_api/semantic_v3.py",
    root / "data/knowledge/handbook-v3/knowledge.json",
    root / "data/knowledge/handbook-v3/retrieval.npz",
]
fingerprints = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
model = HandbookAnswerer()
results = []
for question, status, cards in cases:
    start = time.perf_counter()
    actual = model.answer(question)
    elapsed = (time.perf_counter() - start) * 1000
    correct = actual["status"] == status and (not cards or actual["matched_card_id"] in cards)
    citations_valid = all(
        s["quote"] == model.bundle["pages"][s["pdf_page"] - 1]["text"][s["start"] : s["end"]]
        for s in actual["sources"]
    )
    results.append(
        {
            "question": question,
            "expected_status": status,
            "expected_cards": cards,
            "routing_correct": correct,
            "citations_match_source": citations_valid,
            "handler_ms": round(elapsed, 3),
            "actual": actual,
        }
    )
summary = {
    "case_count": len(results),
    "exact_expected_routes": sum(r["routing_correct"] for r in results),
    "affirmative_answers": sum(r["actual"]["status"] == "answer" for r in results),
    "incorrect_affirmative_routes": sum(
        r["actual"]["status"] == "answer" and not r["routing_correct"] for r in results
    ),
    "citation_mismatches": sum(not r["citations_match_source"] for r in results),
    "nonanswers_with_next_step": sum(
        r["actual"]["status"] != "answer" and bool(r["actual"]["next_step"]) for r in results
    ),
    "nonanswers": sum(r["actual"]["status"] != "answer" for r in results),
}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(
    json.dumps(
        {
            "purpose": "Previously observed v3 cases reused for v4 regression; not an independent external benchmark. Classification accuracy is unchanged.",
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
for r in results:
    if not r["routing_correct"]:
        print(
            "MISS",
            r["question"],
            "=>",
            r["actual"]["status"],
            r["actual"]["matched_card_id"],
            r["actual"]["answer"],
        )
