# UniFlyleaf

[UniFlyleaf portfolio case study](docs/portfolio-case-study.md) · [Live landing page](https://uniflyleaf.vercel.app/landing/)

UniFlyleaf is a student-led handbook assistant built alongside a university NLP group assignment. The current handbook collection is City University Malaysia. The chat combines hybrid retrieval and reranking with grounded answers, follow-up questions and page-level citations.

The local release candidate includes the interactive handbook landing page, email and Google sign-in, saved conversations, settings, feedback, student quotas, conversation management and an original-PDF viewer. A feature-gated guest trial provides one attempt per anonymous identity. The guest flow has local test coverage and awaits live verification.

- [Project structure and entry points](PROJECT_STRUCTURE.md)
- [Phase 2 release handoff](PHASE2_HANDOFF.md)
- [Historical answer evaluation](docs/hybrid-retrieval-v3.md) and [data review](docs/data-review-v3.md)

## Multi-tenant Pilot

See the [Pilot hosting handoff](docs/pilot-hosting-readiness.md) for the
existing Vercel, Render and Supabase integration, and the
[administration UI design system](docs/uniflyleaf-ui-design-system.md).
The historical single-university chat and assignment commands below do not
start the multi-tenant Pilot.

## Local setup

Run commands from the repository root. Use Python 3.12 and Node.js with npm.

```sh
python3.12 -m venv .venv-semantic
.venv-semantic/bin/python -m pip install -r requirements-render.txt
npm ci --prefix web/chat
npm run build --prefix web/chat
node web/landing/build-refinements.cjs
```

The landing build also refreshes the footer bundle. To preview the website without external auth, API writes or model requests, run the isolated preview and open `http://127.0.0.1:8199/landing/`. The Chat fixture is at `/chat/preview.html?demo`.

```sh
.venv-semantic/bin/python -B scripts/preview_phase2.py
```

For the actual local chat API, prepare the pinned public retrieval assets once and start the server at `http://127.0.0.1:8082`.

```sh
.venv-semantic/bin/python -B work/prepare-hybrid-v3.py
zsh ./start-chat-api.command
```

The API reads environment variables from the launching shell. Set `GROQ_API_KEY` only for real generation. The signed-in API requires both `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. Optional runtime settings include `GROQ_MODEL`, `HANDBOOK_RUNTIME`, `CHAT_HOST` and `PORT`. The guest trial uses `GUEST_TRIAL_ENABLED` and `GUEST_ALLOWED_ORIGINS` and depends on the reviewed Supabase schema and Anonymous Auth. Keep credentials out of Git and browser code.

## Assessed NLP work

The frozen core split has 843 training questions and 214 test questions across 18 categories. The classical assessment uses TF-IDF, Logistic Regression and LinearSVC. The separate MiniLM v3 experiment remains documented with its evaluation limitations. See the [frozen split](data/splits/v3/README.md), [NLP implementation](docs/nlp-implementation.md), [baseline results](docs/nlp-results-v1.md) and [v3 results](docs/nlp-results-v3.md). Follow the project workflow in [AGENTS.md](AGENTS.md).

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
```

The command returns a category, classification probabilities, and processed text; it does not return a handbook answer. Local model binaries are ignored by Git. Do not rerun or overwrite the frozen experiment to improve its test results.
