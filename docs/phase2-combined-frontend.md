# Phase 2 — Combined Landing, Chat UX and Guest Trial

Date: 18 November 2026. Repository: `bandarbwz/university-student-assistant`.

**Release readiness: BLOCKED.** The local implementation, build and focused checks pass. The mandatory real guest request against Supabase Anonymous Auth and Groq has **not** been verified. Production migrations, provider settings and deployments are explicitly outside this task. No insecure anonymous proxy was launched to work around that boundary.

The existing checkout remains on `main` at `d183780180e8b9dade3130bb48cd721472f46324`. No commit, push, deploy, production migration, production account creation or production data mutation was performed. This SHA is the verified local Git baseline; it is not a newly verified Render deployment identifier. Existing uncommitted work was retained.

## Delivered locally

- Preserved the seven earlier Chat changes documented in `docs/phase2-frontend.md`: concise/manual titles, system cursor, custom selectors, owner-protected conversation management, confirmed profile synchronization, excerpt/PDF reference modes, and removal of repeated assistant marks.
- Added the hero's **Try Now for Free** link below its subtitle while retaining the bookshelf and existing copy.
- Updated only How It Works card typography and alignment. The incumbent landing font file is a static weight-900 font incorrectly declared as variable. The scoped `UniFlyleaf Inter` alias uses the **existing repository Inter Tight variable asset** from `web/auth/assets/inter-tight.woff`, not a new typeface or download. Other sections' typography was retained.
- Added the requested **Experience / Inside UniFlyleaf** section, exact subtitle, five requested descriptions and realistic product previews. The answer/reference preview uses the actual examination rule on PDF page 20, checked against the preserved 59-page handbook. It does not repeat the reference image's unsupported deferment/Student Portal example. Model and university labels load from the existing chat-options endpoint; only City University Malaysia is represented as active.
- Implemented the centered five-card fan, spring position values, depth/rotation/scale, side-card click, drag/swipe, previous/next, five dots, keyboard arrows, subtle tilt/reset, resize handling and reduced-motion behavior. A browser-observed interrupted-animation positioning issue was corrected by using persistent spring values rather than stopped DOM animations competing with manually written transforms.
- Added **Comparison / UniFlyleaf vs ChatGPT**, its navigation link, two independently tilting cards, five categories, requested icon types and check/minus indicators. Desktop rows share exact baselines; mobile stacks both cards. The official repository UniFlyleaf logo is reused unchanged; the ChatGPT side uses a neutral conversation icon.
- Extracted the incumbent About interaction into a shared helper, preserving its spring constants (260 stiffness, 32 damping, 0.65 mass), pointer direction and reset behavior. Comparison uses a restrained 6-degree maximum and feature previews 3 degrees, with the same engine. No cursor implementation was added.
- Added the feature-gated anonymous trial to the **real existing Chat components and backend answer path**. The local browser verification uses explicitly labelled simulated external Auth/storage/AI services; that verification is not a live model result.

The supplied `card-stack.tsx` was not present. The requested fan interaction was reproduced in the existing vanilla landing/React Chat architecture, without a framework migration.

## Approved comparison copy

The user explicitly approved these three corrections before publication:

| ChatGPT row | Approved wording used |
|---|---|
| Handbook Access | Provide the relevant handbook or source |
| Answer Source | Can reference uploaded files; check page references |
| User Effort | Provide the handbook and question context |

