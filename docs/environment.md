# Local Development Environment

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
