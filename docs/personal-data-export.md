# Personal JSON export — local implementation (Steps 3 and 3B)

20 November 2026. **Not deployed or production-verified.** Step 3's single-file exporter is preserved; Step 3B adds large-account parts and a final manifest. No production data/settings, backups, legal pages, account deletion or Cron activation were changed.

## User flow and endpoints

Settings → Account → **Export My Data** starts verification. The user signs in again to the same account with password or Google, then downloads:

- Small account: one `uniflyleaf-my-data.json`, same `uniflyleaf.personal-data.v1` schema and 8 MiB safety bound as Step 3.
- Large account: numbered `uniflyleaf-{export_id}-part-{number}.json` files, followed by `uniflyleaf-{export_id}-manifest.json`. Each is valid JSON. Account settings keeps its existing design; controls show incomplete progress, next-part/manifest actions and an explicit previous-part re-download.
- Each click receives and verifies one bounded part before starting its browser download. This avoids holding the entire account in browser/server memory or silently relying on permission for many automatic downloads. Keep all exact numbered filenames with the manifest; a started browser download is not proof the user saved it to disk.
- Resume in the same browser/session from saved session-storage progress, including after a page refresh. A network interruption can replay the same request and recover the identical part, without skipping or advancing twice. An earlier part can also be re-downloaded by number using the current continuation. Finalization retains these controls until expiry; new verification intentionally starts a different export.

Authenticated POST endpoints:

| Route | Body | Result |
| --- | --- | --- |
| `/api/account/export/start` | `{}` | One-use verification challenge, five-minute expiry and available sign-in methods |
| `/api/account/export` | `challenge_id` | Complete small export or bound multipart session descriptor; repeated large requests resume only that export |
| `/api/account/export/part` | `export_id`, `continuation`; optional `requested_part` | Next prepared part, idempotent replay, or an already-generated numbered part |
| `/api/account/export/manifest` | `export_id`, final `continuation` | Final complete manifest only after all source entries were traversed and the account version still matches |

No route accepts a user ID, arbitrary offset, table name or source cursor.

## Authentication and authorization

The existing Step 3 proof is retained: backend validates the registered user with Supabase; RPCs independently derive auth.uid() from the Supabase-verified JWT. Starting an export requires a different, live same-user Auth session and a recent password or Google OAuth AMR since the challenge was issued. JWT refresh/new iat alone cannot start an export. Google retains the approved `/auth/` PKCE callback with account selection; it may use Google SSO rather than new Google password entry. Normal email verification and recovery callbacks remain separate.

The challenge is consumed once. A large export binds its owner, verified session_id, revision and random export ID in a unique ticket-linked row. Continuations are random opaque pairs of UUIDs (72 characters), stored server-side; clients cannot select cursors. Every part/manifest/replay checks the owner, live same session, expiry and version. A token alone is insufficient. Refresh of that same session may continue an already authorized export; a different login session cannot use it or repurpose its proof for unrelated exports.

Helpers, version rows, session rows and part receipts are not readable/callable directly by PUBLIC, anon, authenticated or service_role roles; only reviewed entry RPCs are granted to authenticated users. No admin key is required or exposed. SECURITY DEFINER helpers have an empty search_path and explicit ownership filters. Production function-owner Auth privileges still require verification before deployment.

## Exactly what is exported

Single-file schema:

- Envelope: `format`, `complete`, `exported_at`.
- `account`: `id`, `email`, `created_at`, `email_confirmed_at`, `providers` (names only).
- `profile`: null or `name`, `university`, `photo` (null or Base64 binary object).
- `conversations`: `id`, `title`, `revision`, `updated_at`, `pinned`, `title_custom`.
- `messages`: `conversation_id`, `turn`, `question`, `context_query` (stored last_query), `answer`.
- `answer`: `status`, `text`, `sources`; each source: `id`, `title`, `pdf_page`, `quote`, `document`.
- `feedback`: `id`, `conversation_id`, `note`, `created_at`.
- `university_submissions`: `id`, `name`, `status`, `created_at`, `handbook` (Base64 PDF object).
- `usage`: `day`, `used`, for this user only.
- `guest_trial`: null or `completed_at`, `question`, `answer`, only when owned by this identity and still eligible under Step 2 retention. Expired, unknown-age or removed guest content is not re-exposed.
- Binary object: `encoding` (base64), `media_type`, `data`.

Multipart contains the same eligible data. Metadata records refer to a photo/PDF `attachment_id`; separate bounded entries carry that attachment's bytes. The reconstruction tool restores the single-file schema above. There is no sidebar/rowset pagination limit or silently omitted category.

No raw Auth/identity metadata, password/hash, access/refresh/provider token, API key, session ID, AMR, global abuse counter or unrelated user's record is exported. Continuations/cursors remain in transport/browser/server security state, not downloaded part/manifest files. User-authored text remains literal: this is not a secret/PII redactor for text a user previously typed.

## Consistency: no falsely complete export

Small exports keep the existing STABLE single-statement snapshot builder. Large exports do not create private snapshot files or duplicate user content in database export tables. Instead:

