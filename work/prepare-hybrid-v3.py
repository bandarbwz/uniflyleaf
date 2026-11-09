"""Explicit setup only: restore pinned public resources before offline retrieval."""

import hashlib
import json
import os
from pathlib import Path

import tiktoken
from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parents[1]


def verify(manifest):
    for name, expected in manifest["files"].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Local asset checksum mismatch: {name}")


if __name__ == "__main__":
    for config in ("minilm-v3", "reranker-v1"):
        manifest = json.loads((ROOT / f"configs/{config}.json").read_text())
        folder = ROOT / manifest["local_path"]
        if not all((ROOT / p).is_file() for p in manifest["files"]):
            snapshot_download(
                manifest["repository"],
                revision=manifest["revision"],
                local_dir=folder,
                allow_patterns=[str((ROOT / p).relative_to(folder)) for p in manifest["files"]],
            )
        verify(manifest)
    manifest = json.loads((ROOT / "configs/tokenizer-v3.json").read_text())
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".cache/tokenizer")
    tiktoken.get_encoding(manifest["encoding"])
    verify(manifest)
    print("Verified local encoder, reranker and token encoding.")
