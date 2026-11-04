# Application backend

**Current direction — 4 November 2026:** Launch with City University only and a pending university-addition request workflow. Source-passage retrieval and local request endpoints now exist; the LLM conversation layer is pending account setup and acceptance. The user's v4 conversations demonstrate unresolved understanding/context failures despite passing earlier tests. Keep assessed classifiers and their results. Vercel/Cloudflare is a feasibility decision, not a migration already performed. See the [current plan, implementation status and next steps](../docs/project-plan.md); older runtime/architecture statements below are historical. The latest approval covers this local foundation and documentation, not public deployment or resuming the paused GitHub push.

**Current runtime — structured v4:** Approved local intent/slot understanding now handles tuition-amount questions, reversed grade wording and passing-requirement clarification with programme follow-ups. All 160 tests passed. The existing broad regression audit remains 78/84; no independent accuracy claim is made. Sources, knowledge and assessed models are unchanged. No push or deployment was performed. See [v4 behavior and limitations](../docs/handbook-answering-v4.md). Earlier runtime notices below are historical.

**Current handbook v3 — 30 October 2026:** The approved broad local upgrade is complete: 168 source-linked cards, 167 family mappings, 59-page coverage review, hybrid semantic/character retrieval, programme-aware grades, limited session follow-ups and actionable nonanswers. All 130 tests passed. The 84-case developer audit improved from 57 to 78 expected routes after fixes; the final observed regression sample had zero incorrect affirmative routes and zero citation mismatches. These are development results, not independent accuracy or a guarantee. Six route mismatches remain documented. ML/data/source artifacts are unchanged. This version has not been pushed or deployed; Vercel remains classification-only. Older status paragraphs below are historical. See [handbook v3](../docs/handbook-answering-v3.md).

The initial classification-only API is implemented and verified locally and on a
protected Vercel Hobby staging deployment. See [hosting evidence](../docs/hosting-feasibility-v1.md).

- `src/university_api/service.py`: trusted v3 model loading, integrity checks and inference.
- `src/university_api/transport.py`: bounded HTTP JSON validation and responses.
- `tests/`: transport and failure-handling checks.
- `vercel/`: templates copied into a minimal deployment directory by
  `work/prepare-hosting-bundle.py`. Do not deploy this template directory directly.

All code comments and documentation are in English. The classification API keeps `answer` null; the separate local handbook endpoint returns v4 cited answers (known conversation limitations). Authentication, persistence, quotas,
feedback and full chat behavior are still planned. Keep all frontend work last.

## Local handbook answering

The initial reviewed answer endpoint is implemented separately from classification.
Run it on loopback with `PYTHONPATH=backend/src:ml/src .venv-semantic/bin/python -B -m university_api.serve_answers` from the repository root, then POST a single `question` field to `/api/answer`.
See [implementation, source evidence and measured limitations](../docs/handbook-answering-v3.md).
It has not been deployed; the Vercel packager still includes classification only.