1. Version triggers increment a monotonic per-owner revision for changes to chats/turns/feedback/profiles/submissions/usage/guest content and exported Auth email, confirmation time, creation time and provider linkage. Raw non-exported identity metadata and global guest counters do not invalidate another account's export.
2. Each part/finalization locks that revision row for share while reading; a writer cannot commit its revision change midway through that protected read. A part builder reads its bounded entries from a consistent STABLE function snapshot.
3. Any intervening change, even changed back later, invalidates continuation/replay/finalization with HTTP 409. The user must restart a newly verified export. Already downloaded partial files never get a complete manifest for that invalidated session.
4. Source traversal uses server-owned keysets (UUIDs, chat+turn, chat+feedback UUID and dates), byte offsets and receipts. Repeated tokens reproduce the same numbered part and next token; concurrent requests cannot advance the same token twice.
5. The final manifest requires actual end-of-data and a matching version, rather than trusting a client flag/count. The guest-content expiry can shorten session lifetime, preventing a long export from bypassing its retention window.

This is a change-detecting export, not a guarantee it continues while the user chats/edits. Avoid changing account data during multipart download. Missing client progress or an expired/invalidated session requires a new export, not silently merging older files.

## Parts, manifest and reconstruction

Part schema: `uniflyleaf.personal-data.part.v1`, `export_id`, `part_number`, `payload_json`, `sha256`, `chain_sha256`. payload_json is the exact JSON string of an entries array. Each entry has `section`, `record_id`, `encoding`, `offset`, `total_bytes`, `data`. Data is Base64 of a UTF-8 JSON record slice or raw attachment slice. Byte offsets preserve split Unicode sequences exactly.

SHA-256 is calculated over UTF-8 payload_json. The ordered chain begins with 64 zeroes and updates as SHA256(previous_chain + decimal_part_number + ':' + payload_sha256). Thus missing, reordered, mixed or altered parts cannot match the final chain. Checksums validate against the manifest received through the authenticated connection; they are not an independent digital signature of the operator.

The fixed-size JSON manifest describes schema, export ID/time, part count, exact filename pattern, chain root, all section record counts and reconstruction instructions. It does not aggregate an unbounded list of per-part descriptors. Offline reconstruction verifies every numbered part, chain, offsets, total bytes, unique chunks, record counts and referenced attachments before publishing a complete file.

Run locally in the checkout, with downloads in a private directory:

```sh
python3 scripts/reconstruct-personal-export.py /private/path/manifest.json /private/path/complete.json
```

The tool uses a new private temporary SQLite database to validate/rejoin chunks without holding all attachments/history in memory, streams Base64 attachments into an atomic private output, refuses to overwrite existing output, and removes its scratch files. No network or credentials are used. Metadata parsing is per record and capped at 16 MiB as an offline-tool safety bound; this does not truncate the downloaded parts. Unexpected oversized individual metadata records fail clearly rather than publishing a false complete file. Normal application field/output bounds are far smaller; this tool limit is not an account-total/binary limit.

## Memory, size, rates and expiry

- Small response: at most 8 MiB, with conservative preflight and final checks.
- Part: at most 64 entries and 256 KiB decoded bytes; each slice at most 128 KiB. Transport rejects a part/manifest response above 768 KiB. The manifest itself stays small through counts and a rolling chain.
- Photo/PDF content is read in bytea slices, not account-wide Base64 aggregation. Database metadata processing is one source record at a time; memory can scale with that individual source record, not the total history. The browser/backend handle one response, not an account-sized Blob.
- An independent one-slot backend export semaphore is retained; chat keeps its separate capacity/queue.
- Start/single requests retain four/minute per validated user and three verification starts/hour in PostgreSQL. Part/manifest requests use a separate 60/minute backend budget; SQL part reads/replays also have a 60/minute session budget. Too many requests fail explicitly, without skipping data.
- Multipart lifetime is one hour from creation, shortened to any included guest-content expiry. Refresh can resume the same authorized session, but expiry cannot be bypassed. Extremely long downloads may need restart; this is not an unlimited-duration promise.
- Starting another verification does not prune a still-active export. Ticket/session/receipt pruning is opportunistic on later owner requests, with FK cascades; no new scheduled cleanup is activated. Version counters and unused expired security receipts still need an approved lifecycle. They contain no question, answer, PDF or photo copies.

Responses retain no-store/private, nosniff and no-referrer. No private temporary export URL or server disk export is created. Part receipts contain only cursors/tokens/hashes and control metadata; payloads are recomputed under the unchanged-version guard. Logs never include contents, credentials or raw provider errors.

## Local files and migration order

Apply only after separate approval, in order: Step 2 `202611190002_guest_content_retention.sql`, Step 3 `202611200001_personal_json_export.sql`, then Step 3B `202611200002_multipart_personal_export.sql`. Nothing has been applied to production. The new candidate adds version/session/receipt tables, narrow trigger/RPC helpers and keyset indexes; it does not purge account data, install an extension, schedule a job or activate guest cleanup.

Step 3B files added/updated:

