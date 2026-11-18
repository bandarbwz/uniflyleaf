# UniFlyleaf project structure

This describes the UniFlyleaf repository layout. The VS Code settings point to the classifier's `.venv` and add both Python source directories to analysis. The chat launcher uses `.venv-semantic`.

| Area | Location and entry points |
| --- | --- |
| Landing and handbook shelf | `web/landing/index.html` loads the landing UI, with the bookshelf in `library.html`. Styles live in `styles/`, interactions in `scripts/`, and footer components in `components/`. |
| Chat | `web/chat/index.html` launches `entry.js` and the bundle built from `src/ChatWorkspace.tsx`. Components and helpers live in `src/components/` and `src/lib/`. The PDF viewer loads separately. Deployable assets are in `preview-assets/`. |
| Authentication | `web/auth/` contains the account pages, page scripts, shared session helper and browser Supabase client. |
| Python backend | `backend/src/university_api/serve_chat.py` serves health, chat, options, account, quota, conversation, feedback, university-request and guest routes. `grounded_chat.py`, `hybrid_retrieval.py` and `groq_client.py` handle answers. `private_chats.py`, `student_features.py` and `guest_trials.py` handle Supabase-backed features. |
| Database | `supabase/migrations/` holds private chat, quota, student-feature, conversation-management and guest SQL. Local rollback scripts live in `supabase/rollback/`. |
| NLP coursework and evidence | `ml/src/university_nlp/`, `data/`, `configs/`, `artifacts/`, `references/` and `outputs/` contain the assessed pipeline, frozen data, original sources and evaluation evidence. |
| Tests | `backend/tests/` covers HTTP, retrieval, grounding, provider handling, quota and ownership. `web/chat/tests/` covers the UI, landing interactions and migrations in disposable PostgreSQL. `ml/tests/` covers the assessed classifier. |
| Configuration | `render.yaml`, `requirements-render.txt`, `web/vercel.json`, `web/chat/package.json`, `web/chat/tsconfig.json`, `pyproject.toml` and `.vscode/settings.json`. |

## Hosting

Vercel serves the static frontend from `web/`. Its root rewrite serves the landing page and its `/api/*` rewrite forwards requests to Render's `university-handbook-pilot` service. Render uses Python 3.12, prepares pinned ONNX retrieval assets at build time, starts `university_api.serve_chat` and checks `/health`. Supabase supplies Auth and Postgres persistence. Groq is called from the Python backend. The separate `backend/vercel/` configuration belongs to the earlier classification feasibility demo.

## Local commands

Run from the repository root after the [README setup](README.md).

| Purpose | Command |
| --- | --- |
| Rebuild frontend assets | `npm run build --prefix web/chat` then `node web/landing/build-refinements.cjs` |
| Isolated UI preview | `.venv-semantic/bin/python -B scripts/preview_phase2.py` on port 8199 |
| Controlled browser verification with service doubles | `.venv-semantic/bin/python -B work/verify_phase2_site.py` on port 8201 |
| Actual local chat API | `zsh ./start-chat-api.command` on port 8082 |
| Focused landing checks | `node --test web/chat/tests/landing.test.cjs` |

`scripts/preview_student_site.py` on port 8198 forwards API traffic to Render. Use the isolated preview for local-only UI checks.
