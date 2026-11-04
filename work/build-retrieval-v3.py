"""Precompute local retrieval vectors for reviewed questions, never classifier training."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend/src"))
from university_api.semantic_v3 import encode

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--directory", type=Path, default=root / "data/knowledge/handbook-v3")
folder = parser.parse_args().directory
output = folder / "retrieval.npz"
if output.exists():
    raise SystemExit("Refusing to overwrite frozen retrieval vectors.")
bundle = json.loads((folder / "knowledge.json").read_text())
rows = []
owners = []
for index, card in enumerate(bundle["cards"]):
    for question in card["questions"]:
        rows.append(question)
        owners.append(index)
vectors = encode(rows)
np.savez_compressed(output, vectors=vectors, owners=np.asarray(owners, dtype=np.int32))
manifest = {
    "knowledge_sha256": hashlib.sha256((folder / "knowledge.json").read_bytes()).hexdigest(),
    "index_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    "rows": rows,
    "row_count": len(rows),
    "encoder_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
}
(folder / "retrieval.json").write_text(json.dumps(manifest, indent=2) + "\n")
print("Indexed", len(rows), "reviewed question formulations; vectors:", vectors.shape)
