# Secure account deletion — local Step 4 candidate

20 November 2026. **Local implementation only. Not deployed, production-enabled, or tested against real Google/Auth accounts.** Existing guest retention and JSON export changes remain local. No production account, configuration, backup or legal publication was changed.

## Workflow and API

Settings → Account → **Delete Account** explains irreversible deletion, immediate start after final confirmation, and separate provider/backup retention. **Export My Data** remains available above it and is optional.

1. `POST /api/account/delete/start` with `{}` validates the registered bearer using Supabase Auth, derives the owner exclusively from that identity and starts an operation-specific five-minute challenge. The database independently checks the live Auth session. At most three starts per account per hour.
2. Password users sign in again through the existing Supabase SDK. Google users explicitly start a new PKCE OAuth sign-in to the existing `/auth/` callback with account selection. Callback continuity verifies the same registered account and opens Account settings; it never authorizes deletion itself. Recovery and signup callbacks cannot be intercepted by a stale deletion marker.
3. The user types **DELETE** and presses **Permanently delete my account** as a separate action after verification. `POST /api/account/delete/confirm` accepts only `operation_id`, a random 256-bit hexadecimal `receipt`, and `confirmation`. No endpoint accepts a target user ID.
4. SQL authorizes only the matching owner and challenge: a different live same-owner session created **after** the challenge, trusted recent password/Google AMR, and explicit DELETE are required. JWT refresh/new iat alone is insufficient. The operation is consumed once, bound to the verified session, marked pending and account writes are fenced immediately. A repeated confirmation can only recover the identical operation/receipt/session, never authorize another deletion.
5. A separate backend administrative module claims a 90-second, fenced database lease. It checks Storage dependencies, reconciles whether Auth is already absent, hard-deletes using the documented Auth Admin endpoint if needed, then verifies absence through Auth Admin and SQL before returning `completed`.
6. Only verified completion clears SDK tokens, personal browser storage and the current page's in-memory state. A transient same-origin event clears other open chat tabs only when their session matches the deleted account. Other applications' storage is preserved. The recovery page checks server status again; a URL flag alone cannot display verified success.

All routes require exact approved Origin, JSON, bounded request bodies, no cookie-only authorization and no CORS grants. Responses are JSON with `Cache-Control: no-store`, `nosniff`, `no-referrer` and `Pragma: no-cache`. There is a separate two-request deletion semaphore and bounded per-process rate guard, independent of chat capacity and student quotas.

| Endpoint | Authorization | Result |
| --- | --- | --- |
| `/api/account/delete/start` | Validated registered bearer, `{}` | Challenge, expiry, available methods |
| `/api/account/delete/confirm` | Fresh operation-bound bearer, receipt, DELETE | 200 completed / 202 pending / 409 blocked; errors never imply success |
| `/api/account/delete/status` | Operation ID + matching unexpired recovery receipt | Read-only status; cannot start deletion or acquire a lease |
| `/api/account/delete/resume` | Same scoped receipt | Explicit retry/reconciliation of the already-confirmed operation only |

The receipt is generated and saved in sessionStorage **before** confirmation is sent. SQL stores only SHA-256 of it. After confirmed authorization its recovery window is 24 hours. It is a sensitive, narrowly scoped capability: possession allows checking/resuming this already-approved deletion, including after the original Auth session is gone, without selecting any other account. It is never put in URLs, persistent localStorage, downloaded exports or logs. Initial identity proof remains five minutes, single-use and operation-specific; the recovery receipt is not a new identity proof. An explicitly unaccepted receipt is discarded only after a scoped status check also rejects it; uncertain network outcomes preserve it.

Google's fresh Supabase OAuth session can use existing Google SSO and does **not** promise a new Google password/MFA challenge. No Google authentication or Auth Admin operation was performed against a real provider during this task. Production must verify the real AMR/session behavior and any enrolled-MFA requirements before enabling deletion; do not relax checks if it differs from fixtures.

## Administrative credential boundary

New server-only settings, names without values:

