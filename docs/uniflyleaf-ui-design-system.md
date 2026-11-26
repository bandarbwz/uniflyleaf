# UniFlyleaf university administration UI design system

Questions Analytics (Design 02) is the official visual reference. Every new or updated university administration page must follow this design system. Dashboard Overview, Knowledge Base, Academic Catalog and Announcements share the existing shell, but keep their approved layouts and domain-specific workflows. Product data and permissions determine what each page can expose. A control appearing in a mockup is not a reason to add it.

## Reusable patterns

| Pattern | Reference | Conventions |
| --- | --- | --- |
| University shell | `UniversityAdminShell.tsx`, `PilotBranding.tsx`, `.admin-*` rules in `pilot.css` | Reuse the header, sidebar, dock, footer, fonts and published palette. Keep layout and branding behavior in the shell. |
| Search and fields | `QuestionsAnalyticsFilters.tsx`, `.qa-field`, `.qa-input`, `.qa-search` | Use visible labels, lightweight leading Lucide icons where meaningful, and token-based surfaces with a visible focus ring. Describe the fields the search actually covers. Let a row wrap before it gets too dense. |
| Select menus | `KnowledgeSelect` in `KnowledgeBaseControls.tsx` and the Questions Analytics control styles | Reuse the glass trigger, chevron, selected mark and listbox treatment. Keep Escape, arrows, Home/End, focus return and pointer-outside dismissal. Every trigger needs an accessible name. |
| Calendar | `QuestionsAnalyticsFilters.tsx` for the report range, and `AcademicDateField` and `AdminDateTimeField` in `AcademicCatalogControls.tsx` for single dates and scheduling | Reuse the header arrows, month grid, selected and today states, and keyboard navigation. Date bounds and required fields belong to the workflow. Do not copy Analytics' past-only constraint into scheduling controls. Keep the chosen date and time at minute precision and let each form keep its existing conversion and unset-value contract. For example, Announcements sends MYT with `+08:00` or `null` when a schedule is unset. |
| Buttons | `.qa-apply` for primary actions and `.admin-pill` for secondary actions | Reuse stroke weight, radius, surface, and hover, pressed, focus and disabled states. Use concise text labels and avoid mouse-only effects. Use an existing button behavior rather than adding artificial Apply or Reset steps. |
| Glass surfaces and records | `.admin-glass` and the Knowledge Base and Academic Catalog record tables | Use restrained shadows and borders. Keep real table semantics, aligned columns, readable status text, and a scroll region on narrow screens. Use distinct loading, access, truly empty, no-results and failure states. |
| Side panels | `KnowledgeDrawer` and `useKnowledgeSplit` in `KnowledgeBaseControls.tsx` | Use the approved desktop split at 1180px and above, with the surrounding page interactive. Use the responsive modal treatment below it. Open only on explicit action, keep a labeled close control, restore focus, guard unsaved changes, and preserve edits if the viewport changes. |
| Disclosure | Announcements publication history | Use a named button with `aria-expanded` and `aria-controls`, a visible chevron and intentional closed state. Keep collapsed controls out of the tab order and preserve the original order and scope of records. |
| Workspace | `data-admin-workspace` on the authorized administration surface in `PilotWorkspace.tsx` | Use `glass` for new management pages. Use the paint-only `wash` behind Designs 01–05 so columns, chart dimensions, scroll ownership, and drawers stay where the approved design put them. Neither variation clips descendants, sets a viewport height, or adds another scrollport. |

File references in the table are relative to `web/chat/src/pilot/`.

## Tokens, motion and accessibility

- Use the shell's theme variables such as `--admin-accent`, `--admin-ink`, `--admin-muted`, `--admin-border`, `--admin-outline`, `--admin-control` and `--admin-halo` instead of a fixed university color. Use the existing `--qa-green`, `--qa-amber` and `--qa-violet` only as semantic accents. Text must communicate statuses without color.
- Use the shared control styling in approved admin surfaces through the scoped `data-admin-controls` opt-in in `pilot.css`. Keep page-specific grids and layout styles separate, and leave non-admin consumers such as university setup unchanged unless explicitly in scope.
- Keep `admin-arrive` and the existing subtle staggering for page entry. The established timing is approximately 230 ms for control feedback, 310 ms for popover transitions and 500 ms for split layout. Do not delay the underlying action, move text on hover, or animate charts and table rows in response to incidental pointer movement. Honor `prefers-reduced-motion` for every new transition.
- Keep the interface usable at narrow widths, with keyboard-only input, and in both appearances. Use proper labels, native semantics for basic input types, and explicit focus handling for the custom interfaces. Prefer a supported popover/split primitive over ad hoc event handling and verify how Escape interacts with nested controls.
- For changes to a shared control, compare its regular, focus, open and disabled states in every consuming page. Check two published university palettes in light and dark modes. Add regressions for the workflow and verify real-browser interactions without resetting other preview environments.

## Announcements behavior to preserve

Search filters the title and announcement text. The status control filters the records, including historical statuses that do not have cards. The five cards count the unfiltered rows returned by the existing feed rather than unique announcements or invented statistics. Publication history shows the activity returned by the feed. The admin redesign does not change publishing, expiry, visibility, student dismissal, routing, or authorization contracts.

## Tenant branding and preview

- The persisted contract is still the display name, original logo, and a primary and secondary HEX color for each appearance. Palette presets and the custom editor set those fields. Visual roles such as waves, focus, hover, elevated surfaces and chart series are derived. Semantic success, warning and error colors do not become part of a reseller palette.
- Administrators and students render the same published tenant configuration through the Pilot theme frame. Compare a non-default palette on navigation, waves, controls, surfaces and charts, and compare another tenant and the exact default palette against their established rendering. A successful publish triggers the existing scoped browser notification; other sessions retain the existing focus/poll refresh behavior.
- The desktop and mobile preview reuse the Student Chat presentation with local state. Rendering, device changes, appearance changes and preview sends must not fetch or persist student conversations or debit allowances. Test the real Student Chat separately to verify the published identity.
- Keep setup and production behavior separate from an admin restyle. Never record an invitation token or protected user data in evidence. Test under synthetic accounts on new loopback listeners and preserve prior preview data.