The five categories and remaining intended copy are retained. ChatGPT is not described as unable to reference files. Supporting primary information: [OpenAI file uploads](https://help.openai.com/en/articles/8555545-uploading-images-and-files-in-chatgpt), [ChatGPT search and sources](https://help.openai.com/en/articles/10500283-search-in-chatgpt).

## Guest architecture and boundaries

1. `GUEST_TRIAL_ENABLED=true` is required; absent configuration fails closed. Existing Supabase URL/publishable key configuration is used. No service-role key or Groq credential is returned to the browser.
2. The backend creates a Supabase anonymous Auth identity and validates the returned access token using the existing Auth user endpoint. It rejects regular student identities on the guest path and anonymous identities on student account APIs.
3. Access/refresh credentials are held in a host-only **HttpOnly, SameSite=Strict** cookie scoped to `/api/guest`, with a 30-day browser lifetime and **Secure in production**. The explicit loopback development exception permits local HTTP. Tokens are not returned in JSON, URLs or browser storage. Refreshing an expired access token retains the same anonymous user and allowance. Invalid cookies/auth responses fail closed.
4. PostgreSQL owns the allowance. A unique anonymous-owner row is claimed atomically **before** entering the existing model pipeline. Concurrent clicks, a refreshed page, another tab or a new conversation ID cannot mint another attempt for that identity. Guest requests do not accept `conversation_id` and cannot use account conversation management.
5. Separate guest tables do not touch student usage. The ordinary student quota remains **10 per Malaysia day**. Private RLS policies and security-definer account mutation functions explicitly exclude anonymous users, even though Supabase assigns anonymous Auth identities the `authenticated` database role.
6. Abuse controls include an explicit production Origin allowlist, cross-site request rejection, existing request-size/model/university validation and existing backend inference capacity control. Supplementary bounded peer-IP limits allow five session creations/hour and six chat requests/minute; forwarded IP headers are not trusted. A **durable global pilot ceiling of 20 guest attempts per Malaysia day** bounds exposure across processes/restarts. Capacity denial rolls back the new owner claim.
7. The trial provides **one admitted attempt**, not a guaranteed successful provider answer. Once model execution is admitted, provider errors (including HTTP 429) consume that attempt. No model retry is performed and the actual provider error category is retained. Storage/provider failures can leave a consumed reservation without an answer; sign-in is the recovery route. This conservative behavior prevents free retry loops and is a documented UX limitation.
8. The guest can reload their own saved question/answer and inspect excerpts or the actual PDF. Guest identity IDs are not exposed as public conversation identifiers. The frontend uses the normal Message, Composer and Reference components, hides authenticated history/account menus, and provides Sign Up / Sign In prompts. No guest history is automatically attached to a registered account. Returning from cached guest content after signing in reloads the regular account mode.

**Limitations:** Anonymous identity is not proof of one human. Clearing cookies or using a different browser/device can obtain another identity, subject to the provider, peer and global limits. Peer-IP controls are supplementary and per-process; a reverse proxy/shared network can cause conservative shared limits. No CAPTCHA service or extra paid service was introduced. The daily pilot ceiling also means not every visitor can be promised availability. Guest records currently have no automatic retention/deletion schedule; retention/privacy policy and stronger abuse review belong to the explicitly deferred review stage. Supabase Anonymous Auth enablement could not be established from the public settings response and was **not assumed enabled or disabled**. See [Supabase anonymous Auth](https://supabase.com/docs/guides/auth/auth-anonymous) and [Auth rate limits](https://supabase.com/docs/guides/auth/rate-limits).

## Routes and migration

New routes (existing student routes preserved):

- `POST /api/guest/session` — empty JSON object only; create or restore the scoped guest session and report allowance/own result.
- `GET /api/guest/status` — report the same identity's allowance/own result.
- `POST /api/guest/chat` — existing question/model/university request contract, without account conversation IDs; same grounded answer path and response fields.

Prepared migration: `supabase/migrations/202611180002_guest_trial.sql`. It depends on the earlier `202611180001_chat_management.sql`. It adds guest allowance/result and global capacity tables, narrow owner-bound RPCs, anonymous-role exclusion policies, and account-function guards. Applied **only to disposable in-memory PostgreSQL test databases**, never to Supabase production.

Rollback file: `supabase/rollback/202611180002_guest_trial.sql`. Disable the feature flag first, then revoke guest RPC execution. It intentionally **retains the used-allowance ledger and anonymous-exclusion policies**; dropping them would reset trials or reopen student access. It does not delete accounts, student data or guest records. The preceding chat-management migration has its own documented optional rollback and metadata-loss consequences in the earlier report. Neither rollback was applied to production.

A future authorized environment must verify Anonymous Auth, apply both reviewed migrations in order, and configure `GUEST_TRIAL_ENABLED` / `GUEST_ALLOWED_ORIGINS` for the existing frontend origin. The existing Vercel same-origin `/api/*` rewrite remains unchanged. Forwarded cookies/Set-Cookie and actual anonymous signup/refresh must be verified there; local mocks do not establish those production properties. Do not enable the feature against an unprepared schema.

## Verification actually executed

| Check | Actual result |
|---|---|
| `npm run build` in `web/chat` | PASS — TypeScript plus Chat, lazy PDF and two landing bundles |
| `npm test` in `web/chat` | PASS — 22 tests: 16 existing UI/state regressions, 2 real in-memory PostgreSQL integration scenarios, 4 landing interaction/content tests |
| Targeted Python tests | PASS — 38 tests in `test_guest_trials.py`, `test_conversation_management.py`, `test_chat_quota.py`, `test_student_features.py`; 19.98 seconds |
| Guest HTTP boundaries | PASS with external-service doubles — one use, same-identity reload/refresh, concurrency, second-send denial, rejected conversation ID, account routes/management denial, origin/feature gate, forged/malformed sessions, production cookie attributes, no provider retry on 429, unchanged student quota |
| Guest PostgreSQL | PASS with actual SQL/roles — private RLS, anonymous account-function rejection, atomic unique claim, retained result, write-once finish, separate student usage, 20/day cap and failed-capacity claim rollback |
| Actual desktop browser | PASS — 1440×900; CTA/book hero, five-card fan and controls/drag/keyboard/tilt, independent comparison tilt/reset, equal 100px row baselines, How alignment, About preserved |
| Actual tablet browser | PASS — 768×1024; narrower fan, comparison two-column 118px rows, no clipped row/caption text or outer horizontal overflow |
| Actual mobile browser | PASS — 390×844; hero CTA, mobile Comparison menu route, single dominant card with partial neighbors, native drag navigation, stacked comparison, How cards, no outer horizontal overflow |
| Actual guest UI/HTTP browser flow | PASS **with declared simulated external services** — CTA opens real Chat, one fixture answer/excerpt/original PDF, reload remains exhausted, New Chat prompts auth, Sign Up / Sign In pages render; no credential entry/account submission |
| Existing Chat recheck | PASS locally — pin and right-click/ellipsis menu, custom selector, explicit name save/reopen, PDF page 20→21 and 125% zoom, concise history, no custom cursor or repeated assistant image; deletion/ownership/manual-title protection verified in focused UI/SQL tests, not on real conversations |
| Browser JavaScript logs | No captured warnings/errors on final Landing and Chat preview checks |
| Reduced motion | PASS controlled interaction tests and implementation inspection; OS preference was not toggled on a physical device |
| Source integrity | PASS — `grounded_chat.py`, `policy_application.py`, `student_guidance.py`, `groq_client.py`, `groq_v3.py`, `handbook_chat_v3.py`, `hybrid_retrieval.py`, official logo and original handbook byte-identical to HEAD |
| Whitespace / Git | PASS — `git diff --check`; HEAD unchanged |
| Live guest Auth + Groq | BLOCKED / NOT RUN — no approved non-production live guest configuration; production settings/data changes forbidden |

No large backend suite was rerun. No live Groq requests or personal student quota were consumed. The 60 passing checks above do not establish live answer quality or release readiness.

A single design-detector pass produced 12 warnings, including static dark-background color pair guesses, retained incumbent Inter/decorative effects, section spacing and a legacy decorative border. The sampled **actual computed** new text/background pairs were white on `#263c65` (10.96:1), `#192e50` on `#f2f5fa` (12.41:1), and `#496e96` on `#f7faff` (5.08:1). No unrelated brand redesign was made to silence aesthetic warnings. This is not a whole-site accessibility certification.

## Previews and evidence

- Landing / controlled guest-flow host: `http://127.0.0.1:8201/landing/`.
- Controlled guest Chat: `http://127.0.0.1:8201/chat/?guest=1`. Its banner explicitly identifies simulated Auth/storage/AI. The browser session used for verification has already consumed its fixture attempt.
- Previous Chat design preview: `http://127.0.0.1:8199/chat/preview.html?demo`. It cannot proxy AI or production writes.
- Local verification runner: `.venv-semantic/bin/python -B work/verify_phase2_site.py` from the repository. It binds loopback only and uses test doubles; it must never be used as a production server.
- Screenshots are under `outputs/phase2-combined/`. Existing prior-stage screenshots/report remain under `outputs/phase2-frontend/` and `docs/phase2-frontend.md`.

The browser checks are real browser interaction at stated viewport sizes, not physical iOS/Android tests. No claim of production browser/cookie compatibility is made.

## Mandatory requirements matrix

PASS means implemented and verified at the **local evidence level stated**, not deployed. BLOCKED denotes required external verification that has not occurred. Related subrequirements are enumerated within each row; none are silently treated as a live pass.

| ID | Requirement(s) | Result | Evidence / boundary |
|---|---|---|---|
| I1 | Read instructions, current docs/context and references; inspect branch/status | PASS | Existing-source review; Git baseline retained |
| I2 | Inspect current Landing/Chat and all seven existing improvements | PASS | Source, previous report, current focused tests/browser |
| I3 | Identify real framework/component structure; avoid assumed Next/Tailwind migration | PASS | Vanilla landing, React/TS Chat, Python/Supabase |
| I4 | Identify official logo, palette, font assets, spacing, borders/shadows | PASS | Existing assets/styles; font inspection; scoped reuse |
| I5 | Identify existing About 3D motion and reuse it | PASS | Shared helper; actual browser tilt/reset |
| I6 | Inspect authentication, quota, history and conversation APIs | PASS | Existing student path + focused HTTP/SQL tests |
| I7 | Inspect attached visual references; use card-stack only if supplied | PASS | Referenced fan/comparison/hero; missing component reported |
| I8 | Concise initial plan and file impact before editing; preserve local changes | PASS | Scope presented; no reset/revert; earlier files retained |
| C1 | Concise automatic titles with manual rename protection | PASS | UI catalogue tests + real SQL title_custom behavior |
| C2 | System pointer; remove circular cursor across pages | PASS | Source regression and actual browser auto cursor |
| C3 | Improved model/university dropdowns; correct values/keyboard/focus | PASS | UI tests and actual custom selector/options |
| C4 | Pin/unpin/rename/permanent delete via right-click and ellipsis | PASS | Same-menu UI tests; actual pin/right-click; SQL mutations |
| C5 | Ownership, confirmation, failed-delete retention, pinned ordering | PASS | Focused HTTP, UI and PostgreSQL checks; no real deletion |
| C6 | Settings/profile synchronization without stale flashes | PASS | Race/failure tests and actual save/reopen fixture |
| C7 | UniFlyleaf View + Original PDF, navigation, zoom | PASS | Actual original 59-page PDF, p20→21, 125%; UI tests |
| C8 | No repeated assistant logos | PASS | DOM/UI tests; main brand/student avatar retained |
| C9 | Preserve prior management API/migration/auth/history | PASS | Existing 0001 retained; management compatibility tests |
| C10 | Preserve Phase 1 model, RAG, prompts, validators, budgets/performance | PASS | Seven core files unchanged; no config/model change |
| H1 | Existing font family/hierarchy; aligned heading/body; consistent padding/spacing | PASS | Existing variable font asset; actual computed font/desktop baselines |
| H2 | Keep all three meanings/functions; concise text; responsive | PASS | Copy retained; source dialog still works; desktop/mobile |
| H3 | No whole How redesign/new colors/gradients/typeface | PASS | Only scoped typography rules; existing cards preserved |
| T1 | Exact hero headings retained; CTA immediately below subtitle | PASS | DOM/browser/screenshot |
| T2 | Official button style, spacing/alignment, mobile, hover/focus | PASS | Scoped theme CSS + desktop/mobile/browser |
| T3 | Preserve books illustration/university carousel | PASS | Existing iframe/hero retained; actual screenshots |
| G1 | CTA enters real existing Chat without student sign-in | PASS | Actual local guest route/components; no replacement UI |
| G2 | Exactly one real end-to-end guest AI request succeeds | BLOCKED | External Auth/Groq not exercised; local simulated request is not a live pass |
| G3 | One allowance server-side, not browser-storage-only | PASS | Atomic PostgreSQL owner claim + HTTP tests |
| G4 | Second question blocked; repeated/concurrent click cannot call model twice | PASS | HTTP second-send and concurrent submissions tests |
| G5 | Refresh/tab/session-token refresh does not reset identity allowance | PASS | HTTP/SQL status checks and actual reload fixture |
| G6 | New conversation cannot bypass restriction | PASS | conversation_id rejected; actual New Chat prompt |
| G7 | Guest cannot read authenticated history/other users' data | PASS | HTTP authorization + actual PostgreSQL RLS |
| G8 | Guest cannot use account management/profile/quota/feedback/submission | PASS | Auth gate and anonymous SQL guards/policies; focused route tests |
| G9 | Clear exhausted copy plus Sign Up / Sign In | PASS | Actual guest UI and auth-page navigation |
| G10 | Guest can read own answer/references and inspect handbook | PASS | Local flow and actual original PDF; live answer remains G2 |
| G11 | Guest session scoped/secure; no unnecessary identity/secret exposure | PASS | Token validation, HttpOnly/Strict/Secure/Path tests; no token JSON/storage |
| G12 | Rate/abuse controls; no unlimited public AI proxy | PASS | Fail-closed flag/origin, bounded peer counters, durable global cap20 |
| G13 | Explain new-browser/device/session abuse limits | PASS | Limitations section above; identity ≠ human |
| G14 | Student 10/day remains separate and unchanged | PASS | HTTP and SQL usage tests |
| G15 | No automatic guest-history transfer | PASS | Separate ledger, auth navigation/promotion; no import/link code |
| G16 | Account-only actions explain sign-in requirement | PASS | New Chat, feedback, sidebar prompts; real fixture UI |
| G17 | Existing infrastructure Anonymous Auth + deployed cookie/proxy verified | BLOCKED | Setting not proven; no production configuration changes authorized |
| G18 | Safe failure and provider-rate-limit handling; no live quota abuse | PASS | Malformed session fails closed; provider429 one call, no retry |
| E1 | Exact Experience label, Inside heading and subtitle; existing heading alignment | PASS | Content tests + actual browser |
| E2 | Exactly five cards and all five requested headings/descriptions | PASS | DOM count/content tests + browser |
| E3 | Realistic composer preview | PASS | Existing model/brand/select/input layout |
| E4 | Realistic AI processing preview | PASS | Product processing layout/copy; not claimed live processing |
| E5 | Grounded student/answer/citation preview | PASS | Original handbook p20 verified; realistic product UI |
| E6 | Reference preview with both modes, excerpt and navigation | PASS | Requested visual controls present; actual interactive panel in Chat |
| E7 | Actual available university/model labels; no fictional active collections | PASS | Options endpoint + content test; City only |
| E8 | Centered dominant card, partial neighbors, rotations/depth/scale | PASS | Desktop/tablet/mobile screenshots and transforms |
| E9 | Smooth springs; interruption/resize leaves correct center | PASS | Persistent spring positions, actual navigation checks |
| E10 | Side-card click, drag/swipe, previous/next | PASS | Actual pointer actions plus deterministic tests |
| E11 | Five clickable dots and keyboard arrows on focused carousel | PASS | Actual browser and control tests |
| E12 | Subtle mouse tilt, smooth return, no custom cursor | PASS | Shared helper and native pointer checks |
| E13 | Reduced motion and no horizontal overflow | PASS | Reduced-motion test; browser widths1440/768/390 overflow0 |
| E14 | Desktop five-card fan/tablet compact/mobile dominant accessible controls | PASS | Actual viewport captures/measurements |
| E15 | Existing tokens; no stock/unrelated imagery/colors/fonts/car content | PASS | Official assets/theme; DOM previews |
| P1 | Exact Comparison label/heading; add nav without losing old links | PASS | Content/browser navigation desktop+mobile |
| P2 | Two large matching desktop cards; rounded borders/padding/shadows | PASS | Actual dimensions/row baselines |
| P3 | Exact official UniFlyleaf logo and appropriate neutral ChatGPT fallback | PASS | Logo unchanged; neutral existing conversation icon |
| P4 | All five categories/intended comparison plus approved factual corrections | PASS | User approval + content test |
| P5 | BookOpen/Layers/GraduationCap/Zap/Target; check/minus indicators | PASS | Inline icons following existing stroke/theme |
| P6 | Independent About-style tilt/perspective/shadow/return/reduced motion | PASS | Shared helper; native independent-card checks; controlled reduced mode |
| P7 | Readable tablet rows, vertically stacked mobile, all five rows, no overflow | PASS | Actual768/390 DOM row/caption measurements |
| V1 | One identity across new sections and existing Chat | PASS | Existing logo/font assets/colors/controls |
| V2 | Retain unrelated sections, no unnecessary global CSS changes | PASS | New scoped product.css; About markup/styles unchanged; prior cursor scope retained |
| V3 | Static landing previews represent product, not mock replacement Chat | PASS | Real Chat used for guest UI; static previews only inside landing |
| V4 | Authenticated functionality/reference/profile/selectors remain intact | PASS | 16 UI + management/quota/student HTTP + SQL tests; browser fixture recheck |
| Q1 | Focused automated tests and actual desktop/tablet/mobile browser checks | PASS | 60 checks, three viewport sizes, evidence above |
| Q2 | No real conversation deletion, personal quota or repeated live requests | PASS | All mutations isolated fixtures; zero live model requests |
| Q3 | Provide exact changes/files, routes, migration/rollback, results/previews | PASS | This report + changed-files.json + screenshots |
| Q4 | Full checklist with PASS/FAIL/BLOCKED, no incomplete requirement hidden | PASS | This matrix; G2/G17 remain explicitly blocked |
| N1 | No GitHub push/commit, Render/Vercel deploy, production migration/settings/data | PASS | Git unchanged; only local files/disposable databases |
| N2 | Do not begin Terms/Privacy/legal/security-release next phase | PASS | Deferred; no new legal pages or production review actions |
| N3 | Preserve rollback references and prior work for coordinated release | PASS | Baseline SHA and both rollback files retained |

## Remaining issues and stop point

The confirmed blockers are **G2 and G17**: live Anonymous Auth configuration and one real guest end-to-end request have not been verified. Local tests and screenshots are not substitutes. The local code is reviewable, but the combined release must not be described as fully verified or ready to launch. Physical-device behavior and production proxy/cookie handling also remain unverified deployment-stage checks. The documented one-attempt-on-provider-failure behavior, global20 pilot ceiling and identity/retention limitations require review before launch.

Stop here for the user's combined visual review. No deployment approval request, legal drafting, public security review, production mutation or live model request is initiated by this report.

## Changed files

`outputs/phase2-combined/changed-files.json` is the complete current uncommitted inventory, including the preserved earlier Phase 2 work. The earlier report lists the seven-Chat-feature files in detail. This extension adds or changes the following:

- `backend/src/university_api/guest_trials.py` (new)
- `backend/src/university_api/private_chats.py` (anonymous-account gate; earlier management preserved)
- `backend/src/university_api/serve_chat.py` (guest routes/cookie + existing turn integration)
- `backend/tests/guest_support.py` (external-service doubles only)
- `backend/tests/test_guest_trials.py` (new focused HTTP/security tests)
- `supabase/migrations/202611180002_guest_trial.sql` (prepared, not production-applied)
- `supabase/rollback/202611180002_guest_trial.sql` (prepared disable/revoke rollback)
- `web/auth/session.js` (exclude anonymous identities from student signed-in mode)
- `web/chat/entry.js` (guest routing and cached-page account promotion)
- `web/chat/src/ChatWorkspace.tsx` (guest bootstrap/send/allowance/prompts, student flow preserved)
- `web/chat/src/components/Sidebar.tsx` (guest account/history prompts)
- `web/chat/src/components/GuestNotice.tsx` (new)
- `web/chat/src/lib/guest.ts` (new)
- `web/chat/src/styles/chat.css` (guest notice only for this extension)
- `web/chat/package.json`, `web/chat/package-lock.json` (Motion dependency)
- `web/chat/build.cjs`, `web/chat/tsconfig.json` (typecheck/build landing interaction entries)
- `web/chat/preview-assets/chat.js` (rebuilt)
- `web/chat/tests/guest-database.test.cjs`, `web/chat/tests/landing.test.cjs`, `web/chat/tests/run.cjs`
- `web/landing/index.html` (CTA, Experience, Comparison/nav, shared About bundle)
- `web/landing/styles/how.css`, `web/landing/styles/product.css`
- `web/landing/scripts/tilt.ts`, `web/landing/scripts/about-shared.ts`, `web/landing/scripts/experience.ts`
- `web/landing/scripts/bundles/about-shared.js`, `web/landing/scripts/bundles/experience.js` (built)
- `work/verify_phase2_site.py` (loopback-only controlled verification runner)
- `docs/phase2-combined-frontend.md` and `outputs/phase2-combined/` (this report/evidence)
