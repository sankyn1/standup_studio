# Standup Studio UI Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every screen of the web UI a polished dark "studio" look with a sidebar shell and a better preview/render panel, without changing behaviour.

**Architecture:** Vanilla HTML/CSS/JS in `web/`. A token layer and component layer in CSS are the single source of style. The page gets a new shell (sidebar plus bottom bar) around the existing `<section id="view-*">` blocks. JS is touched only to keep navigation working.

**Tech Stack:** Plain HTML, CSS custom properties, existing inline SVG sprite, FastAPI static serving (`app.py`), Inter (local woff2) plus the existing Poppins and Noto Devanagari.

**Spec:** `docs/superpowers/specs/2026-12-10-ui-redesign-design.md`

## Global Constraints

- No framework and no build step. The Python backend is not changed, except for font serving if required.
- Keep every element ID, `data-*` attribute and class that `web/*.js` reads. Before removing or renaming any selector, grep `web/*.js` for it.
- Nav links keep `data-tab="<name>"` and `href="#<name>"`; `route()` in `web/app.js:63` sets `aria-current="page"` on them and toggles `#view-<name>`.
- Contrast: normal text at least 4.5:1, non-text UI at least 3:1. Targets at least 44px. Visible focus ring on everything interactive.
- Motion: 150-250 ms, transform and opacity only, disabled under `prefers-reduced-motion`.
- Icons: SVG only, one stroke style (20px, stroke 2), `aria-hidden="true"` when beside a label. No emoji.
- Fonts are local (`/fonts/` mounts `assets/fonts`). No CDN.
- Breakpoints: 375 / 768 / 1024 / 1440. Sidebar at 1024 and up, icon rail at 768-1023, 5-item bottom bar below 768.
- Palette: pink `#EC4899` primary, amber highlight, blue `#3B82F6` progress, background a deep violet-tinted neutral, borders `rgba(255,255,255,.08)`.

## Review Focus

- Hindi/Devanagari text in captions, inputs and labels must still render (Noto Devanagari stays in the font stack).
- Very long project, file or character names must wrap or truncate with a tooltip, never break the layout.
- A deep link such as `/#cinema` opened directly, and browser back/forward, must highlight the right nav item.
- Disabled, busy and error states of render buttons must be visually distinct without relying on colour alone.
- Keyboard-only use and 200% browser zoom: nothing hidden behind the sticky sidebar, bar or preview panel.

---

## File Structure

- `web/tokens.css` (create): colour, type, spacing, radius, elevation, motion and z-index custom properties, plus the light-theme override block.
- `web/components.css` (create): base elements and shared components (button, field, card, stepper, chip, tabs, toast, empty state, skeleton, modal, preview panel).
- `web/shell.css` (create): sidebar, rail, bottom bar, page header and page layout grid.
- `web/style.css` (modify): shrink to screen-specific rules only; remove what the new layers replace.
- `web/maker.css` (modify): restyle with tokens.
- `web/index.html` (modify): new shell markup, new links, icons added to the sprite, per-screen header and step markup.
- `web/app.js` (modify, minimal): route highlighting for the new nav, toast helper if one is missing.
- `assets/fonts/Inter-Variable.woff2` (create).
- `web/styleguide.html` (create, temporary, deleted in Task 9): renders every component for visual checks.

Verification for every task (there are no UI tests): start the app with `run.bat`, open `http://127.0.0.1:<port>/`, and check the browser console is empty. Run `python -m pytest tests -q` in Tasks 1 and 9 to prove the backend is untouched.

---

### Task 1: Foundation: tokens, fonts, base elements

**Files:**
- Create: `web/tokens.css`, `assets/fonts/Inter-Variable.woff2`, `web/styleguide.html`
- Modify: `web/index.html` (head links), `web/style.css` (`:root` and `body` only)

**Interfaces:**
- Produces: CSS variables `--bg --surface-1 --surface-2 --surface-3 --border --text --muted --primary --primary-hover --accent-amber --info --success --danger --on-primary --radius-sm|md|lg --space-1..8 (4px steps) --shadow-1|2|3 --ease-out --dur-fast|base --z-nav --z-modal --z-toast --font-ui --font-display`. Every later task uses these and no raw hex.
- Existing variable names (`--pink --surface --green --red --amber --on-accent --display --body`) stay defined as aliases of the new ones until Task 9 removes them.