- `ACCOUNT_DELETION_ENABLED=true` — absent/false by default; no automatic activation.
- `SUPABASE_DELETION_ADMIN_KEY` — dedicated deployment setting for a server-side Supabase `service_role` administrative JWT, accepted by Auth Admin and PostgREST. It must belong to the same project as `SUPABASE_URL`. No key was created, read, installed or committed here. A newer secret-key format needs separate compatibility verification before use with this direct HTTP client.
- `ACCOUNT_DELETION_ORIGINS` — exact comma-separated origins. Defaults to the two existing official HTTPS frontend origins. For isolated local testing, configure only the intended localhost origin explicitly; no wildcard or reflected Origin.
- Existing `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` continue to validate normal user requests.

Only `backend/src/university_api/account_deletion.py` creates the administrative HTTP client. Normal chat, exports, quotas and guest endpoints never instantiate it. Browser bundles contain no administrative credential. Administrative requests have a 12-second timeout, 64 KiB response bound, no redirects, no automatic retries, and sanitized errors. The existing generic storage client is wrapped to report deletion-specific failures without leaking SQL/provider details. HTTP bodies, receipts, tokens, user IDs and personal content are not logged by these paths. Do not enable request/header debug logging in deployment.

Supabase's administrative role is inherently broad; endpoint isolation and scoped SQL RPCs limit application use but do not turn that key into a provider-level deletion-only credential. Protect it using the deployment secret store and restricted operator access. SQL RPC EXECUTE grants are explicit: browser roles can start/confirm only; recovery/lease/finish RPCs are service-role-only; operation rows have RLS and no direct API table grants.

## Database dependencies

Local migration: `supabase/migrations/202611200003_account_deletion.sql`, after `202611190002_guest_content_retention.sql`, `202611200001_personal_json_export.sql`, and `202611200002_multipart_personal_export.sql` and their earlier dependencies. No SQL in this task was applied to production.

| Data | Dependency / treatment |
| --- | --- |
| Auth identity, sessions and linked identities | Auth Admin hard-delete; actual provider internals require staging verification |
| `handbook_chats` | Owner FK to `auth.users`, cascade |
| `handbook_turns`, `chat_feedback` | Cascade through owned chats; messages, answers and citations are removed with their rows |
| `student_profiles` | Owner FK cascade, including the stored profile-image bytea |
| `university_submissions` | Owner FK cascade, including submitted PDF bytea |
| `handbook_daily_usage` | Per-owner FK cascade; not the global guest counter |
| `handbook_guest_trials` | Owner FK cascade if present, including content and control state for that deleted account |
| Export tickets, multipart sessions, receipts and version rows | Owner/ticket/session FK cascades; no exported files are retained server-side |
| `handbook_guest_daily` | Global abuse-prevention counters preserved, never part of account deletion |
| Shared university/handbook/model assets, migrations and schema | Preserved |
| `handbook_account_deletions` | New private operation receipt deliberately survives Auth deletion, with no content or email |

The operation row holds owner/session UUIDs only while needed for authorization/recovery, timestamps, receipt hash, lease, attempt count and a small enumerated result. Verified completion removes owner/session UUIDs from **all** prior operations for that account. No completed row retains the account identifier. Unconfirmed/failed operations still need a separately approved minimal-record retention and operator-reconciliation policy; no automatic purge job was activated. The 24-hour receipt validity is not a claim that database rows or backups are automatically purged at that moment.

### Storage

Inspected application code stores profile images and submitted PDFs in relational bytea columns, not Storage. This is repository evidence, **not** proof that production Storage is empty.

- A preflight checks `storage.objects`, accepting both current `owner_id` and legacy `owner` metadata. Missing Storage schema or unexpected owned objects results in a clear blocked state **before** Auth deletion.
- No unknown/shared Storage objects are automatically deleted, and no Storage metadata is erased with SQL. An owner-reviewed bucket/path inventory and Storage API cleanup extension would be required if production has such objects. Until then these accounts intentionally remain blocked, not falsely complete.
- Migration 003 installs the browser write fence when Storage exists. It installs the restrictive live-account policy only with table-owner privileges. Migration 004 blocks enabling deletion, starting a request or confirming it if the exact Storage policy, RLS or write fence is missing. Claim also verifies the guards before issuing a new lease. Existing permissive policies are preserved, and the restrictive policy denies stale deleted-user JWTs without giving users access to other accounts' objects. Trusted service actors remain privileged. See the [staging installation and recovery plan](staging-migration-installation.md).
- SQL finish verification checks owned Storage metadata again. Auth Admin must also return the specific `user_not_found` code, rather than interpreting a generic 404 or timeout as absence.

### Concurrency and failures

