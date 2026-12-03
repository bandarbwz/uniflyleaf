"""Explicit setup only: restore pinned public resources before offline retrieval."""

import hashlib
import json
import os
import sys
import shutil
import subprocess
from pathlib import Path

import tiktoken
from huggingface_hub import hf_hub_download, snapshot_download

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
    # Install pinned quantized graphs at setup time. Chat requests stay offline for retrieval.
    sys.path.insert(0, str(ROOT / "backend/src"))
    from university_api.onnx_retrieval import MODELS, verify as verify_graph

    directory = ROOT / ".cache/handbook-onnx"
    directory.mkdir(parents=True, exist_ok=True)
    for name, (config, _, digest) in MODELS.items():
        target = directory / (name + ".onnx")
        if not target.exists():
            spec = json.loads((ROOT / f"configs/{config}.json").read_text())
            cached = hf_hub_download(spec["repository"], "onnx/model_quint8_avx2.onnx",
                                     revision=spec["revision"])
            verify_graph(Path(cached), digest)
            shutil.copyfile(cached, target)
        verify_graph(target, digest)
    manifest = json.loads((ROOT / "configs/tokenizer-v3.json").read_text())
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".cache/tokenizer")
    tiktoken.get_encoding(manifest["encoding"])
    verify(manifest)
    print("Verified local encoder, reranker and token encoding.", flush=True)
    # Test on Render's Linux build image, before a new instance can take traffic.
    if sys.platform == "linux" and os.getenv("PILOT_HOSTED_ENABLED") == "true":
        subprocess.run([sys.executable, "-B", str(ROOT / "work/check-hosted-policy-lexicon.py"), "--require-linux"],
                       cwd=ROOT, check=True, timeout=120)
