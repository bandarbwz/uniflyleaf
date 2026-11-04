# Handbook v3 knowledge bundle

This generated bundle contains 168 reviewed answer cards, 167 family mappings, 59 extracted source pages and 1,169 indexed retrieval formulations. Read `../../../docs/handbook-answering-v3.md` for the source review, limitations, reproduction and evaluation history.

Inputs are the preserved handbook PDF, `../handbook-v3-review.tsv`, `../handbook-v3-extra.tsv` and existing review/data files. The builders refuse to overwrite an existing output; build to a new directory and compare before replacing any trusted bundle.

```sh
.venv-semantic/bin/python -B work/build-handbook-v3.py --output /private/tmp/handbook-v3-new
.venv-semantic/bin/python -B work/build-retrieval-v3.py --directory /private/tmp/handbook-v3-new
```

No source should be edited to satisfy integrity checks. The live runtime pins the knowledge and retrieval hashes and verifies model assets. Review and approval are required for a new version.

`coverage.json` documents page/family coverage, not exhaustive answer accuracy. `manifest.json` records source provenance. `retrieval.json` records index provenance and row ownership. `retrieval.npz` is loaded with pickle disabled. The source handbook's present-day applicability is unverified.