- [ ] **Step 1:** Add Inter (variable woff2, weights 400-700) to `assets/fonts/`; if it cannot be downloaded, note it and use the system stack instead of failing.
- [ ] **Step 2:** Create `web/tokens.css` with `@font-face` for Inter, all variables above, and a `[data-theme="light"]` override block (values only, no UI yet).
- [ ] **Step 3:** Link `tokens.css` before `style.css` in `web/index.html`; alias the old variable names in `style.css`; set `body` to `--font-ui`.
- [ ] **Step 4:** Create `web/styleguide.html` linking the same CSS and showing colour swatches with contrast ratios, the type scale and the spacing scale.
- [ ] **Step 5:** Verify: every text/background swatch pair shows at least 4.5:1; the app still loads and looks the same except for the font; `python -m pytest tests -q` passes.
- [ ] **Step 6:** Commit `feat(ui): add design tokens and Inter font`.

### Task 2: Component library

**Files:**
- Create: `web/components.css`
- Modify: `web/style.css` (delete the button, field, card, seg, drop, summary and `.num` rules now in components), `web/index.html` (link), `web/styleguide.html`

**Interfaces:**
- Consumes: Task 1 tokens.
- Produces: classes `.btn` (`.primary .ghost .danger .small .block .busy`), `.icon-btn`, `.field`, `.card` and `.card-head`, `.stepper` (`.step[aria-current="step"]`, `.step.done`), `.chip`, `.badge`, `.seg`, `.drop`, `.empty`, `.skeleton`, `.toast` plus `.toast-region`, `.modal` backdrop and panel. Names of existing classes are kept so markup keeps working.

- [ ] **Step 1:** Build each component above in `components.css` using tokens only, including hover, active, focus-visible, disabled and busy states. Busy shows the spinner and keeps the label. Disabled uses reduced opacity plus `cursor: not-allowed`.
- [ ] **Step 2:** Move the matching rules out of `style.css` (grep to confirm nothing else depended on them).
- [ ] **Step 3:** Show every component and state in the style guide.
- [ ] **Step 4:** Verify in the style guide: keyboard Tab shows a focus ring on every control; with reduced motion on, no transitions run; the real app screens still render correctly.
- [ ] **Step 5:** Commit `feat(ui): add shared component styles`.

### Task 3: App shell: sidebar, rail, bottom bar

**Files:**
- Create: `web/shell.css`
- Modify: `web/index.html` (replace `<header class="top">` and `<main class="wrap">` wrapper), `web/app.js` (only if `route()` needs the new markup)

**Interfaces:**
- Consumes: Task 2 components.
- Produces: `<aside class="sidebar" aria-label="Main">` with nav groups Make / Assets / Library, each link `a[data-tab]`; `<nav class="bottombar">` with 5 links (Create, Conversation, Movie, Cinema, More); `#libCount` and `#btnVoxcpmOpen`/`#voxDot` kept (Voices button moves under Assets); `<main id="main" class="shell-main">`.

- [ ] **Step 1:** Replace the header with the sidebar (brand at top, grouped links with icons and labels, Voices button, library count badge). Keep the skip link first.
- [ ] **Step 2:** Add the bottom bar for below 768px; "More" opens a sheet listing Stage, Characters, Library and Voices.
- [ ] **Step 3:** Write the responsive rules in `shell.css`: full sidebar at 1024 and up, icon rail with tooltips at 768-1023, bottom bar below 768; reserve bottom padding so content is not hidden behind the bar.
- [ ] **Step 4:** Make sure `route()` highlights both the sidebar and bottom bar link (`aria-current="page"`) for every hash, and for no hash, including a direct load of `/#cinema` and back/forward.
- [ ] **Step 5:** Verify all 7 screens are reachable by mouse and keyboard at 375, 768 and 1440, and Voices still opens its modal.
- [ ] **Step 6:** Commit `feat(ui): sidebar shell with rail and bottom bar`.

### Task 4: Preview and render panel

**Files:**
- Modify: `web/style.css` or `web/components.css` (`.stage` rules), `web/index.html` (the five `<aside class="stage">` blocks, markup kept, classes added)

**Interfaces:**
- Produces: `.stage` redesign with a phone-frame 9:16 preview, a status line, a determinate progress bar (`--info` colour, `role="progressbar"`), one primary Render button and quieter secondary actions. All existing IDs inside the asides stay.

- [ ] **Step 1:** Grep `web/*.js` for every ID and class used inside the five aside blocks and list them as untouchable.
- [ ] **Step 2:** Style the preview frame (empty state, loading skeleton, ready state), the progress and the actions; sticky on 1024 and up, a collapsible bottom drawer below that.
- [ ] **Step 3:** Verify: rendering a 12-second preview on Create shows progress and ends with the video playing; error states show text plus icon.
- [ ] **Step 4:** Commit `feat(ui): redesigned preview and render panel`.

### Task 5: Create screen

**Files:**
- Modify: `web/index.html` (`#view-create`), `web/style.css` (create-specific rules)

