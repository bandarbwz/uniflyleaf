"""Restore the approved encoder at its pinned revision; never select a newer model.

Run with .venv-semantic/bin/python from the project root after installing the
separate semantic lock file. This downloads public model files, not paid services.
"""

import argparse
import json
from pathlib import Path

from huggingface_hub import snapshot_download


def main() -> None:
    """Fetch only recorded model files and verify every byte against the manifest."""
    import hashlib

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    root = parser.parse_args().root.resolve()
    manifest = json.loads((root / "configs/minilm-v3.json").read_text())
    folder = root / manifest["local_path"]
    patterns = [str((root / name).relative_to(folder)) for name in manifest["files"]]
    snapshot_download(
        manifest["repository"],
        revision=manifest["revision"],
        local_dir=folder,
        allow_patterns=patterns,
    )
    for name, expected in manifest["files"].items():
        actual = hashlib.sha256((root / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Downloaded file does not match approved encoder: {name}")
    print(f"Verified {len(patterns)} encoder files at {manifest['revision']}.")


if __name__ == "__main__":
    main()
