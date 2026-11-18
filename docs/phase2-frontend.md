# Phase 2 — Frontend and UX implementation

Local implementation completed on 18 November 2026. No commit, push, deployment, production migration, or production-data mutation has been performed. The current Git rollback point remains `d183780180e8b9dade3130bb48cd721472f46324` on `main` in `bandarbwz/university-student-assistant`.

## Implemented scope

1. **Conversation titles:** deterministic topic labels, normally 2–5 words, with `Student Enquiry` as the concise fallback. The first successful turn saves the title atomically through the existing save operation. No additional model requests or quota charges. The frontend shortens legacy automatic question titles for display without rewriting their stored data. A shared catalogue consistency test protects the matching SQL and frontend rules. Explicitly renamed titles are returned unchanged.
2. **System cursor:** removed custom pointer markup, scripts, styles, contrast listeners and iframe forwarding from chat, account pages, landing, library and the retained standalone landing export. Existing waves, bookshelf movement and account-card motion remain. Clickable controls use the normal pointer; selectable text remains selectable.
3. **Selectors:** custom listboxes in the existing composer, with selected-state indicators, arrow/Home/End/Enter/Escape/Tab behavior, focus restoration and viewport-constrained positioning. Configured model and university values and chat request payloads are unchanged.
4. **Conversation management:** identical right-click, Shift+F10 and ellipsis menus, pin/unpin ordering, validated 1–80-character manual titles, and the requested permanent-deletion confirmation. Server-confirmed changes update the sidebar; failed changes keep the row and show an error. Unsaved unsuccessful draft conversations cannot be managed as if they were stored conversations. Touch devices retain visible ellipsis controls.
5. **Profile synchronization:** removed the pre-load of outdated auth metadata. Display names come from the profile service and an identity-scoped cache of confirmed values. Request generations prevent earlier reads from overriding newer writes or local edits. Failed saves never enter the confirmed cache. Production profile values are not added to local storage.
6. **Reference modes:** existing excerpts plus Original PDF in the same panel. The actual existing 59-page handbook is rendered locally with PDF.js, with page controls, fit-width and 50–200% zoom, selectable source text and an external-original fallback. Both page numbering and the original document URL are preserved. Native embedding was tested first and showed a black surface in the test browser; the local renderer removes that browser-plugin dependency. PDF.js and its worker are separate assets loaded only when opening Original PDF.
7. **Assistant marks:** removed the repeated U mark from assistant replies, retained the main wordmark and student avatar, and adjusted reply spacing and screen-reader grouping.

## Backend and database

New authenticated route: `POST /api/conversations/{uuid}/manage`.

Bodies: `{"action":"pin"}`, `{"action":"unpin"}`, `{"action":"rename","title":"My notes"}` or `{"action":"delete"}`. Responses contain confirmed `conversation` metadata or `deleted` with the chat UUID. The existing authenticated Supabase session and RLS-protected lookup are used; the mutation RPC independently enforces `owner_id = auth.uid()` under a row lock. Missing/other-owner chats have the same 404 behavior. No management operation calls Groq or the quota-saving RPC.

Prepared migration: `supabase/migrations/202611180001_chat_management.sql`.

- Adds `pinned` and `title_custom` with false defaults.
- Adds the deterministic title function and owner-checked management RPC; grants execution only to authenticated users.
- Changes only the initial-title expression in the existing atomic append function. Its arguments, revision check, message insert, quota trigger and save wrapper are retained.
- Deletion uses existing foreign-key cascades to remove turns and conversation feedback. Daily usage is retained; deleting a chat does not restore allowance.

**Migration status:** applied only to a disposable, in-memory PostgreSQL test database. Not applied to Supabase.

**Rollback implications:** prefer rolling the applications back while retaining this additive schema. An optional full schema rollback is prepared in `supabase/rollback/202611180001_chat_management.sql` and was executed in the disposable database. It restores the original append function, removes the new RPC/helper and drops the two metadata columns. Back up pin/custom-title metadata before using it. Stored title text and existing chat/turn data are retained, but pin/manual-title flags would be lost. Permanent conversation deletions cannot be recovered by either application or schema rollback; recovery requires an appropriate database backup.

## Verification

- `npm run build --prefix web/chat`: TypeScript and both browser bundles passed.
- `npm test --prefix web/chat`: **16 UI/state regressions and 1 real PostgreSQL integration scenario passed**. Coverage includes both menu triggers, keyboard/focus behavior, invalid titles, deletion confirmation and failure retention, profile races and failed saves, PDF mode/page mapping, title persistence and cursor/logo removal. The PostgreSQL scenario executes existing migrations plus the new migration and optional rollback, checks real RLS/roles, cross-user RPC rejection, manual-title preservation across later turns, pin/unpin, cascading deletion and unchanged usage.
- Targeted Python HTTP/compatibility tests: **22 passed** in `test_conversation_management.py`, `test_chat_quota.py` and `test_student_features.py`. No large backend suite was rerun.
- Actual browser at **1440×900 and 390×844**: pin, right-click and ellipsis menus, rename, refresh persistence, deletion of a disposable preview fixture, saved-name reopen/refresh, selector keyboard behavior, original-PDF rendering/navigation/zoom and light/dark compatibility were exercised. Mobile document width stayed 390px; no outer horizontal overflow. Landing/library navigation and sign-in rendering remained functional with no captured JavaScript errors. No real conversations were deleted.
- Source comparison confirms `grounded_chat.py`, `policy_application.py`, `student_guidance.py`, `groq_client.py` and `handbook_chat_v3.py` are byte-for-byte unchanged from HEAD.
- The design detector was run once. Its six warnings concern retained incumbent fonts, bookshelf gradient text and the existing decorative wave. These were left intact as required by the approved visual-identity scope.
- No live Groq request was made and no personal student quota was used.

