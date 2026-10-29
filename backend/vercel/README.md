# Hosting templates

These files are templates, not a standalone deployable project. From the repository
root, run `.venv-semantic/bin/python work/prepare-hosting-bundle.py` to assemble
the frozen model, required modules and integrity manifests in an ignored directory.
The command refuses to overwrite an existing output; pass `--output` for a new one.

`build_assets.py` restores the compressed classifier and verified public resources.
`requirements.txt` pins the CPU-only Torch build and core NLP dependencies. The
preview needs `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` on the same Vercel Hobby project.
Keep all-deployment Vercel Authentication enabled. No runtime downloading or training.

See [full evidence and commands](../../docs/hosting-feasibility-v1.md).
