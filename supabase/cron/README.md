# Guest retention — local candidate, not activated

Prepared 19 November 2026 for Phase 2C Part 2B Step 2. No production migration, cleanup, Cron activation, deployment or backup change has been performed.

## Implementation

Apply-order candidate: `202611190002_guest_content_retention.sql` follows `202611190001_guest_retry_leases.sql` and all earlier migrations. It adds `completed`, `completed_at`, `content_deleted_at`, two consistency constraints and a partial expiry index. It backfills only the successful-consumption flag from existing answers; it does not remove content or manufacture dates. Existing RPC signatures and JSON status shape remain compatible, so deployed Python, frontend, AI and registered-chat code need no changes.

Successful completion and answer storage occur in one database update. An active, matching request lease is required; expired/stale workers cannot write success or overwrite an already completed trial. Existing release behavior permits retries after failures. Valid existing result statuses are answered, clarification and unsupported; provider-unavailable and malformed statuses cannot consume a trial. Global daily attempt accounting stays unchanged, including failed attempts.

Consumption uses the durable completion flag, never content presence. Cleanup preserves that flag and completion time. The flag persists for this identity while its row exists; this is not approval to keep anonymous identities forever. Identity/minimal-marker retention requires a separate decision.

## Visibility and cleanup

Status returns no question/answer once completion is 720 hours old, even before physical cleanup. Unknown-age legacy successful content is also hidden, with used=1 and remaining=0. This avoids claiming that unknown-age content is within the allowed period. Content already downloaded to a browser or held in independent provider logs/backups cannot be remotely erased by this SQL function.

`public.cleanup_guest_content(dry_run boolean default true, batch_size integer default 100)`:

- Uses server time, accepts batches 1–1000, and defaults to count-only dry run.
- `batch_count` is the count in this bounded batch, not the total expired population.
- Targets known successful completions at least 720 hours old, with content remaining and no cleanup marker.
- Removes only guest question/answer and records `content_deleted_at`; never deletes identities, trial rows, global counters or student tables.
- Uses row locks with SKIP LOCKED for safe concurrent workers, and is idempotent.
- Returns aggregate counts only, with no user identifiers or content.
- Is executable by its database owner; PUBLIC, anon, authenticated and service_role have no execute permission. Do not grant browser or public HTTP access.

The commented `guest_content_retention.sql` template proposes an hourly job with 100-row batches. It creates no extension/job if run as-is. Logical hiding occurs at the boundary; physical deletion follows when the approved job runs. Paused databases cannot run Cron: monitor schedule failures/missed runs and catch up after resumption. No timer inside Render is used.

## Legacy policy — separate owner approval required

Successful pre-migration rows become completed=true with completed_at=NULL. Their claimed_at is the first reservation time, not a verified completion time. Content is hidden but left untouched by cleanup. They never regain a trial, including if an independently approved legacy purge later removes content. Failed/unfinished legacy rows remain unconsumed and retryable; their unknown-age content is not purged by this successful-completion cleanup.

Proposed separate policy for review: after aggregate inventory and explicit approval, remove remaining legacy question/answer with a dedicated audited, bounded operation that preserves completed flags. Record the actual removal date, not a fictional completion date. If reliable completion evidence becomes available, review it before any timestamp backfill. Neither alternative is implemented/activated here. Do not use claimed_at for automatic historical deletion.

## Read-only production observations

Existing authenticated Chrome session reached Supabase project `qxowsytjuqrlwxdlkexk` on 19 November 2026. Database Migrations lists the six expected versions through 202611190001. The Extensions view lists pg_cron as available with its toggle OFF. Neither extension installation nor scheduling was attempted. Migration history alone does not prove no schema drift: live column types, constraints, RPC definitions/ACLs and row-count aggregates still need preflight verification before applying this candidate. No private rows were opened, credentials read or production SQL executed.

## Focused local verification

- `node --test web/chat/tests/guest-retention.test.cjs web/chat/tests/guest-database.test.cjs web/chat/tests/database.test.cjs`: 9 passed. Real SQL executed in disposable PGlite databases, including exact boundary, legacy, permissions, retry/expiry, dry run, bounded cleanup, idempotency, global cap and registered-data isolation.
- `.venv-semantic/bin/python -B -m pytest -q -p no:cacheprovider backend/tests/test_guest_trials.py backend/tests/test_chat_quota.py backend/tests/test_student_features.py`: 24 passed. Actual local HTTP handler with mocked provider/storage; expiration test checks both guest session/status and rejection of another model call after removal. These mocks do not replace SQL tests.
- `.venv-semantic/bin/python -B -m pytest -q -p no:cacheprovider backend/tests/test_guest_retention_postgres.py`: 1 passed using installed PostgreSQL 17, two independent connections and a NEW private temporary fixture cluster. Concurrent claims serialize, concurrent cleanup removes once, consumption/global counters persist. The fixture cluster was stopped and removed; existing restore clusters and backups were not touched. On systems without these tools this optional test skips rather than installing software.
- First HTTP attempt failed because local socket binding was disallowed (1 failure, 20 setup errors, 3 passed); rerunning with permission for local test sockets produced 24 passes. No application fix was needed for that environment restriction.
- The existing default chat test runner now includes the new SQL retention test; no full UI or AI suite was required. No live Groq request was made. Local tests do not establish production readiness.

## Before safe production activation — do not execute yet

1. Obtain explicit approval for applying the candidate, the conservative legacy visibility behavior, and later scheduling; do not combine this with unapproved account deletion/export or legal publication.
2. Verify the target project and six base migration versions, actual guest schema/function/privilege definitions, the owner execution role, aggregate legacy counts and absence of conflicting jobs. Check expiry index/build implications for real table size. Do not log content or auth tokens.
3. Review current recoverability and a safe backup plan without deleting, rotating or modifying existing backups. Any new backup/encryption/retention action requires its own approval. Rehearse with synthetic local data first.
4. Apply only the new migration through the standard migration-history workflow after approval. It is transactional and does not purge content or create a job. Verify row counts, unchanged questions/answers, preserved successful allowances and owner-only maintenance privileges.
5. Verify deployed Python/API compatibility with a designated test identity; verify expired/legacy status hides content, retries and quotas. No paid model request is necessary to exercise SQL status/cleanup fixtures.
6. Run owner-only count-only dry run, review bounded eligible count and legacy exclusion. Perform any first destructive production cleanup only with explicit approval.
7. Separately approve/install pg_cron if needed, validate owner-role execution and schedule capacity, then activate the reviewed job once. Inspect aggregate job results and monitor missed runs; ensure no duplicate job.
8. If scheduling fails, keep status-based hiding active while diagnosing. Pause the job without removing the durable flags. Do not restore old answer-presence quota logic or erase flags as a rollback: that can reopen used trials. Keep existing backups unchanged.

Future production schema verification, activation and physical cleanup remain pending. Guest identity lifespan and legacy physical purge are unresolved owner decisions. Legal drafts and approved frontend remain untouched.