Application insert/update triggers and deletion confirmation take the same account advisory lock. Trigger guards cover profiles, submissions, messages, feedback, per-user usage, guest state, export metadata and authenticated Storage writes. FK cascades and necessary deletes remain possible. The approved guest cleanup may still **only erase** content that is already 30 days expired, leaving all durable completion/control fields unchanged; it cannot reset a used trial or restore content.

A native regression exposed a lock-order inversion between the new deletion fence and existing export version locks. The migration now puts the account fence **before** export ticket/session/version locks. Three narrow export entry wrappers retain the previous implementations and verification rules behind revoked private functions; no export fields, pagination or proof rules were weakened. The native export regression now instruments the actual checked boundary and demonstrates that a concurrent write waits and then invalidates the next continuation. Keep this order in future migrations.

Only one pending deletion is permitted per account. Row locks and expiring lease IDs serialize administrative attempts across processes. A stale lease cannot mark a newer attempt complete. A timeout does not produce success or a blind retry: explicit resume first checks whether Auth is already gone, then performs only remaining work. If even saving the failure status fails, the durable lease expires after 90 seconds and can be reclaimed.

Auth, database cascades, Storage, browser caches, external provider logs and backups are **not one atomic system**. A failed Auth API call normally leaves database data intact; an HTTP timeout may occur after the Auth transaction committed. Pending/blocked responses preserve recovery state and never claim completion. Missing/expired receipts or unresolved dependency failures require operator reconciliation of the minimal operation record, not guessed success, recreated accounts, or blanket deletion SQL. Do not retain user data in logs to make recovery easier.

## Focused verification

Local tests cover actual HTTP routing with synthetic Auth/Admin transports, password/Google proof checks against disposable SQL identities, ownership, explicit confirmation, expiry/replay/session substitution, disabled configuration, CSRF/body limits, Storage blockers, lease fencing, timeouts and idempotent recovery. PGlite tests exercise all migrations/cascades/RLS and guest-cleanup coexistence. Native PostgreSQL 17 tests initialize **new private temporary clusters**, use Unix sockets without TCP, exercise multiple independent connections and remove only their own synthetic fixtures. No restored production cluster or backup was used.

UI tests cover optional export, separate verification/final confirmation, cleared password fields, Google-only accounts, pending/blocked behavior, real callback branch execution with synthetic SDK boundaries, lost-response recovery and verified-only session cleanup. Existing guest, quota, profile, conversation and small/multipart-export regressions are included. These are **not** real Google OAuth or real Supabase Auth Admin end-to-end tests. Final counts and any failures are reported with the delivery; do not infer deployment readiness from mocks.

## Before any production activation — separate approval required

1. Confirm the actual target Supabase project, schema/migration history and all user-owned FK/trigger dependencies. Diff against this inventory; inspect unexpected public tables and Storage buckets/ownership/RLS. Do not assume local migration files equal production.
2. Obtain owner approval for the minimal operation-record lifecycle, lost-receipt/expired-receipt recovery runbook, provider exceptions, and deletion/restoration tracking. Resolve legal/security holds and enrolled-MFA requirements with appropriate review.
3. Verify an approved recoverable backup/restore procedure **without** changing existing backups. Current backup encryption, retention and deletion remain separately unapproved.
4. Test all pending migrations together in an isolated Supabase-compatible staging project, including actual Auth session/AMR fields, FK cascades and Storage migration privileges. Reload the PostgREST schema cache after schema/function changes.
5. Configure the administrative credential privately on the existing backend only, validate same-project scope and direct HTTP compatibility. Enable the feature only after the remaining checks pass; never place the key in Vercel/browser variables.
6. Test real password and Google deletion with designated disposable accounts, optional export, old JWTs through REST and the backend, multiple tabs, partial failure/reconciliation, unrelated-account isolation and preserved global counters. Confirm no unexpected Storage dependency remains. No production user deletion is authorized by this local task.
7. After separate migration/deployment approval, deploy the compatible frontend/backend together. Preserve the existing callback/domain configuration. No guest cleanup or Cron activation is included.

## Backups, restoration and legal limitations

This implements logical removal from the controlled live database/Auth system once verified, not instant erasure from Supabase/Brevo/Groq/Render logs, previously downloaded exports, browser history on other devices, Google accounts, or existing backups. It does not delete the user's Google account. Provider logs, legal/security exceptions and backup retention need documented review before publishing promises.

