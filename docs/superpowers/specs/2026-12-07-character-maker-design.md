# Character maker - design

## Intent
Standup Studio has one character (Mic Bhai) with five expressions. The user wants more characters and more
expressions, made without help: a screen that gives the AI image prompts, takes the generated images, marks
the mouth and eyes, and adds the character to the picker.

## Goals
- Make a new character from start to finish inside the app.
- Offer 11 expressions; save with only some and add the rest later.
- Mark the face once on the base image and reuse it on the others, with manual correction.
- Add expressions to existing characters, including Mic Bhai.

## Non-goals
- Generating images inside the app (no AI service, no API key). The user copies prompts into their own AI tool.
- Automatic face detection.
- Custom expression names beyond the 11.
- Deleting characters from the app (delete the folder in `characters/`).

## Anti-goals (a failure even if it "works")
- The head jumps or changes size when the expression changes in a video.
- Mic Bhai videos look different from before when no new expressions have been added.
- Closing the page loses uploaded images or marks.

## Constraints
- No new dependencies (OpenCV, Pillow, numpy, FastAPI are already present). Works offline.
- Plain HTML/CSS/JS in `web/`, matching the current design. No login.
- The character folder format stays: `characters/<id>/character.json` + one PNG per expression.
- The renderer assumes 768x1376 transparent PNGs with **no mouth drawn**; it draws the mouth itself.
  A wider image shape breaks it, so every upload is converted to exactly 768x1376.
- The project is not a git repository.

## Approaches
| | How marking works | Trade-off |
|---|---|---|
| A. Click every image | Mouth and eyes marked on each | Reliable, about 44 clicks per character |
| **B. Mark once, then check** | Mark the base; copy to others; fix any that are off | Little work; copying can miss if the AI moved the head |
| C. Fully automatic | App detects the face | Unreliable on cartoons, needs an extra model |

**Chosen by the user: B.**

## The screen
A third tab, **Characters**, lists existing characters and has **Make a character**. Making or editing one:

1. **Describe** - name, and a short description ("angry uncle, kurta, round glasses").
2. **Prompts** - a copy button for the base prompt and for each expression prompt.
3. **Images** - one upload slot per expression. The base (deadpan) comes first and is required.
4. **Face** - mark the base; check and correct the others.
5. **Test and save**.

Steps can be revisited. Work is kept as a draft on disk and survives closing the page or restarting the app.

## Expressions
| Name | When the character lacks it, use |
|---|---|
| deadpan (base, required) | - |
| smirk, wink, point, shrug | deadpan |
| angry | smirk |
| shocked | point |
| laughing | wink |
| sad, confused | shrug |
| thinking | deadpan |

Fallbacks chain until they reach one the character has.

Script tags: `angry`, `annoyed`, `frustrated` -> angry; `shock`, `disbelief` -> shocked; `laugh`, `chuckle`,
`giggle` -> laughing; `sad` -> sad; `confused` -> confused; `thinking`, `curious`, `hmm` -> thinking. All other
tags map as today. Both `tag_map.json` and the default map in `studio/config.py` change. With the fallbacks,
Mic Bhai gets the same result as today. The punctuation and rotation rules for untagged lines stay.

## Prompts
Base prompt (description inserted):

> Flat 2D cartoon character of {description}. Thick clean black outlines, flat colours, big head. Front view,
> facing the viewer, standing, shown from the top of the head to the thighs, centred, holding a microphone in
> one hand. Neutral deadpan expression with half-closed eyes. **Draw no mouth and no lips at all** - leave the
> skin below the nose blank. Plain solid pure green (#00FF00) background, no shadow, no text. Tall 9:16 image.

If the character wears green, the prompt asks for pure magenta (#FF00FF) instead (a toggle on step 2).

Expression prompt (attach the base image to the AI tool):

> Edit the attached image. Keep the same character, outfit, art style, size, position and background. Change
> only {what changes}. Draw no mouth and no lips. 

`{what changes}` is written per expression, e.g. angry: "the eyebrows and eyes to look angry". Point and shrug
also change the free hand.

The step says in plain words: make the base first, then attach it for every other expression.

## Image handling on upload
1. Accept PNG, JPG, WEBP up to 20 MB.
2. Remove the background: keep existing transparency; otherwise remove the solid colour found at the borders,
   including enclosed gaps (between arm and body) for green/magenta, and clean the coloured fringe. If the
   border is not one solid colour, reject with a message saying how to fix the prompt. Show the cut-out on a
   checkerboard so the user can judge it.
3. **Base:** scale and place on 768x1376: figure centred, bottom edge on the bottom of the canvas, top of the
   head about 230 px down (narrower scale if it would not fit the width).
4. **Others:** line up with the base by matching the head (shift and small size change), and save the aligned
   image. This is what stops the head jumping, and what lets the base marks apply unchanged. If the match is
   weak, flag the slot "check this one".
5. Replacing the base re-aligns all other images and flags them for checking.

## Marking
- **Head box** (base only, one per character): sets which part tilts and nods, and the neck pivot.
- **Mouth:** three points - left end, middle, right end - joined by a smooth curve.
- **Eyes:** two ovals, moved and resized.
- **Skin colour** (used for blinking): picked automatically above the eyes; the user can click to re-pick.
- **Blinks:** on/off per expression; off by default for wink and laughing.
- **Mouth opening size:** one slider per character.

Points are dragged, and can be nudged with arrow keys. The canvas can be zoomed. Other expressions start with
a copy of the base marks. Changing the base marks updates every expression the user has not adjusted by hand.
A preview next to the canvas shows the mouth closed, open, and mid-blink, drawn by the real renderer code so it
matches the video.

## Test and save
- Optional **Test video**: a short clip using the example audio that steps through the expressions.
- **Save** needs a name, the base image, the head box and base marks. It writes the character folder and the
  character appears in the Create page's picker without restarting.
- A name that is already taken gets a number added; it never overwrites another character.

## Editing existing characters
Opening a saved character loads its images and marks. Existing marks and images stay exactly as they are
unless the user changes them. The old `character.json` is copied to `character.json.bak` before saving.
For Mic Bhai, the base prompt step is replaced by "attach this image" with a download button for deadpan.png.

## Left to the builder (my calls)
- Draft storage location, API shapes, the matching method, and file layout of the new code (keep character
  maker code in its own files rather than growing `app.py` and `app.js`).
- Laptop is the main target for marking; the screen must still work on a phone.
- Automated tests for background removal, alignment, mark-to-`character.json` conversion and expression
  fallback; pytest may be added as a development-only dependency.

## Risk to check early
AI tools may redraw the head differently between expressions, which alignment cannot fully fix. Test with real
generated images as soon as upload and alignment work.
