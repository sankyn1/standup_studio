# Character Maker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A Characters tab that gives AI prompts, takes the images, marks the face once, and saves a character.

**Architecture:** Pure image/mark logic in small `studio/` modules; a FastAPI router over drafts on disk; a
separate `web/maker.js` + `web/maker.css` for the screen. The renderer is unchanged.

**Tech Stack:** Python, OpenCV, Pillow, numpy, FastAPI, plain JS. Tests with stdlib `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-07-character-maker-design.md`

## Global Constraints
- No new dependencies. Works offline. No login.
- Character images are 768x1376 RGBA with no mouth. Expression `deadpan` is the required base.
- Mic Bhai must behave as before until new expressions are added.
- Not a git repository: no commit steps. Test command: `.venv/Scripts/python.exe -m unittest discover -s tests`

## Review Focus
1. An AI image with a non-solid background: rejected with a message, no half-saved slot (Task 2).
2. A non-9:16 upload (square, landscape): still ends up 768x1376 (Task 2).
3. Mouth points dragged out of order or off the canvas: refused with a message, never a render crash (Task 3).
4. A name matching an existing character, or in Hindi only: new folder, nothing overwritten (Task 4).
5. Saving edits to Mic Bhai without touching marks: `character.json` data unchanged (Task 4).

## Task 1: Expressions and fallback
**Files:** Create `studio/expressions.py`, `tests/test_expressions.py`. Modify `studio/script_parse.py`,
`studio/config.py`, `tag_map.json`, `app.py` (`_rows_to_inputs`, `/api/config`), `web/app.js` (`selectCharacter`).

**Produces:** `NAMES: list[str]` (deadpan first); `FALLBACK: dict[str,str]`; `BLINKS_OFF = {"wink","laughing"}`;
`CHANGES: dict[str,str]` (prompt text); `resolve(name: str, available) -> str`.

- [ ] Tests: `resolve("angry", mic) == "smirk"`, `resolve("laughing", mic) == "wink"`, `resolve("nonsense", mic) == "deadpan"`;
  `parse_script` output for both example scripts with the five Mic Bhai expressions equals the output captured
  from the unchanged code (`tests/baseline.json`, generated **before** editing); a character with `angry` gets
  `angry` for `[annoyed]`; `[thinking]` is ignored for characters without `thinking`.
- [ ] Capture baseline, run tests (fail), implement, run tests (pass).

## Task 2: Cut-out, placement, alignment
**Files:** Create `studio/cutout.py`, `tests/test_cutout.py`.

**Produces:** `remove_background(rgba: ndarray) -> ndarray` (raises `ValueError`);
`place_base(cut) -> (canvas, scale: float)`; `align(base_canvas, head: [x,y,w,h], cut, initial_scale: float) -> (canvas, score: float)`;
`WEAK_MATCH = 0.6`. All canvases `(1376, 768, 4)` uint8 RGBA.

- [ ] Tests with drawn synthetic figures: green and magenta removed including an enclosed hole; existing alpha kept;
  noisy background raises; white background removes only edge-connected pixels; square and landscape inputs give
  `(1376,768,4)` with the figure touching the bottom; `align` of a copy shifted 40 px and scaled 1.06 lands its
  head centre within 4 px of the base's, score above `WEAK_MATCH`.
- [ ] Run (fail), implement (`cv2.matchTemplate` over scales 0.88-1.12 at half size), run (pass).

## Task 3: Marks to character.json, preview stills
**Files:** Create `studio/marks.py`, `tests/test_marks.py`.

**Produces:** `DEFAULT_HEAD`, `DEFAULT_MARKS`; `check_marks(marks)` / `check_head(head)` raising `ValueError`;
`mouth_curve(points) -> {"xl","xr","cy"}`; `head_config(head) -> (head_pivot, head_mask)`;
`sample_skin(canvas, eyes) -> [r,g,b]`; `from_config(expr_cfg) -> marks`; `preview(canvas, marks, mouth_open) -> PIL.Image`
(closed, open, blink side by side, drawn by `Renderer.draw_face`).
`marks = {"mouth": [[x,y]*3], "eyes": [[x,y,w,h]*2], "skin": [r,g,b], "blink": bool}`.

