# UniFlyleaf Phase 2 handoff

**18 November 2026.** The approved release candidate is the commit containing this handoff on `main` in `bandarbwz/university-student-assistant`. Its parent is `d183780180e8b9dade3130bb48cd721472f46324`.

## Changes in this candidate

- Landing: bookshelf sizing and arrows, CTA and guest entry, Inside carousel, comparison, navigation, typography, landing cursor and footer refinements.
- Chat and account UI: conversation management, profile synchronization, selectors, PDF viewer, guest UI and built assets.
- Backend: `serve_chat.py` and `private_chats.py` changes for conversation management and guest routing, new `guest_trials.py`, and focused tests.
- Database: local `202611180001_chat_management.sql` followed by `202611180002_guest_trial.sql`. Both have rollback scripts and were exercised in disposable PostgreSQL. Confirm the production migration ledger before release. Keep guest disabled until its database and Auth prerequisites are verified.

## Release checklist

1. **GitHub.** Verify the release candidate SHA on GitHub and record the active hosting revisions as rollback points. The candidate commit carries Render's `[skip render]` marker. Confirm Vercel will skip automatic deployment before pushing a candidate while deployment is on hold.
2. **Supabase.** Confirm dashboard and migration access, verify the three earlier migrations, and apply the two reviewed migrations in order before deploying code that relies on them. Check ownership, row-level permissions, student/guest separation and rollback behavior. Verify email confirmation, Google OAuth redirect URLs and password reset on the intended frontend origin.
3. **Render and Vercel.** Use Render service `university-handbook-pilot` with root `render.yaml`, and the existing Vercel static frontend with `web/` as its root and `web/vercel.json` rewrites. Confirm the Vercel project, public domain and deployed revisions in the dashboards. Verify the required `GROQ_API_KEY`, `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` settings and the pinned retrieval build.
4. **Live backend verification.** Check health, options, anonymous access denial, and an authenticated cited answer using a designated test account. Confirm conversation persistence, ownership and the student quota. For guest launch, confirm Supabase Anonymous Auth and the production origin allowlist, then check cookie forwarding through Vercel, one real cited guest reply, reload and second-attempt denial. Local tests previously used provider and Auth/storage doubles for this guest journey. A failed provider attempt can consume the trial.
5. **Privacy, security and SEO.** Review consent and retention/deletion for chats and guest records, access control and rate limiting, and student-led/university-affiliation wording. Verify the final public domain, page titles and descriptions, canonical URLs and social previews, and indexing rules for public versus account/preview pages.

**Handoff ready for release review.** Deployment verification awaits dashboard access to GitHub, Render, Vercel and Supabase, confirmation of configured provider credentials, and an authorized test account. See [local Phase 2 verification](docs/phase2-combined-frontend.md) and [project structure](PROJECT_STRUCTURE.md).
