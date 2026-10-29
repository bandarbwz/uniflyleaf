"""Build-time public resource restore; inference runs offline and never downloads."""

import gzip
import hashlib
import io
import json
import urllib.request
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
compressed = root / "artifacts/nlp-v3/champion.joblib.gz"
if compressed.exists():
    compressed.with_suffix("").write_bytes(gzip.decompress(compressed.read_bytes()))
    compressed.unlink()
encoder = json.loads((root / "configs/minilm-v3.json").read_text())
model_root = root / encoder["local_path"]
for name, expected in encoder["files"].items():
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        relative = target.relative_to(model_root).as_posix()
        url = f"https://huggingface.co/{encoder['repository']}/resolve/{encoder['revision']}/{relative}"
        with urllib.request.urlopen(url, timeout=120) as response:
            target.write_bytes(response.read())
    if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
        raise RuntimeError(f"Encoder checksum mismatch: {name}")
# Fetch only the exact public NLTK files needed by the frozen lexical pipeline.
for kind, package in [("corpora", "wordnet"), ("taggers", "averaged_perceptron_tagger_eng")]:
    url = f"https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/{kind}/{package}.zip"
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    base = root / ".nltk_data" / kind
    base.mkdir(parents=True, exist_ok=True)
    if package == "wordnet":
        (base / "wordnet.zip").write_bytes(data)
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in [
                "averaged_perceptron_tagger_eng.tagdict.json",
                "averaged_perceptron_tagger_eng.classes.json",
                "averaged_perceptron_tagger_eng.weights.json",
            ]:
                target = base / package / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(f"{package}/{name}"))
manifest = json.loads((root / "deployment-manifest.json").read_text())
for name, expected in manifest["files"].items():
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
        raise RuntimeError(f"Deployment checksum mismatch: {name}")
print("Build assets verified; no training or test questions were packaged.")