- [ ] Tests: curve passes within 0.6 px of the three points and `len(cy) == xr - xl + 1`; out-of-order or
  off-canvas points raise; `head_config([150,230,475,508]) == ([388,745], {"y_max":738,"x_min":150,"x_max":625})`;
  preview returns an image whose three panels differ.
- [ ] Run (fail), implement, run (pass).

## Task 4: Drafts and saving
**Files:** Create `studio/maker.py`, `tests/test_maker.py`.

**Produces** (all take/return the draft dict; stored in `drafts/<id>/draft.json`, images in `images/`, cut-outs in `source/`):
`create(name="") -> draft`; `open_character(char_id) -> draft` (reuses an open one); `load(draft_id)`; `list_drafts()`;
`delete(draft_id)`; `add_image(draft_id, expr, file_bytes) -> draft`; `update(draft_id, patch: dict) -> draft`
(keys `name, description, key, head, mouth_open`); `set_marks(draft_id, expr, marks|None) -> draft`
(None = follow base again); `effective_marks(draft, expr) -> marks`; `build(draft, folder)`; `save(draft_id) -> char_id`.
Module globals `DRAFT_DIR`, `CHAR_DIR` are patchable in tests. `config.DRAFT_DIR = ROOT/drafts`.

- [ ] Tests: expression upload before the base raises; replacing the base re-aligns and flags the others;
  base mark change reaches unadjusted expressions only; save without base raises; taken name gives a `_2` folder and
  "Name 2"; Hindi name gets folder `character`; open + save of a copy of Mic Bhai leaves `character.json` equal,
  images byte-identical, and writes `character.json.bak`.
- [ ] Run (fail), implement, run (pass).

## Task 5: API
**Files:** Create `studio/maker_api.py`, `tests/test_maker_api.py`. Modify `app.py` (include router before the static mount).

**Produces:** `make_router(render_lock) -> APIRouter` under `/api/maker`:
`GET /info` (expressions with prompt text, drafts), `POST /drafts` `{name?, source?}`, `GET|PATCH|DELETE /drafts/{id}`,
`PUT /drafts/{id}/images/{expr}` (multipart `image`, max 20 MB), `GET /drafts/{id}/images/{expr}`,
`PUT /drafts/{id}/marks/{expr}` `{marks|null}`, `GET /drafts/{id}/preview/{expr}`, `POST /drafts/{id}/test`,
`GET /drafts/{id}/test.mp4`, `POST /drafts/{id}/save`.
Draft ids match `[0-9a-f]{32}`; expressions must be in `NAMES`. `ValueError` -> 400, unknown draft -> 404.

- [ ] Tests (`fastapi.testclient`): full flow create -> upload base and angry -> save -> listed by `list_characters`;
  bad id 404, bad expression 400, oversize 400.
- [ ] Run (fail), implement, run (pass).

## Task 6: The screen
**Files:** Create `web/maker.js`, `web/maker.css`. Modify `web/index.html` (tab, view), `web/app.js` (route, expose
`reloadCharacters`), `README.md`.

- [ ] Third tab `#characters`: character cards (Edit), open drafts (Continue/Discard), **Make a character**.
- [ ] Editor steps Describe, Prompts (copy buttons; green/magenta toggle; for existing characters a base download),
  Images (one slot each, checkerboard, "check this one" flag), Face (canvas: head box on base only, 3 mouth points,
  2 eye ovals; drag, arrow-key nudge, zoom, skin pick, blinks toggle, opening slider, "Use base marks", preview),
  Test and save. Copy to clipboard needs a fallback because phones reach the app over plain http.
- [ ] Verify with a Playwright run: whole flow with generated test images at 1280px and 375px, no page errors,
  no horizontal overflow, saved character selectable on Create, test video produced. Look at the screenshots.
- [ ] Remove test characters and drafts. Run all unit tests.
