# Final Landing Page Refinements — 18 November 2026

Local-only follow-up to Phase 2. All requested refinements are implemented. No commit, push, deployment, production mutation, new dependency, backend change or live Groq call.

## Changes

1. Hero: balanced the existing heading/subtitle/button against the bookshelf; reduced the CTA to approximately 153×37px on desktop. Bookshelf interaction and the existing guest link remain intact.
2. Cursor: restored the original 58px circular cursor, 0.4 follow easing, button/book states and white contrast on navy. Loaded only by Landing. The embedded shelf opts in only while inside Landing; standalone application pages retain their system pointer. Native top-layer dialogs/popovers keep a visible system pointer.
3. How cards: the official Inter Tight family uses the existing variable font asset with correct weights. All three headings and body starts align; card content/design retained.
4. Headings: How, Inside, About, Comparison, FAQ and Request share the How reference typography, label, color and spacing. Request has one section heading above its retained form/folder card.
5. Inside: new top link; existing five-card fan and manual controls preserved. Rotation every 6.5 seconds with a gentle 0.8-second spring; paused for hover/focus/interaction, hidden/offscreen page or reduced motion. Added an accessible explicit pause/resume control. No catch-up after returning.
6. Comparison: both desktop cards are 490px high, with aligned 80px rows (previously 100px), reduced padding and responsive stacking. All five categories/approved factual wording and independent About tilt retained. Official SVG obtained unchanged from https://openai.com/favicon.svg; brand source https://openai.com/brand/.
7. Actual section order: How → Inside → About → Comparison → FAQ → Request. Hero/footer stay at the ends.
8. Navigation: exact requested order. Request uses a view-only section anchor; the existing form sign-in guard and authentication code are unchanged. Header remains stable while navigating.
9. Footer: supplied email and Instagram destinations; one native accessible LinkedIn popover with Bandar Bawazir and Sharif Ali. External profile links use a new tab with noopener/noreferrer; Escape restores trigger focus.

## Minimal verification

- One Landing-specific build: `node web/landing/build-refinements.cjs` — PASS. It rebuilds only the changed Landing bundles; Chat/backend were not rebuilt.
- Six focused Landing tests — PASS (1.48 seconds), including manual navigation/swipe, approved comparison copy, autoplay hover/focus/pause/visibility behavior, reduced motion and section order. Only the test harness and intentional Landing cursor exception were updated in the existing test files; no large suite run.
- Actual browser: desktop 1440×900 and mobile 390×844; headings/fonts, hero, navigation, carousel, compact comparison and footer checked. No outer horizontal overflow or clipped comparison text. No captured JavaScript warnings/errors.
- Sign In and Chat preview both retain the system pointer and have no custom cursor element. Hash comparison confirms all backend, Auth, migration, guest and Chat runtime files are unchanged from this task's starting state.
- `git diff --check` — PASS. Existing local work retained. No new live guest/AI verification was performed or inferred.
- Local preview: http://127.0.0.1:8201/landing/ . Existing guest fixture services on this host remain explicitly simulated; this refinement does not change guest release readiness.
- Evidence: `outputs/landing-refinements/`. No incomplete requirement identified for this refinement task. Stop before public release.

## Files changed in this task

- `web/landing/index.html`
- `web/landing/styles/base.css`
- `web/landing/styles/refinements.css` (new)
- `web/landing/styles/landing-cursor.css` (restored, scoped)
- `web/landing/scripts/landing.js`
- `web/landing/scripts/landing-cursor.js` (restored, scoped)
- `web/landing/scripts/experience.ts`
- `web/landing/components/landing-ending.tsx`
- `web/landing/components/landing-ending.css`
- `web/landing/scripts/bundles/experience.js` (built)
- `web/landing/scripts/bundles/ending.js` (built)
- `web/landing/assets/openai-logo.svg` (official original)
- `web/landing/build-refinements.cjs` (new, Landing-only build)
- `web/chat/tests/landing.test.cjs` (focused harness/regressions)
- `web/chat/tests/ui.test.tsx` (only the approved Landing cursor exception)
- `docs/landing-refinements.md` and `outputs/landing-refinements/`
