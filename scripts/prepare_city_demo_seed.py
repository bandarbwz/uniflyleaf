#!/usr/bin/env python3
"""Collect the approved City demo copies for private deployment storage, never the Git tree."""

import argparse
import json
from pathlib import Path
from shutil import copyfile
from urllib.parse import urlencode

from preview_city_demo import ORIGINALS, ROOT, prepare


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--city-files", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    target = args.output.resolve()
    if target == ROOT or ROOT in target.parents:
        cli.error("Choose a private destination outside the repository.")
    if target.exists():
        cli.error("Choose a new directory for the prepared seed.")
    manifest, paths, missing = prepare(args.city_files.resolve())
    if missing or len(paths) != len(ORIGINALS):
        cli.error("All six approved sources must be available before preparing the deployment seed.")
    target.mkdir(mode=0o700, parents=False)
    originals = target / "originals"
    originals.mkdir(mode=0o700)
    rows = json.loads(manifest)
    for row in rows:
        source = paths[row["original"]]
        name = Path(row["original"]).name
        destination = originals / name
        destination.touch(mode=0o600)
        copyfile(source, destination)
        row["original"] = "/api/city-demo?" + urlencode({"seed": name})
    manifest_path = target / "manifest.json"
    manifest_path.touch(mode=0o600)
    manifest_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"Prepared {len(rows)} approved demo copies outside Git.")


if __name__ == "__main__":
    main()
