"""Build a separate source-passage index without changing assessed model/data artifacts."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
from university_api.answering_v3 import KNOWLEDGE_HASH
from university_api.semantic_v3 import encode
from university_api.university_requests import CITY_ID

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
if args.output.exists():
    raise SystemExit("Refusing to overwrite a prior index.")
raw = (ROOT / "data/knowledge/handbook-v3/knowledge.json").read_bytes()
if hashlib.sha256(raw).hexdigest() != KNOWLEDGE_HASH:
    raise SystemExit("Source bundle hash mismatch.")
bundle = json.loads(raw)
passages = []
for page in bundle["pages"]:
    if page["pdf_page"] in {1, 2, 3, 4, 27, 42}:
        continue
    words = list(re.finditer(r"\S+", page["text"]))
    # Overlap keeps nearby context. Quotes are exact slices, including original numbers.
    for start_word in range(0, len(words), 60):
        start = words[start_word].start()
        end = words[min(start_word + 80, len(words)) - 1].end()
        passages.append(
            {
                "id": f"cityu-p{page['pdf_page']}-{start}",
                "university_id": CITY_ID,
                "pdf_page": page["pdf_page"],
                "start": start,
                "end": end,
                "quote": page["text"][start:end],
            }
        )
vectors = encode([p["quote"] for p in passages])
args.output.mkdir(parents=True)
(args.output / "passages.json").write_text(json.dumps(passages, indent=2) + "\n")
np.savez_compressed(args.output / "vectors.npz", vectors=vectors)
manifest = {
    "knowledge_sha256": KNOWLEDGE_HASH,
    "source_sha256": bundle["source"]["sha256"],
    "university_id": CITY_ID,
    "passage_count": len(passages),
    "encoder_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
    "files": {
        name: hashlib.sha256((args.output / name).read_bytes()).hexdigest()
        for name in ["passages.json", "vectors.npz"]
    },
}
(args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(json.dumps({"passages": len(passages), "directory": str(args.output)}))
