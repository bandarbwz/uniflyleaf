# UniFlyleaf landing approval

The owner approved the landing page on 13 November 2026. The visual baseline is the original standalone HTML, copied without modification. Build subsequent screens directly in code. The Figma phase is cancelled.

## Identity and interaction

- The light blue, white and navy design uses the UniFlyleaf logo, established typography and a dedicated white-and-blue footer wordmark.
- The header aligns the logo on the left, section navigation in the middle and account actions on the right. Its elements move together on scroll.
- The curved shelf supports dragging, university selection and opening a handbook detail view. The university caption follows the arriving book. City University Malaysia is the launch collection. Other universities offer a request action.
- The pointer-responsive dotted background leaves a clear area around the books. The page progressively reveals its sections and supports reduced motion.
- How It Works and About use pointer-driven tilt, edge glow and transparent outlined artwork. The university request form includes a layered interactive folder, file selection, removal and a local preview.
- The FAQ expands in place. The final invitation has a compact animated Start Chat Now button. The footer contains contact icons, four university names and the approved wordmark.

## Integrity

The SHA-256 of web/landing/UniFlyleaf-Landing.html is
`2b2c62ac68cab2e91a9dc82d588128bb87349177019a147c0a5588d1e1173771`.
Verify with `shasum -a 256 web/landing/UniFlyleaf-Landing.html` from the repository root. Preserve this baseline for comparisons during integration.

## Remaining pages and integration

1. Build sign-in and sign-up screens for email and Google. Add verification, resend, password recovery and reset. Confirm Supabase's configured verification flow before connecting the code-entry screen.
2. Build chat and conversation history, source passages with page numbers, follow-ups, feedback above the open conversation, daily quota and waiting or unavailable states.
3. Build profile settings for name, optional photo and university. Add the assignment classification demonstration.
4. After the screens are ready, connect the Vercel frontend to the Render API and Supabase sessions. Replace preview actions with real destinations and test an entire student journey, including isolation between two accounts.

Start Chat Now and account actions currently use a local preview notice. Contact destinations await verified details. The university request UI previews a 50 MB limit and supporting files, while the documented API accepts one handbook PDF up to 5 MiB. Resolve the contract before enabling submission. This approval records the landing design and does not mark the production flows complete.
