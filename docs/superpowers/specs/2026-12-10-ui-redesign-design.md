# Standup Studio UI Redesign: Design

Date: 2026-12-10. Size: project. Approach picked by the user: **B (re-skin plus new shell)**.

## Intent and why
The app works, but it looks like a stack of forms: seven screens in one tab row, identical-weight cards, a plain system font and no clear primary action. The user wants a proper, beautiful UI. The goal is a "creative studio" feel for comedy and reel creators, without touching what the app does.

## Goals
- A shared design system (tokens plus components) used on every screen.
- A left sidebar replacing the top tab pills, grouped into Make (Create, Conversation, Movie, Cinema V2), Assets (Characters, Stage, Voices) and Library.
- A redesigned sticky preview/render panel (phone-frame preview, one primary Render button, progress state).
- Stepper-style headers on long forms; clear empty, loading and error states; toasts.
- Mobile layout (375px) with a bottom bar; tablet (768px) and desktop (1440px) layouts.
- WCAG AA contrast, visible focus, 44px targets, reduced-motion support.

## Non-goals
- No framework or build step. No rewrite of JS logic or Python backend.
- No new features, and no change to API calls, file formats or routes.
- Light theme is a stretch item, built last and only if tokens make it cheap.

## Anti-goals (failure even if it "works")
- Any broken feature: renamed or removed element IDs, lost event handlers, changed form behaviour.
- Emoji as icons, mixed icon styles, random shadows or spacings, decoration without meaning.
- Low-contrast muted text, removed focus rings, hover-only interactions.

## Constraints
- Keep every existing element ID, `data-*` attribute and class that JS reads. JS files in `web/` are only touched where markup must change (e.g. navigation); each such change is minimal.
- Fonts are served from `/fonts/` (Poppins and Noto Sans Devanagari already exist, for captions and Hindi). Inter would be added as a local woff2 (the app is local-first, so no CDN).
- Python tests must still pass; there are no UI tests, so each screen is checked manually in a browser.

## Approaches considered
- **A. Re-skin only:** fast and safe, but leaves the crowded header and form-stack layout.
- **B. Re-skin plus new shell (chosen):** new tokens and components, sidebar, preview panel and states. The JS logic stays untouched.
- **C. Framework rewrite:** cleanest, but needs a build step and rewriting about 140 KB of working JS. Too risky for a local tool.

## Design decisions (from the UI/UX Pro Max search, my calls)
- **Style:** dark cinematic studio. Keep the pink and amber identity, refined.
- **Tokens:** background `#0B0A12`-range deep neutral with a slight violet tint; surfaces in 3 elevation steps; primary pink `#EC4899`; amber for highlights and warnings; blue `#3B82F6` for progress and timeline; semantic success, error and info colours. Text and muted text meet 4.5:1. Borders are `rgba(255,255,255,.08)`.
- **Type:** Inter for UI (local), Poppins ExtraBold kept for display headings and captions, Noto Devanagari for Hindi. Scale 12/14/16/18/24/32.
- **Spacing and shape:** 4/8 spacing scale; radii 8/12/16; one elevation scale.
- **Icons:** one SVG stroke set (the existing inline sprite, extended), 20px, stroke 2, `aria-hidden` when beside a label.
- **Motion:** 150-250 ms, transform and opacity only, springy ease-out, exit faster than enter, all disabled under `prefers-reduced-motion`.
- **Navigation:** sidebar at 1024px and up, collapsing to icons at tablet width and to a bottom bar of 5 items at mobile width; the current page is highlighted; hash routes stay as they are today.
- **Screen layout:** the content column keeps a readable max width; the preview panel is sticky on desktop and moves to a bottom drawer on mobile.

## Phases (for the plan)
1. Foundation: tokens, fonts, base elements, component library in `style.css` (with a throwaway style-guide page to check it).
2. App shell: sidebar and bottom bar, header actions (Voices modal), page transitions.
3. Create screen plus the shared preview/render panel.
4. Conversation, Movie and Cinema V2 screens.
5. Stage, Characters (maker), Library and the modals.
6. Polish: empty, loading and error states, toasts, a11y pass, responsive pass, optional light theme.

## Left to the builder
Exact hex values within the ranges above, the icon list, wording of empty states, and how each long form is split into steps, provided nothing in the anti-goals breaks.

## Verification
At the end of each phase, open the app (`run.bat`) and walk through that screen at 375, 768 and 1440 px: keyboard-only, with reduced motion on, and with the browser console showing no errors. Run the Python tests before the final handoff.
