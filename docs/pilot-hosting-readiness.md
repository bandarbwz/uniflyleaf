# Preparing UniFlyleaf Pilot on the existing deployment

This is the preparation handoff, not permission to deploy or a hosted acceptance
record. On 26 November 2026, the existing hosting connections were verified and
automatic Git-triggered builds were paused. No build, deploy, promotion, live
inference, Supabase change, or credential change was performed. The live legacy
release and the isolated local previews remain in place.

## Verified preparation

Both [Vercel](https://vercel.com/devbandar/university-student-assistant/settings/build-and-deployment)
and [Render](https://dashboard.render.com/web/srv-dbonp9vf3r2c73bpbtig/settings)
remain connected to the existing private GitHub repository
`bandarbwz/university-student-assistant`. Render continues to track `main`.
Vercel's Ignored Build Step is set to **Don't build anything** until the
coordinated release. Render's **Auto-Deploy** is **Off**. Its dashboard still
shows the previous live deployment (`6f595e6`). The service is Blueprint
managed. Recheck that the off setting is retained before any future Blueprint
sync. Do not use a sync, push, deploy hook, or manual deploy during preparation.

| Surface | Target and final build mapping |
| --- | --- |
| Vercel | Existing `university-student-assistant` project, preset **Other**, root `web`, output `.`. `web/vercel.json` defines `npm ci --prefix chat` and `npm run build:pilot --prefix chat`. The build writes `web/pilot/hosted-assets`. The existing same-origin `/api/:path*` rewrite targets `https://university-handbook-pilot.onrender.com`. |
| Render | Existing `university-handbook-pilot` service, repository root, Python. Build is `pip install -r requirements-render.txt && python work/prepare-hybrid-v3.py`, with `/health` for liveness. Repo build settings specify Python `3.12.12`, `PYTHONPATH=backend/src:ml/src`, and offline ONNX retrieval at runtime. The saved live start command remains legacy. The release candidate in `render.yaml` selects `python -m university_api.serve_chat --host 0.0.0.0 --pilot-only` only on explicit activation. |
| Supabase production | Existing project `qxowsytjuqrlwxdlkexk`, origin `https://qxowsytjuqrlwxdlkexk.supabase.co`. Render uses its matching public publishable/anon key. The production frontend origin is `https://uniflyleaf.vercel.app`. |
| Supabase staging | Existing separate project `rslxyuiinsomjlpoatti`, origin `https://rslxyuiinsomjlpoatti.supabase.co`. Use only its own publishable key and a separately approved HTTPS staging frontend and backend origin. No staging host or production-to-staging proxy was configured in this step. |

Saved to the existing Render service with **Save only**, for the next deployment:

| Non-secret key | Value |
| --- | --- |
| `PILOT_HOSTED_ORIGIN` | `https://uniflyleaf.vercel.app` |
| `PILOT_SUPABASE_PROJECT_REF` | `qxowsytjuqrlwxdlkexk` |
| `PILOT_GROQ_MODEL` | `openai/gpt-oss-120b` |
| `PILOT_GEMINI_MODEL` | `gemini-3.5-flash-lite` |

The existing `GROQ_API_KEY`, `SUPABASE_URL` and
`SUPABASE_PUBLISHABLE_KEY` names were present. Their values were not changed.
`GEMINI_API_KEY`, `PILOT_USAGE_WORKER_SECRET` and
`PILOT_KNOWLEDGE_UPLOAD_SECRET` were not present as service variables and
remain a separate secure setup step. No secrets belong on Vercel for the
hosted Pilot Auth path. The browser obtains only the publishable project
configuration from the backend. Pilot and live-provider activation flags
were not changed. In particular, do not set `PILOT_RUNTIME_MODE=application`
by itself while the older start command is still in use.

| Supabase migration ledger, read only | Latest applied | Newer local files |
| --- | --- | ---: |
| [Staging](https://supabase.com/dashboard/project/rslxyuiinsomjlpoatti/database/migrations) | `202611200004` | 29 |
| [Production](https://supabase.com/dashboard/project/qxowsytjuqrlwxdlkexk/database/migrations) | `202611190001` | 34 |

Both hosted ledgers lack `202611220210` and `202611220211`. The local tree
contains 40 migration files in total. Before release, reconcile the full
ordered migration list with each project's history, not just the last two
versions. Apply any migrations only in a separately approved database step.
Do not link or apply the local City test data, roles, secrets, or receipts to
either hosted project.

**Next milestone:** complete the frontend. For the separately approved
release window, select one final Git revision for Render and Vercel, confirm
the migration and secret gates below, and decide how to lift the Vercel build
skip only when the intended release is ready. No release work is authorized
by this document.

## Existing services and boundaries

- **Render:** keep the existing service name and build contract in `render.yaml`.
  With no hosted Pilot opt-in, the start command remains the legacy service. With
  explicit hosted opt-in, the same service starts
  `python -m university_api.serve_chat --host 0.0.0.0 --pilot-only`. This avoids
  exposing a second, legacy inference route that would share the real provider
  secrets without using the Pilot ledger. The hosted cutover therefore requires
  a separate review of remaining legacy consumers and a rollback window.
- **Vercel:** continue to use the existing `web/` project and its same-origin
  proxy to the existing Render service. `npm run build:pilot --prefix chat` builds
  the existing TSX and HTML templates, not a second UI. Only the named /pilot
  routes are rewritten. They use the approved login templates and shared CSS.
  The legacy rewrites and landing pages are unchanged, and the artifact does not
  serve /pilot/dev, /pilot/local-auth, or other synthetic developer pages. The
  browser setup is inaccessible when the backend gate is disabled.
- **Supabase:** use the same authenticated PostgREST/RLS contracts. Supabase
  verifies each browser bearer independently of its front-end route. Hosted
  browser login uses a distinct, project-specific PKCE session namespace. It
  reads only the public publishable key from the validated backend response.
  Browser requests stay same-origin and send only the exact allowlisted site
  marker and bearer. Cross-origin requests get no CORS grants, and no cookies
  authorize Pilot calls. The marker is not a replacement for RLS or authentication.
- **Private originals:** retain the existing private-Postgres storage for this
  rollout. Do not publish a Storage bucket or public URLs. All original file
  delivery goes through authenticated Pilot routes with source, tenant, and
  audience checks. An object-storage migration is separate work if capacity
  measurements later justify it.

## Required Render and application configuration

| Setting | Requirement |
| --- | --- |
| `PILOT_HOSTED_ENABLED` | Absent or `false` by default. An intentional `true` enables the guarded listener, not production rollout permission. |
| `PILOT_RUNTIME_MODE` | `application` for hosted Pilot. Controlled acceptance continues to use the isolated launcher. |
| `PILOT_HOSTED_ORIGIN` | One exact HTTPS frontend origin. The production branch permits only the existing frontend origins. Do not include wildcard, path, or trailing slash. |
| `PILOT_SUPABASE_PROJECT_REF`, `SUPABASE_URL` | Exact matching ref and HTTPS project origin. Staging must match its independently reviewed staging project and site values. |
| `SUPABASE_PUBLISHABLE_KEY` | Matching public publishable/anon key only. Never a service-role key. |
| `PILOT_TENANT_CHAT_ENABLED`, `PILOT_MEMBERSHIPS_ENABLED`, `PILOT_PUBLICATIONS_ENABLED` | Explicit `true` for the shared Pilot routes. |
| `PILOT_ALLOW_LIVE_PROVIDERS`, `PILOT_GROQ_MODEL`, `PILOT_GEMINI_MODEL` | Approved application configuration and exact implemented model pair. |
| `GROQ_API_KEY`, `GEMINI_API_KEY`, `PILOT_USAGE_WORKER_SECRET`, `PILOT_KNOWLEDGE_UPLOAD_SECRET` | Load only through the backend secret manager. Install corresponding private DB configuration through the reviewed migration/operations path. Never put these values in a build, frontend env, or logs. |
| `PILOT_GROQ_TIMEOUT`, `PILOT_GEMINI_TIMEOUT` | Optional bounded backend timeout overrides. Do not claim the browser performance target without measurement. |
| `PILOT_LOCAL_OCR` | Optional `1` after verifying the host binaries. Keep it off and use verified manual transcripts if the host cannot provision them. |

A separate, reviewed database authorization must permit the provider account pair,
rates, spending bounds, tenant, and current evidence. The environment flags on
their own do not send university data. Build the pinned encoder/reranker and
tokenizers using the existing verified resource preparation; query-time retrieval
remains offline. For Linux OCR, provision administrator-owned binaries at
`/usr/bin/tesseract`, `/usr/bin/pdftoppm` (scanned PDFs), English traineddata and
`libseccomp.so.2`. Suggested Debian package names are `tesseract-ocr`,
`tesseract-ocr-eng`, `poppler-utils`, and `libseccomp2`; this handoff does not
install them or assert they are available on the current Render plan.

## Hosted rollout sequence and rollback

1. Use an independently isolated staging Supabase project and an approved staging
   web origin. Preserve existing data, verify a restorable backup, review and
   apply only reviewed additive migrations through the database operations path.
   Never repurpose a local database, worker secret, or receipt journal.
2. Configure server-side values, the public browser auth allowlist, and the exact
   Supabase redirects `/pilot/login/` and `/pilot/login/?flow=recovery` at the
   selected HTTPS site. Run the static build in the same frontend project. The
   future staging artifact must rewrite `/api/:path*` to its approved staging
   backend, not the checked-in production proxy.
3. Confirm `/health` for process liveness and `/ready` for reachability of the
   expected Supabase migration through the approved project. `/ready` is
   read-only, uses the publishable key, and never calls inference. Browser
   authentication is unavailable when the migration readiness check fails.
   These checks do not verify provider billing, tenant authorization, OCR
   availability, mail, DNS, or browser latency.
4. Before cutover, commission real hosted application intake, verified DNS, and
   invitation/email delivery. Keep synthetic mailbox, delivery and DNS proof
   routes inaccessible. Intake and invitation creation/resend paths that rely on
   synthetic services are intentionally closed in the hosted listener today.
   Complete a staging launch and full hosted acceptance before enabling them.
5. Verify the existing landing and authorized private references in staging,
   permission denials, tenant isolation, captured billing, and worker limits.
   Use separate test evidence and actual browser measurements for the live
   acceptance round.
6. Roll back traffic to the previously approved artifact and disable the hosted
   Pilot opt-in/provider authorization if any gate fails. Keep migration/audit
   history and existing credits, and never restore by deleting question rows or
   wiping a ledger. Restore a database snapshot only through a separately
   approved recovery plan.
