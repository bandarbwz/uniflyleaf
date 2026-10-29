"""Prepare a minimal upload directory for the already trained v3 model.

Run from the project root. No training, reference files, CSVs, credentials or
development environments are included. Existing output directories are preserved.
"""

import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path


def digest(path: Path) -> str:
    """Identify the exact bytes copied to the deployment."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root: Path, output: Path) -> dict:
    """Copy an explicit allowlist and pin public resources restored during the build."""
    if output.exists():
        raise FileExistsError("Preserve the previous bundle; choose a new output directory.")
    metadata = json.loads((root / "artifacts/nlp-v3/metadata.json").read_text())
    encoder = json.loads((root / "configs/minilm-v3.json").read_text())
    model = root / "artifacts/nlp-v3/champion.joblib"
    if digest(model) != metadata["model_sha256"]["champion.joblib"]:
        raise ValueError("Saved champion changed.")
    if digest(root / "configs/minilm-v3.json") != metadata["encoder_manifest_sha256"]:
        raise ValueError("Encoder manifest changed.")
    modules = [
        "__init__",
        "data",
        "modeling_v2",
        "modeling_v3",
        "preprocessing",
        "preprocessing_v2",
        "predict_v2",
        "predict_v3",
    ]
    sources = [f"ml/src/university_nlp/{name}.py" for name in modules]
    for name in sources:
        if digest(root / name) != metadata["source_hashes"][name]:
            raise ValueError(f"Frozen model source changed: {name}")
    sources += [
        "backend/src/university_api/__init__.py",
        "backend/src/university_api/service.py",
        "backend/src/university_api/transport.py",
        "configs/minilm-v3.json",
        "artifacts/nlp-v3/metadata.json",
    ]
    output.mkdir(parents=True)
    hashes = {}
    for name in sources:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, target)
        hashes[name] = digest(target)
    # Gzip reduces transfer size; build_assets restores exactly the original joblib bytes.
    compressed = output / "artifacts/nlp-v3/champion.joblib.gz"
    compressed.write_bytes(gzip.compress(model.read_bytes(), mtime=0))
    hashes["artifacts/nlp-v3/champion.joblib"] = digest(model)
    hashes.update(encoder["files"])
    resources = [root / ".nltk_data/corpora/wordnet.zip"]
    resources += sorted((root / ".nltk_data/taggers/averaged_perceptron_tagger_eng").glob("*.json"))
    if len(resources) != 4:
        raise ValueError("Expected WordNet and the three POS-tagger resource files.")
    hashes.update({str(p.relative_to(root)): digest(p) for p in resources})
    (output / "deployment-manifest.json").write_text(
        json.dumps({"model_version": "nlp-v3", "files": hashes}, indent=2) + "\n"
    )
    templates = root / "backend/vercel"
    for name in [
        "api/classify.py",
        "build_assets.py",
        "requirements.txt",
        "vercel.json",
        ".python-version",
    ]:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(templates / name, target)
    (output / "public").mkdir()
    (output / "public/robots.txt").write_text("User-agent: *\nDisallow: /\n")
    return {
        "output": str(output),
        "model_sha256": digest(model),
        "verified_runtime_files": len(hashes),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    output = args.output.resolve() if args.output else root / ".cache/hosting-upload-v1"
    print(json.dumps(prepare(root, output), indent=2))


if __name__ == "__main__":
    main()
