"""Build local semantic views while retaining immutable source evidence units."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "ml/src")]
from university_api.evidence_v2 import EvidenceIndex
from university_api.hybrid_retrieval import search_views
from university_api.semantic_v3 import encode

out = ROOT / "data/knowledge/rag-v3"
if out.exists():
    raise SystemExit("Preserve the existing index before rebuilding.")
source = EvidenceIndex()
views = []
for unit in source.units:
    if unit["pdf_page"] in {1, 2, 3, 4, 27, 42} or (
        unit["pdf_page"] == 9 and unit["kind"] != "reviewed_table"
    ):
        continue
    for text in search_views(unit):
        views.append({"unit": unit["id"], "text": text})
vectors = encode([v["text"] for v in views])
out.mkdir()
(out / "views.json").write_text(json.dumps(views, ensure_ascii=False, indent=2) + "\n")
np.savez_compressed(out / "vectors.npz", vectors=vectors)
manifest = {
    "version": "hybrid-v3",
    "units_sha256": hashlib.sha256(
        (ROOT / "data/knowledge/rag-v2/units.json").read_bytes()
    ).hexdigest(),
    "files": {
        n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in ["views.json", "vectors.npz"]
    },
    "encoder_config_sha256": hashlib.sha256(
        (ROOT / "configs/minilm-v3.json").read_bytes()
    ).hexdigest(),
    "views": len(views),
}
(out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
print(len(views), "views built")
