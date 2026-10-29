# Local Development Environment

**Current implementation update — 28 October 2026:** The approved NLP v1 phase is complete: preprocessing, TF-IDF, two grouped folds, Logistic Regression and LinearSVC tuning, calibration, saved models, and held-out evaluation. The selected calibrated SVC has 77.57% accuracy and 0.7638 macro F1; the 0.80 macro F1 project target was not met. See [results](nlp-results-v1.md) and [implementation](nlp-implementation.md). Earlier statements below that no split/model exists or that training is awaiting approval are historical. Handbook answering and application implementation remain unfinished; further execution still requires approval.

Use Python 3.12. The local `.venv` belongs to this project only; the system Python environment is not modified. Exact installed package versions are recorded in the root `requirements.txt`; `requirements.in` records the top-level compatible ranges.

## Activate the prepared environment

From the repository root on macOS/Linux:

```bash
source .venv/bin/activate
export NLTK_DATA="$PWD/.nltk_data"
python --version
python -m pip check
```

VS Code is configured to select `.venv/bin/python`. The kernel package is installed, so the environment can be selected for notebooks without registering a global kernel.

## Recreate after cloning

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m nltk.downloader -d .nltk_data wordnet omw-1.4 punkt_tab averaged_perceptron_tagger_eng
export NLTK_DATA="$PWD/.nltk_data"
python -m pip check
```

NLTK resources are local downloads for later stemming/lemmatization and tokenization experiments. They are not committed. No paid API, credentials, authentication provider, database, or cloud runtime is needed for this local preparation.

## Included tools

- NumPy, pandas, SciPy, Scikit-learn, and joblib for the future NLP experiment.
- NLTK and its listed language resources for text preprocessing.
- Matplotlib and seaborn for experiment figures; ipykernel for notebook support.
- pytest and Ruff for later checks.
- python-docx and pypdf for inspecting supplied references; PyYAML for planned configuration.

This setup installs dependencies and checks imports/resources only. It does not fit TF-IDF, train classifiers, allocate validation folds, or run an application. Actual training remains a separately approved step.

## Optional semantic environment (v3, 29 October 2026)

The approved local MiniLM experiment uses `.venv-semantic`; the original `.venv`
and `requirements.txt` remain unchanged. Its complete package lock is
`requirements-semantic.txt` (Python 3.12, Sentence Transformers 6.2.0, Torch 2.15.0,
Transformers 5.21.0). The saved encoder manifest pins the revision and every file hash.
Use the semantic interpreter explicitly; the default VS Code interpreter remains
the smaller classical environment. No paid API key is required.

To restore this optional environment and public encoder after cloning:

```bash
python3.12 -m venv .venv-semantic
.venv-semantic/bin/python -m pip install -r requirements-semantic.txt
.venv-semantic/bin/python -m pip check
.venv-semantic/bin/python work/prepare-semantic-v3.py
```

The restore script downloads only the recorded model revision, verifies its hashes,
and never sends student questions. Reuse the local `.nltk_data` resources prepared
above. Model inference uses local files only. `.venv-semantic/`, `.cache/` and
`*.joblib` remain ignored by Git. Downloaded encoder files and model binaries must
exist locally to use the saved classifier; the manifest alone is not a model.

See [v3 results and prediction command](nlp-results-v3.md). Training/evaluation were
already completed; these reproduction commands intentionally reject existing output
directories and should only be used in an approved fresh run with prior evidence preserved:

```bash
PYTHONPATH=ml/src HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false \
  .venv-semantic/bin/python -B -m university_nlp.train_v3
PYTHONPATH=ml/src HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false \
  .venv-semantic/bin/python -B -m university_nlp.evaluate_v3
```

Local success and download size do not establish free cloud-hosting feasibility.