Screenshots: `outputs/phase2-frontend/desktop.jpg` and `outputs/phase2-frontend/mobile.jpg`. All visible conversations and account values in the preview are synthetic fixtures.

## Local preview and limits

Run `.venv-semantic/bin/python -B scripts/preview_phase2.py`, then open `http://127.0.0.1:8199/chat/preview.html?demo`. This uses the actual compiled components and the original handbook, with explicitly labelled synthetic conversations/profile persistence. The preview server never proxies to Render and rejects mutation/AI API calls. This is a UI preview, not evidence of a new live AI answer.

Physical iOS/Android devices, actual Supabase/PostgREST migration application and authenticated production CRUD/re-login remain post-approval checks. The title system intentionally uses lightweight topic labels rather than semantic AI summaries; unfamiliar topics use a generic short title. Old browser PDF rendering failures retain the external-original link.

## Deployment readiness and exact next steps

**READY for the approval/deployment stage based on local build, PostgreSQL, HTTP and browser verification. Not deployed or production-verified.**

1. Obtain explicit approval for the migration, rollback implications, commit/push and deployment. Back up existing chat metadata and verify the current deployed GitHub/Render/Vercel rollback versions before changing production.
2. Apply `202611180001_chat_management.sql` through the existing Supabase migration process. Do not deploy the new backend against the old schema: its sidebar query includes the two new columns. Keep existing auth/RLS policies, credentials and quota triggers.
3. Stage only the reviewed Phase 2 source, tests, migration/rollback, documentation and generated static assets. Rebuild with `npm ci && npm run build` inside `web/chat` if regenerating assets. Verify the pinned worker, renderer and PDF.js license are included. Commit on `main`, push normally to `bandarbwz/university-student-assistant`, and verify the exact remote SHA.
4. Deploy that SHA to the existing Render service `university-handbook-pilot` and the existing Vercel frontend using its existing configuration. No new service or model change. Preserve the pre-deployment version identifiers for rollback.
5. Smoke-test health/options and anonymous 401s, then use an independent disposable test account to verify pin/rename persistence after re-login, cross-user protection, deletion of only a newly created disposable chat and profile save/reopen. Verify original-PDF page mapping on desktop and a physical phone. Confirm no quota change from management actions. A live AI test is a separate authorized verification, not inferred from these UI results.

## Changed files

- `backend/src/university_api/private_chats.py`
- `backend/src/university_api/serve_chat.py`
- `backend/tests/test_conversation_management.py`
- `docs/phase2-frontend.md`
- `outputs/phase2-frontend/desktop.jpg`
- `outputs/phase2-frontend/mobile.jpg`
- `scripts/preview_phase2.py`
- `supabase/migrations/202611180001_chat_management.sql`
- `supabase/rollback/202611180001_chat_management.sql`
- `web/appearance.css`
- `web/appearance.js`
- `web/auth/auth.css`
- `web/auth/create-new-password/index.html`
- `web/auth/index.html`
- `web/auth/motion.js`
- `web/auth/reset-password/index.html`
- `web/auth/sign-in/index.html`
- `web/auth/sign-up/index.html`
- `web/auth/verify-email/index.html`
- `web/chat/build.cjs`
- `web/chat/index.html`
- `web/chat/package-lock.json`
- `web/chat/package.json`
- `web/chat/preview-assets/chat.js`
- `web/chat/preview-assets/pdf-viewer.js`
- `web/chat/preview-assets/pdf.worker.min.mjs`
- `web/chat/preview-assets/pdfjs-LICENSE.txt`
- `web/chat/preview.html`
- `web/chat/src/ChatWorkspace.tsx`
- `web/chat/src/components/Composer.tsx`
- `web/chat/src/components/Message.tsx`
- `web/chat/src/components/OriginalPDF.tsx`
- `web/chat/src/components/Popover.tsx`
- `web/chat/src/components/ReferencePanel.tsx`
- `web/chat/src/components/Selector.tsx`
- `web/chat/src/components/SettingsDialog.tsx`
- `web/chat/src/components/Sidebar.tsx`
- `web/chat/src/lib/account-data.ts`
- `web/chat/src/lib/confirmed-profile.ts`
- `web/chat/src/lib/conversation-titles.json`
- `web/chat/src/lib/conversations.ts`
- `web/chat/src/lib/cursor.js`
- `web/chat/src/lib/pdf-viewer.ts`
- `web/chat/src/lib/preview-data.ts`
- `web/chat/src/lib/utils.ts`
- `web/chat/src/styles/chat.css`
- `web/chat/src/styles/cursor.css`
- `web/chat/tests/database.test.cjs`
- `web/chat/tests/run.cjs`
- `web/chat/tests/setup.cjs`
- `web/chat/tests/ui.test.tsx`
- `web/chat/tsconfig.json`
- `web/landing/UniFlyleaf-Landing.html`
- `web/landing/index.html`
- `web/landing/library.html`
- `web/landing/scripts/landing.js`
- `web/landing/scripts/library.js`
- `web/landing/styles/base.css`
- `web/landing/styles/library.css`
