# University Student Assistant

A handbook-based university inquiry project for the NLP group assignment. The assessed core is classical text classification with TF-IDF, Logistic Regression, and LinearSVC. The planned product adds reference-based answers and a Python backend, followed by a Next.js/Three.js website on Vercel.

## Current status

- Data review complete: 1,080 retained questions, including 23 auxiliary examples.
- Frozen core experiment: 843 training questions and 214 final-test questions, all 18 categories on both sides, with no shared split groups.
- Project scaffold and local Python environment prepared. No model has been trained and no backend/frontend application has been implemented.
- Zero spending remains a project constraint. This repository is intended to remain private.

## Start here

1. Read [AGENTS.md](AGENTS.md) before project work. Communicate with the user in Arabic; write project Markdown in English. Review sources and request approval before new execution tasks.
2. Follow [environment setup](docs/environment.md) and [architecture](docs/architecture.md).
3. Use the existing [frozen train/test split](data/splits/v3/README.md); never regenerate it to improve scores.
4. Obtain approval for the NLP implementation and training phase. Build the backend before all frontend work.

## Repository layout

```text
references/          Original assignment, handbook, source CSV, and announcements
data/processed/     Reviewed dataset versions
data/review/        Corrections, source mappings, and semantic groups
data/splits/v3/     Frozen train/test files and verification evidence
docs/               Requirements, architecture, experiment plan, and data reviews
ml/src/university_nlp/  Reserved for the reusable NLP pipeline
ml/tests/           Reserved for meaningful pipeline tests
ml/notebooks/       Reserved for exploration using the shared Python package
backend/src/university_api/  Reserved for the Python application backend
backend/tests/      Reserved for backend checks
web/                Reserved for the final frontend phase
configs/            Experiment configuration location
artifacts/          Future model metadata; no trained model exists yet
outputs/            Reports, figures, metrics, and historical context
work/               Historical data preparation and verification scripts
```

The `ml`, `backend`, and `web` directories are scaffolding, not a functioning application. Reference/source caveats are recorded in [the completed data review](docs/data-review-v3.md). A valid classification label does not guarantee a supported policy answer.

## Data and reproducibility

The user created the dataset with ChatGPT from the supplied handbook and reported lecturer approval of this method. It is generated/curated data, not collected real student messages. Preserve original references. All current split files and hashes are committed; only question text is a model feature.

Run existing saved-data checks from the repository root:

```bash
source .venv/bin/activate
python work/data-correction-v3/verify.py
python work/split-v3/verify.py
```

Historical `.mjs` data builders use the Codex-provided `@oai/artifact-tool`, which is not required for model development. Their original outputs are already preserved. Do not install or commit machine-local `node_modules` symlinks.

Local `.venv`, downloaded NLTK resources, caches, environment secrets, and dependency directories are excluded from Git. Python versions are pinned in `requirements.txt` for recreation.