A historical backup may reintroduce deleted identities/data. Any approved restore runbook must restrict access during restoration and reapply a minimal deletion/reconciliation ledger before reopening the service. This local implementation does **not** establish an independently durable restore ledger; approving its location, encryption, retention and access is still required. No backup was opened, modified, rotated or deleted. Existing drafts in `docs/legal/` remain unpublished; an immediate-deletion statement becomes publishable only after actual production implementation and verification and appropriate legal review.


## Step 4 changed paths

New implementation:

- `backend/src/university_api/account_deletion.py`
- `supabase/migrations/202611200003_account_deletion.sql`
- `web/chat/src/lib/account-deletion.ts`
- `web/chat/src/components/DeleteAccountAction.tsx`
- `web/auth/deletion-state.js`

Existing integration files (prior local work preserved):

- `backend/src/university_api/serve_chat.py`
- `web/auth/account.js`
- `web/chat/entry.js`
- `web/chat/src/ChatWorkspace.tsx`
- `web/chat/src/components/SettingsDialog.tsx`
- `web/chat/src/lib/account-data.ts`
- `web/chat/src/lib/personal-export.ts`
- `web/chat/preview-assets/chat.js` (chat-only rebuilt bundle)

Tests:

- `backend/tests/test_account_deletion.py`
- `backend/tests/test_account_deletion_postgres.py`
- `backend/tests/test_multipart_postgres.py` (instrument the actual checked export boundary)
- `web/auth/tests/deletion-state.test.mjs`
- `web/chat/tests/account-deletion.test.cjs`
- `web/chat/tests/account-deletion-service.test.cjs`
- `web/chat/tests/export-fixture.cjs` (Auth FK cascades and synthetic Storage)
- `web/chat/tests/ui.test.tsx`
- `web/chat/tests/run.cjs`

Documentation: this file and `docs/personal-data-export.md` integration note. No landing CSS, section order, model, quota policy, existing reference assets, production configuration or dependencies were changed.

## Final local results

- Focused backend HTTP, Auth isolation, guest/quota/profile/conversation/export regression and native PostgreSQL group: **111 passed**.
- Chat/account UI group: **24 passed**.
- SQL/PGlite, browser deletion-service, guest/export and existing landing regression group: **41 passed**.
- Authentication callback, OTP, export-return and deletion-return/recovery group: **32 passed**.
- **208 distinct tests passed, zero remaining failures** in these selected groups. No large AI-answer suite or live provider call was run.
- Initial failures included the real export/deletion lock inversion described above, test-fixture permissions/setup mistakes and an over-broad test assertion rejecting the transient cross-tab signal. They were corrected and the affected groups passed again; the concurrency failure was not dismissed as a mock artifact.
- TypeScript validation, the chat-only bundle build, diff whitespace checks and a credential-pattern scan passed; no tracked dotenv file was found. Actual Google/Auth provider deletion remains unverified locally and is a production activation blocker, not a passed live test.


### Auth error contract compatibility

The direct HTTP client accepts only HTTP 404 with the specific `user_not_found` code, in either current `code` or legacy `error_code` form. It does not infer absence from a message string, generic 404 or timeout. This was checked against [Supabase Auth's versioned error serializer](https://github.com/supabase/auth/blob/master/internal/api/errors.go) and [Admin user loading/deletion implementation](https://github.com/supabase/auth/blob/master/internal/api/admin.go), and both formats plus a rejected generic 404 have focused HTTP tests. This source-level compatibility check is not a live provider test.


## Step 6 local corrections (not deployed)

The new `202611200004_release_safeguards.sql` adds owner-controlled database activation OFF by default. The still-unapplied 003 migration now defers browser initiation/confirmation grants until that guard exists, preventing an exposure window between migrations. Backend initiation/execution also remains OFF by default; read-only receipt status remains available during shutdown when its private status credential is present. Existing pending fences never auto-release. Already-issued external requests cannot be recalled by a flag.

A private non-mutating inspection function supports operator review only; lost/expired-receipt recovery and independent restore matching remain owner decisions. See [account-recovery-runbook.md](account-recovery-runbook.md), [deletion-ledger-proposal.md](deletion-ledger-proposal.md) and [staging-configuration.md](staging-configuration.md). No real administrative deletion, activation or backup change occurred.