**Interfaces:**
- Consumes: Tasks 2-4. Produces: the pattern reused by Tasks 6-7: page header (title, one-line help, optional action), a stepper above the cards (steps Audio and script, Character, Captions, Options) wired to the `.num` done state that `app.js` already toggles, one primary CTA per card.

- [ ] **Step 1:** Replace the hero block with a page header; render the stepper from the four cards, reusing the existing `#n1`..`#n3` done toggles so no JS change is needed.
- [ ] **Step 2:** Restyle the audio drop zone, script textarea, character picker, captions list and options details with the components.
- [ ] **Step 3:** Verify the full flow end to end: upload audio, write script, pick character, Create captions, edit a caption, render a preview. Check a Hindi script displays correctly.
- [ ] **Step 4:** Commit `feat(ui): redesign Create screen`.

### Task 6: Conversation and Movie screens

**Files:**
- Modify: `web/index.html` (`#view-conversation`, `#view-movie`), `web/style.css`

- [ ] **Step 1:** Apply the Task 5 pattern (page header, stepper, cards) to both screens; character/voice pickers use chips and the card grid component.
- [ ] **Step 2:** Restyle the scene storyboard rows and the project bar (`.mv-proj-bar`) so long names wrap.
- [ ] **Step 3:** Verify: load the 3-scene sample, add and remove a scene, save a project, render a draft; at 375px the scene rows stack with no horizontal scroll.
- [ ] **Step 4:** Commit `feat(ui): redesign Conversation and Movie screens`.

### Task 7: Cinema V2 screen

**Files:**
- Modify: `web/index.html` (`#view-cinema`), `web/style.css` (`.cin-*` rules)

- [ ] **Step 1:** Apply the same pattern. Put the AI background studio (`#cinBtnToggleBgStudio`) in a disclosure; keep the two numbered sub-steps readable.
- [ ] **Step 2:** Restyle the scene and inline voice-studio rows (`.cin-line-row`) with the shared field components.
- [ ] **Step 3:** Verify: load the 4-scene sample, toggle the background studio, upload a background, save a project, render a draft.
- [ ] **Step 4:** Commit `feat(ui): redesign Cinema V2 screen`.

### Task 8: Stage, Characters, Library, modals

**Files:**
- Modify: `web/index.html` (`#view-stage`, `#view-characters`, `#view-library`, viewer and VoxCPM modals), `web/maker.css`, `web/style.css`

- [ ] **Step 1:** Stage: grouped controls with live preview; Characters: card grid, and the five-step maker (`.mk-steps`) restyled as the shared stepper; Library: video grid with filter chips (`data-filter`, `aria-pressed`) and an empty state with a call to action.
- [ ] **Step 2:** Modals (viewer, VoxCPM) use the modal component: focus is trapped and returned, Escape closes, scrim is dark enough to keep text legible.
- [ ] **Step 3:** Verify: open and close both modals by keyboard; run the character maker through all five steps; filter the library; a library with zero videos shows the empty state.
- [ ] **Step 4:** Commit `feat(ui): redesign Stage, Characters, Library and modals`.

### Task 9: Polish and cleanup

**Files:**
- Modify: `web/app.js` (toast helper only if none exists), `web/style.css` (remove dead rules and old aliases), `web/index.html`, `web/tokens.css`
- Delete: `web/styleguide.html`

- [ ] **Step 1:** Route existing error and success messages through the toast component (`aria-live="polite"`, auto-dismiss in 3-5 s, no focus steal), keeping inline errors near fields.
- [ ] **Step 2:** Remove old variable aliases and dead CSS; grep that no screen still references a removed class or variable.
- [ ] **Step 3:** Accessibility pass: Tab through every screen; 200% zoom; reduced motion; contrast check of muted text and disabled states; every icon button has an accessible name.
- [ ] **Step 4:** Responsive pass at 375, 768, 1024 and 1440 on every screen; no horizontal scroll.
- [ ] **Step 5 (stretch):** If the token layer allows it cheaply, add a light theme with a header toggle that saves to `localStorage` and defaults to the system setting; otherwise skip and say so.
- [ ] **Step 6:** Run `python -m pytest tests -q`; delete the style guide; commit `feat(ui): polish, accessibility pass and cleanup`.

---

## Self-review

- Spec coverage: design system (Tasks 1-2), sidebar, rail and bottom bar (3), preview panel (4), stepper headers (5-8), empty, loading and error states and toasts (2, 8, 9), accessibility and responsive passes (9), light theme as a stretch item (9). Every spec goal has a task.
- Names: token and component names are defined in Tasks 1-2 and only reused afterwards.
- Review Focus coverage: Hindi text is checked in Task 5; long names in Tasks 6-7; deep links in Task 3; button states in Task 2; keyboard and zoom in Task 9.
