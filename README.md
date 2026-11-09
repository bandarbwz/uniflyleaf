# University Student Assistant

**7 November 2026 — local candidate:** Hybrid source retrieval, reranking and a normally one-call answer path are implemented. The matching expected source reached the prompt in 20/20 development and 10/10 reserved wording cases. This is not answer accuracy. Live source review already identified unsupported generated detail; do not release. See [implementation, evaluation and limits](docs/hybrid-retrieval-v3.md). No new deployment or push.

**Current direction — 4 November 2026:** Launch with City University only and a pending university-addition request workflow. Source-passage retrieval and local request endpoints now exist; the LLM conversation layer is pending account setup and acceptance. The user's v4 conversations demonstrate unresolved understanding/context failures despite passing earlier tests. Keep assessed classifiers and their results. Vercel/Cloudflare is a feasibility decision, not a migration already performed. See the [current plan, implementation status and next steps](docs/project-plan.md); older runtime/architecture statements below are historical. The latest approval covers this local foundation and documentation, not public deployment or resuming the paused GitHub push.

**Current runtime — structured v4:** Approved local intent/slot understanding now handles tuition-amount questions, reversed grade wording and passing-requirement clarification with programme follow-ups. All 160 tests passed. The existing broad regression audit remains 78/84; no independent accuracy claim is made. Sources, knowledge and assessed models are unchanged. No push or deployment was performed. See [v4 behavior and limitations](docs/handbook-answering-v4.md). Earlier runtime notices below are historical.

**Current handbook v3 — 30 October 2026:** The approved broad local upgrade is complete: 168 source-linked cards, 167 family mappings, 59-page coverage review, hybrid semantic/character retrieval, programme-aware grades, limited session follow-ups and actionable nonanswers. All 130 tests passed. The 84-case developer audit improved from 57 to 78 expected routes after fixes; the final observed regression sample had zero incorrect affirmative routes and zero citation mismatches. These are development results, not independent accuracy or a guarantee. Six route mismatches remain documented. ML/data/source artifacts are unchanged. This version has not been pushed or deployed; Vercel remains classification-only. Older status paragraphs below are historical. See [handbook v3](docs/handbook-answering-v3.md).

**Retrieval update — 30 October 2026:** Approved local paraphrase improvements and terminal trial are implemented. The same fresh 36-case set produced 22 expected routes with v1 and 30 with v2; six v2 cases abstained. No incorrect affirmative-answer routes or citation mismatches were observed in this limited same-developer evaluation. All 88 tests passed. Source knowledge and ML evidence are unchanged; v1 is preserved. Run `./try-handbook.command` for English questions with page citations. See [retrieval v2](docs/handbook-answering-v2.md). Vercel remains classification-only.

**Handbook answering update — 29 October 2026:** The user approved uploading the hosting changes and starting cited handbook answers. Hosting code was pushed to the private repository in `27b0649`. The local answer backend now has 26 reviewed cards, all 59 extracted source pages, exact quotations and page/source citations, clarification and abstention. All 81 tests passed. New-wording checks matched 20/36 expected routes, with 16 missed topics and no incorrect affirmative-answer routes observed; this is limited development evidence, not release acceptance. The answer endpoint is local only; the protected Vercel deployment remains classification-only. See [handbook answering v1](docs/handbook-answering-v1.md). Frontend, accounts, persistence, quotas and feedback remain unfinished.

**Hosting update — 29 October 2026:** The approved Vercel feasibility experiment is complete: a protected staging API runs the unchanged v3 classifier on Hobby in sin1, using the Large Functions beta. Real POST classification and invalid-input checks passed; all 56 tests passed. This is a classification-only hosting check, not a complete backend or a public release. Handbook answers, accounts, persistence, quotas and feedback remain next. See [hosting evidence](docs/hosting-feasibility-v1.md). Earlier deployment-pending statements below are historical.

A handbook-based university inquiry project for the NLP group assignment. The assessed core is classical text classification with TF-IDF, Logistic Regression, and LinearSVC. The planned product adds reference-based answers and a Python backend, followed by a Next.js/Three.js website on Vercel.

## Current status

Latest completed experiment: **v3**, reviewed on 29 October 2026. The approved MiniLM v3 experiment is complete (96 configurations). The >90% target was not reached. Training-selected LinearSVC scored 78.97% accuracy / 78.15% macro F1 on the previously observed 214-row holdout; RBF SVM scored 81.31% / 81.15% but was not selected by training validation. These are exploratory figures, not fresh independent evaluation. Data, groups, references and v1/v2 evidence remain unchanged. The separate local semantic environment and encoder are ready; handbook answering and application/deployment work remain unfinished. See [v3 results](docs/nlp-results-v3.md) and [protocol](docs/nlp-v3-protocol.md). The v1 baseline below remains preserved.

- Data review complete: 1,080 retained questions, including 23 auxiliary examples.
- Frozen core experiment: 843 training questions and 214 final-test questions, all 18 categories on both sides, with no shared split groups.
- NLP v1 complete: commented preprocessing, TF-IDF, Logistic Regression, LinearSVC, grouped tuning, calibration, saved models, and held-out evaluation.
- Selected calibrated SVC: 77.57% test accuracy and 0.7638 macro F1. The 0.80 macro F1 project target was not met. Logistic Regression reached 78.97% accuracy and 0.7862 macro F1.
- No handbook answer generator or backend/frontend application has been implemented. See [results and limitations](docs/nlp-results-v1.md).
- Zero spending remains a project constraint. This repository is intended to remain private.

## Start here

1. Read [AGENTS.md](AGENTS.md) before project work. Communicate with the user in Arabic; write project Markdown in English. Review sources and request approval before new execution tasks.
2. Follow [environment setup](docs/environment.md) and [architecture](docs/architecture.md).
3. Use the existing [frozen train/test split](data/splits/v3/README.md); never regenerate it to improve scores.
4. Read the [NLP implementation guide](docs/nlp-implementation.md) and [v1 results](docs/nlp-results-v1.md). The approved v1 training/evaluation phase is complete.
5. Obtain approval for a new quality experiment or the Vercel feasibility check before execution. Build the backend before all frontend work.

## Repository layout

```text
references/          Original assignment, handbook, source CSV, and announcements
data/processed/     Reviewed dataset versions
data/review/        Corrections, source mappings, and semantic groups
data/splits/v3/     Frozen train/test files and verification evidence
docs/               Requirements, architecture, experiment plan, and data reviews
ml/src/university_nlp/  Reusable preprocessing, training, evaluation, prediction
ml/tests/           Behavior, leakage, calibration, and saved-evidence tests
ml/notebooks/       Reserved for exploration using the shared Python package
backend/src/university_api/  Reserved for the Python application backend
backend/tests/      Reserved for backend checks
web/                Reserved for the final frontend phase
configs/            Frozen experiment and diagnostic configurations
artifacts/          Frozen v1/v2/v3 evidence and local ignored trained models
outputs/            Reports, figures, metrics, and historical context
work/               Historical data preparation and verification scripts
```

The `ml` package is implemented and runnable locally. The `backend` and `web` directories remain scaffolding. Reference/source caveats are recorded in [the completed data review](docs/data-review-v3.md). A valid classification label does not guarantee a supported policy answer.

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

## Local classifier demonstration

```bash
source .venv/bin/activate
export PYTHONPATH="$PWD/ml/src"
python -m university_nlp.predict "How do I renew my student pass?"
python -m pytest -q
```

The command returns a category, classification probabilities, and processed text; it does not return a handbook answer. Local model binaries are ignored by Git. Do not rerun or overwrite the frozen experiment to improve its test results.