- `supabase/migrations/202611200002_multipart_personal_export.sql`
- `backend/src/university_api/personal_export.py`, `serve_chat.py`
- `backend/tests/test_personal_export.py`, `test_guest_retention_postgres.py` (synthetic Auth schema only)
- `backend/tests/test_export_reconstruction.py`, `test_multipart_postgres.py`
- `web/chat/src/lib/export-parts.ts`, `personal-export.ts`, `account-data.ts`
- `web/chat/src/components/ExportDataAction.tsx`, `web/chat/preview-assets/chat.js`
- `web/chat/tests/export-fixture.cjs`, `multipart-export.test.cjs`, `personal-export.test.cjs`, `ui.test.tsx`, `run.cjs`
- `scripts/reconstruct-personal-export.py`
- `docs/personal-data-export.md`

Auth callback/security flow, landing design/CSS, existing AI model/behavior, quota/auth settings, guest Cron and legal drafts are preserved.

## Verification and known limits

Focused local tests cover small exports, 1,105 chats/messages/feedback, two 5 MiB PDFs with exact decoded hashes, complete reconstruction, repeated and previous-part downloads, tampered/expired tokens, cross-user/session attempts, UTF-8 boundaries, missing/duplicate/mixed/corrupted files, record counts, changed-back data, unrelated accounts, active-session pruning and private-helper access. Native PostgreSQL testing observes a writer blocked by the version lock, confirms the part reads original data, then rejects continuation after the writer commits. Python reconstruction allocations stay below 8 MiB in the >10 MiB fixture; this is not a full Render RSS/load test.

The old large-export test initially expected HTTP 413 and was updated to the newly required multipart behavior. Native concurrency test instrumentation initially attempted a correctly restricted private helper, then depended on buffered psql output timing; it now holds the fixture transaction open via interactive stdin and observes the lock deterministically. These were test setup/expectation failures, not reasons to weaken access control. Final suite results follow below after verification.

Production blockers: approval to apply/deploy, actual production schema/privilege/trigger/index review, storage/capacity and security-metadata lifecycle review, real email/password and Google verification with designated accounts, and live response/proxy sizing checks. Source-level and local fixture tests do not establish deployment readiness. The one-hour window and offline per-metadata-record bound are explicit operational limits; no export is labeled complete after expiry, invalidation or missing data.

Contract references: [Supabase JWT fields](https://supabase.com/docs/guides/auth/jwt-fields), [sessions](https://supabase.com/docs/guides/auth/sessions), [OAuth browser flow](https://supabase.com/docs/reference/javascript/auth-signinwithoauth).

No production data/settings change, migration application, commit, push, deployment, account deletion, Cron activation, legal publication or backup modification occurred.

## Final Step 3B verification result

- Focused Python HTTP/security/reconstruction/guest/quota/profile/conversation/native-lock regressions: **83 passed**.
- Chat runner: **21 UI + 27 SQL/landing tests passed**.
- Existing email/password/Google callback, OTP, export-return and SEO tests: **30 passed**.
- Total: **161 passed, zero remaining failures**. TypeScript no-emit and local chat bundle build passed. Credential-pattern and whitespace checks passed. Landing, Render and Vercel configuration remain unchanged against HEAD.
- Small-export behavior and a complete >10 MiB binary export were verified locally. Reconstruction verifies exact PDF hashes, Unicode byte splits and all 1,105 fixture records per populated collection. Python reconstruction peak allocations remained below 8 MiB for that fixture; no production RSS or provider availability claim is made.
- Original private backups/restored clusters were not used. Native tests created and removed their own new synthetic clusters only. No live provider call, production mutation, commit, push or deployment occurred.

**Step 3B is implemented locally and awaits owner review.** Production schema/privilege review and separately authorized live verification are still required.


## Step 4 local integration note

The local account-deletion migration adds an account fence before export start, root download and checked multipart boundaries. The existing export implementations, proofs, fields and completeness rules are retained in private functions. Once deletion is confirmed, new export operations stop; users can optionally export **before** confirming deletion. The account fence precedes version locks to avoid a lock-order inversion with concurrent profile writes. See [account-deletion.md](account-deletion.md) for recovery, administrative-key isolation and production blockers. This note does not change the earlier Step 3/3B historical test results or imply deployment.


## Step 6 single-use authentication correction (not deployed)

Migration 004 atomically associates a verified signed Auth session with exactly one independent export ticket. Two pending challenges cannot reuse one new password/Google login; another independent export requires a separate fresh login. Multipart retries, prior-part downloads and manifest/resume continue within the same authorized operation/session. A failed root transaction rolls back the proof claim rather than returning a falsely complete file. The existing five-minute window, exact field allowlist and JSON-only download behavior remain.

The private `handbook_export_auth_uses` table contains only session/owner/ticket control IDs. It is inaccessible to browser and service-role table reads, cascades with owner/ticket deletion, and uses the existing ticket-pruning boundary (later than the usable verification window); no new retention schedule was introduced. It is excluded from personal-content exports. Production application and live provider verification remain pending.
