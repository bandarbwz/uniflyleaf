"""Measure final packed evidence, independently of generated answer correctness."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "ml/src")]
from university_api.handbook_chat_v3 import HandbookChatV3
from university_api.hybrid_retrieval import HybridRetriever

p = argparse.ArgumentParser()
p.add_argument("--split", choices=["dev", "new"], default="dev")
a = p.parse_args()
f = ROOT / "data/evaluation/hybrid-retrieval-v3.json"
m = json.loads((ROOT / "evaluation/hybrid-retrieval-v3-manifest.json").read_text())
assert hashlib.sha256(f.read_bytes()).hexdigest() == m["sha256"]
retriever = HybridRetriever()
chat = HandbookChatV3(retriever=retriever)
rows = []
for c in json.loads(f.read_text())["cases"]:
    if c["split"] != a.split:
        continue
    t = time.monotonic()
    e, _ = chat.prepare(c["question"], c["question"])
    matches = [
        x
        for x in e
        if x["pdf_page"] == c["page"] and c["anchor"].casefold() in x.get("quote", "").casefold()
    ]
    row = {
        **c,
        "covered": bool(matches),
        "packed_ids": [x["id"] for x in e],
        "packed_pages": [x["pdf_page"] for x in e],
        "seconds": round(time.monotonic() - t, 3),
        "evidence": e,
        "ranking": retriever.last_ranking,
    }
    rows.append(row)
    print(c["id"], row["covered"], row["packed_pages"], flush=True)
out = ROOT / "outputs/evaluation/hybrid-v3"
out.mkdir(exist_ok=True, parents=True)
path = out / (a.split + ".json")
if path.exists():
    path = out / (a.split + "-" + str(time.time_ns()) + ".json")
path.write_text(
    json.dumps(
        {
            "fixture_sha256": m["sha256"],
            "split": a.split,
            "covered": sum(r["covered"] for r in rows),
            "total": len(rows),
            "answer_accuracy": None,
            "rows": rows,
        },
        ensure_ascii=False,
        indent=2,
    )
    + "\n"
)
print(
    "Evidence coverage",
    sum(r["covered"] for r in rows),
    "/",
    len(rows),
    "; no answer accuracy measured.",
)
