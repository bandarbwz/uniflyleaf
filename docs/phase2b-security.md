# Phase 2B verification — 19 November 2026

## Released changes

Application commit: `6f595e670217175be420c5bf5de9eb02741359bb`.

- Production frontend: https://uniflyleaf.vercel.app. The previous Vercel hostname remains supported.
- Vercel production deployment: `dpl_C2rDnrrL9QnuDhfd4bHUswx21kfr`, READY at that commit.
- Render: https://university-handbook-pilot.onrender.com. Environment deployment `dep-dbvd77ks728c73drqp9g`, LIVE at the same commit.
- Supabase project: `qxowsytjuqrlwxdlkexk`. Migration `202611190001_guest_retry_leases.sql` applied transactionally and recorded with its source in `supabase_migrations.schema_migrations`. Source text was compared before execution. In-transaction row-count/fingerprint checks preserved chats, turns, profiles, feedback and submissions. Both lease columns and RPC privileges were verified afterward. No user-data reset or deletion occurred.

## Email authentication

Confirmed configuration problems were custom SMTP disabled, templates containing links without the OTP requested by the UI, and an eight-digit Supabase OTP versus six frontend cells. Email PKCE callbacks also depended on verifier storage in the originating tab.

- Configured the user-created Brevo SMTP credential directly in Supabase; no credential entered the repository. Free plan: 300 emails/day; Supabase limit remains 30 emails/hour and 60 seconds between emails to the same recipient.
- Supabase OTP remains eight digits, with its existing 3,600-second expiry. Frontend fields, paste handling and copy now accept all eight digits. Server minimum password length now matches the frontend's eight-character minimum.
- Versioned templates in `supabase/templates/` include OTPs and canonical-site token-hash links. `web/auth/callback.js` verifies email/recovery hashes through Supabase; OAuth continues using PKCE. Authentication pages use `no-referrer` and `no-store`.
- Production Site URL and all four old/new authentication redirect entries were retained.
- **User-confirmed live results:** signup email received and verification succeeded; recovery email received, password changed, and email/password sign-in succeeded. Inbox receipt and password entry were performed by the user, not inferred from HTTP success.

The verified sender uses a freemail address. Brevo marks this as not recommended; no owned sending-domain SPF/DKIM/DMARC configuration was established. Do not claim domain-authenticated delivery or unlimited capacity. See [Supabase SMTP](https://supabase.com/docs/guides/auth/auth-smtp) and [Brevo sender requirements](https://help.brevo.com/hc/en-us/articles/14925263522578).

## Guest trial

Enabled after explicit approval: Supabase anonymous sign-in, `GUEST_TRIAL_ENABLED=true`, and an exact two-origin `GUEST_ALLOWED_ORIGINS` allowlist for the new and previous production hostnames.

One successful message is allowed per anonymous identity. A UUID-fenced database lease serializes requests; failed generation releases it, and abandoned leases expire after five minutes. Old reservation/finish RPC signatures were revoked. Failed attempts still count toward the existing global provider-attempt budget of 20/day. Student quotas and persistence were unchanged.

**Live verification:** one real Groq-backed guest request returned HTTP 200 with both exam-entry/time conclusions and PDF page 20 citations in 31.018 seconds. Quota changed from 1 remaining to 0, the answer persisted, and the next request returned 403 before generation. No personal student quota was used. A separate browser-only check loaded the trial UI and enabled its composer without sending another AI request.

A real guest session could not read any rows from chats, turns, profiles, feedback or submissions through Supabase RLS. Direct guest-table access was denied; student account endpoints returned 403 with the guest token; an unapproved cross-site request returned 403. Cookies were Secure, HttpOnly and scoped to `/api/guest`; tokens were absent from JSON responses.

**Limits:** the allowance identifies a browser session, not a unique human. Clearing cookies or creating another anonymous identity can obtain a new allowance. The durable global attempt budget bounds model use, not anonymous-account creation. Supabase CAPTCHA is not configured, and anonymous accounts have no automatic cleanup. The application peer-IP limiter is supplementary; reverse proxies can group legitimate users under one peer. These are limitations of the bounded pilot, not guarantees of bot resistance.

## Security review

| Item | Evidence and status |
| --- | --- |
| RLS and ownership | RLS enabled on the seven application tables checked. Ownership/RPC behavior covered by local PostgreSQL tests; live guest isolation passed. This is not a full penetration test. |
| Backend authentication | Supabase validates access tokens. Anonymous users are rejected from student routes. Anonymous requests to profile/quota return 401 on both public hostnames. |
| Secrets | Focused changed-file scan found no credential patterns or environment files. Existing production provider keys were preserved and never displayed. |
| Logging | Application failure logs contain categories/rules, not questions or access tokens. Default URL access logging is disabled. This does not audit every platform's independent logs. |
| Rate limits | Managed Supabase authentication limits retained. Global guest attempts remain capped. Provider 429 handling remains explicit, without automatic retries; the live request was not rate-limited. |
| Data minimization | Bounded question/upload sizes and session-scoped access retained. Chat, profile, feedback and guest data still persist without an approved automatic retention period. |
| Account export/deletion | No self-service account export or complete account-deletion flow exists. Conversation deletion is ownership-checked and cascades messages/feedback, but retains daily usage. Define an authenticated export/deletion procedure and retention policy before broader public operation; do not silently purge production data. |

## Google OAuth review

Google provider remains enabled; the OAuth PKCE path was preserved and regression-tested. Existing successful Phase 2A login verification was not repeated using a personal Google account in this step.

The existing Google Cloud project remains External / Testing. No sensitive or restricted scopes are configured in its Data Access screen. Branding retains UniFlyleaf and its canonical homepage, but Publish app is disabled pending Branding completion; privacy and terms URLs are blank. No client, credential or publishing status was changed. Google documents a Testing allowlist exception for basic `openid`, `email`, `profile` identity scopes: [OAuth app state](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview). Do not describe the application's brand as production-verified.

## Focused verification

- Python: `backend/tests/test_guest_trials.py` — 20 passed; `test_chat_quota.py` and `test_student_features.py` — 3 passed.
- Node: `web/auth/tests/*.test.mjs` — 11 passed; `web/chat/tests/database.test.cjs` and `guest-database.test.cjs` — 2 passed.
- Separate native PostgreSQL rehearsal: two concurrent connections produced one successful reservation and one PT409; one attempt counted, guest allowance remained available until successful completion. The local server was stopped afterward.
- Git diff validation and changed-file credential-pattern scan passed. No broad AI test suite was run.
- Both public hostnames: landing, chat and proxied options HTTP 200; anonymous profile/quota HTTP 401. Render health/options HTTP 200. Render reported the intended commit LIVE with successful startup.

Email and guest operation are live-verified. Remaining production-readiness work is explicitly listed above; do not label the entire security/privacy review complete merely from passing tests.
