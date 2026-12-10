"""Cinema V2 AI script parser, dynamic background list injector, and line-level cue extractor."""
import re

from .character import Character, list_characters
from .cinema_scenes import CINEMA_SCENES, MOTION_SPEEDS, VEHICLES, WEATHERS, list_cinema_backgrounds
from .dialogue import CAST_COLORS, _PREFIX_RE, _norm, infer_reactions
from .expressions import NAMES as EXPR_NAMES
from .script_parse import parse_script
from .tts import all_voices
from .vector_char import list_movie_characters, load_movie_character

_SCENE_HDR_RE = re.compile(r"^(?:={2,}|-{2,}|#{1,3})?\s*SCENE(?:\s+\d+)?\s*(?:[:\-–—]\s*(.*?))?\s*(?:={2,}|-{2,})?\s*$", re.IGNORECASE)
_META_LINE_RE = re.compile(
    r"^(TITLE|ASPECT|SUBTITLES|END|LOCATION|TRANSITION|BGM|LAYOUT|MOTION|VEHICLE|WEATHER|BG_SPEED|BG_PROMPT|SFX_VOLUME|BGM_VOLUME)\s*:\s*(.*)$",
    re.IGNORECASE,
)
_CAST_HDR_RE = re.compile(r"^CAST\s*:?\s*$", re.IGNORECASE)

_CUE_RE = re.compile(
    r"\[(cam|enter|exit|scene|bgm|sfx|transition|gesture|action|facing|angle|motion|vehicle|weather)\s*:\s*([A-Za-z0-9_:-]+)\]",
    re.IGNORECASE,
)

_VALID_CAMS = {"wide", "closeup", "twoshot", "ots_left", "ots_right", "pan_left", "pan_right", "tracking", "shake", "cut"}
_VALID_DIRS = {"left", "right"}
_VALID_FACINGS = {"left", "right", "front"}
_VALID_ANGLES = {"auto", "front", "three_quarter_left", "three_quarter_right", "3_4_left", "3_4_right", "side_left", "side_right", "back"}
_VALID_TRANSITIONS = {"crossfade", "fade_black", "whip_pan", "cut"}

_LOC_ALIAS = {
    "highway": "highway_drive", "highway drive": "highway_drive", "driving": "highway_drive", "car": "highway_drive",
    "highway night": "highway_night", "night drive": "highway_night",
    "train": "train_window", "train window": "train_window", "moving train": "train_window",
    "station": "train_platform", "platform": "train_platform", "railway": "train_platform",
    "street": "city_street", "city": "city_street", "road": "city_street",
    "park": "park_jog", "jogging park": "park_jog", "morning walk": "park_jog",
    "beach": "beach", "rooftop": "rooftop_night", "airport": "airport",
    "living room": "living_room", "home": "living_room", "house": "living_room",
    "bedroom": "bedroom", "bed": "bedroom", "room": "bedroom",
    "kitchen": "kitchen", "office": "office", "desk": "office",
    "cafe": "cafe", "coffee shop": "cafe", "classroom": "classroom", "school": "classroom",
    "hospital": "hospital", "courtroom": "courtroom", "court": "courtroom",
    "gym": "gym", "call": "phone_call", "phone call": "phone_call", "stage": "stage",
}


def get_ai_cinema_prompt():
    """Return full AI Cinema Script Prompt dynamically listing EVERY built-in & custom background."""
    bgs = list_cinema_backgrounds()
    builtin_ids = [b["id"] for b in bgs if not b["custom"]]
    custom_entries = [f"{b['id']} ({b['label']})" for b in bgs if b["custom"]]
    custom_block = (
        "\n  Custom AI / Uploaded Backgrounds installed right now:\n  - " + "\n  - ".join(custom_entries)
        if custom_entries else "\n  Custom Backgrounds: (none saved yet — emit BG_PROMPT if you invent a new location!)"
    )

    return f"""Write a hilarious, visually rich 2 to 4 minute multi-scene 2D animated movie script for Standup Studio Cinema V2.

VECTOR MOVIE CAST (mic-free full-body 2D animated cast — use exact names):
- Vikram: Sharp, sarcastic older-brother lead in charcoal blazer.
- Meera: Quick-witted, expressive woman in maroon jacket.
- Kabir: Young, hyped-up buddy in navy bomber hoodie.
- Chintu: Deadpan, literal cartoon buddy who asks funny innocent questions.

AVAILABLE VOICES (match language accurately):
- Pure English dialogue (Kokoro 82M):
  Male: Kokoro Adam, Kokoro Michael, Kokoro Puck, Kokoro George
  Female: Kokoro Heart, Kokoro Bella, Kokoro Emma
- Pure Devanagari Hindi (हिंदी) dialogue (Kokoro 82M):
  Male: Kokoro Om, Kokoro Rishi | Female: Kokoro Ananya, Kokoro Kavya
- Multilingual Expressive / Cloned Voices (Local VoxCPM, Hindi & English):
  VoxCPM Natural, VoxCPM Expressive, VoxCPM Deep Narrator
- Speed: slow | normal | fast

AVAILABLE BACKGROUNDS (always reuse from this exact list first!):
- Built-in Locations: {", ".join(builtin_ids)}{custom_block}

IF YOU NEED A NEW LOCATION NOT IN THE LIST:
Pick the closest fallback ID for LOCATION, AND immediately add a line:
BG_PROMPT: <detailed 2D flat-vector background description, 16:9 or 21:9 seamless panorama, empty scene with NO people or text>
so I can generate and upload that exact background in one click!

SCENE WORLD CONTROLS (add right under each === SCENE N: Title ===):
- LOCATION: <any ID above>
- MOTION: static | walk_scroll | jog_scroll | run_scroll | sprint_scroll | drive_right | drive_left | train_right | train_left
- VEHICLE: none | car_sedan | car_suv | auto_rickshaw | bike | bus | train_cabin
- WEATHER: clear | rain | night | sunset
- BG_SPEED: 1.0 (use 0.5 slow, 1.5 fast, 2.0 frantic)
- TRANSITION: crossfade | fade_black | whip_pan | cut
- BGM: quirky | upbeat | tense | emotional | none
- LAYOUT: stage | cutaway

INLINE ANIMATION, CAMERA & SFX CUES (place inside any dialogue line):
- Facial expressions: [deadpan], [smug], [sarcastic], [teasing], [laugh], [excited], [shock], [angry], [confused], [shrug], [sad], [thinking]
- Body & Camera Angles: [angle: front], [angle: three_quarter_left], [angle: three_quarter_right], [angle: side_left], [angle: side_right], [angle: back]
- Realistic Full-Body Actions (all limbs + hair animate!):
  [action: walk], [action: jog], [action: run], [action: sprint], [action: sit], [action: sit_talk], [action: drive], [action: ride_train], [action: sleep], [action: lie_awake], [action: clap], [action: wave], [action: point], [action: shrug], [action: laugh_hard], [action: facepalm], [action: dance], [action: jump], [action: cross_arms], [action: phone_hold], [action: typing]
- Camera Shots: [cam: wide], [cam: closeup], [cam: twoshot], [cam: ots_left], [cam: ots_right], [cam: pan_left], [cam: pan_right], [cam: tracking], [cam: shake]
- Sound Effects: [sfx: phone_ring], [sfx: ping], [sfx: door_slam], [sfx: vine_boom], [sfx: record_scratch], [sfx: crickets], [sfx: whoosh], [sfx: footsteps]

TTS PRONUNCIATION RULES:
1. Keep each character 100% in spoken English (no Roman Hinglish like "Yaar"/"mummy") if using an English voice, OR 100% Devanagari Hindi if using a Hindi voice.
2. Spell out all numbers, times, and acronyms ("ten in the morning", "hundred", "H R" — NEVER "10 AM", "100", "HR", or emojis).
3. Put NOTHING outside ONE ```text code block below.

REQUIRED OUTPUT FORMAT:
```text
TITLE: <Short Movie Title>
ASPECT: 16:9
SUBTITLES: cinema
END: Subscribe @micd.own for Part 2!

CAST:
- Vikram | Kokoro Adam | normal
- Meera | Kokoro Heart | normal

=== SCENE 1: Late Morning Wakeup ===
LOCATION: bedroom
MOTION: static
VEHICLE: none
WEATHER: clear
TRANSITION: fade_black
BGM: quirky
LAYOUT: stage
BG_PROMPT: Warm sunny cluttered apartment bedroom with unmade bed, alarm clock, poster on wall, empty 2D vector style, no people
Vikram: [confused] [angle: side_right] [action: sleep] Five more minutes... nobody noticed I missed the standup call.
Meera: [angry] [enter: left] [action: point] [sfx: door_slam] It is eleven in the morning and your boss is in our living room!

=== SCENE 2: Highway Chase ===
LOCATION: highway_drive
MOTION: drive_right
VEHICLE: car_sedan
WEATHER: clear
TRANSITION: whip_pan
BGM: upbeat
LAYOUT: stage
Vikram: [shock] [angle: side_right] [action: drive] [cam: wide] Hold on! Taking the shortcut through five traffic lights!
Meera: [deadpan] [angle: side_right] [action: sit_talk] [cam: closeup] You are stuck behind a tractor in a school zone!
```

Create 3 to 5 funny connected movie scenes (around 25–40 dialogue turns) making full use of scrolling travel scenes (cars, trains, park jogging), sleeping/sitting/running poses, and camera angles!
TOPIC: [Write your story idea here, e.g. "Road trip disaster in a rental auto-rickshaw" or "Training for a marathon at six in the morning"]
LANGUAGE: English"""


def _resolve_location(raw_loc):
    val = (raw_loc or "").strip()
    if val.startswith("custom:"):
        return val
    low = val.lower().replace("-", "_")
    if low in CINEMA_SCENES:
        return low
    norm = re.sub(r"[\s_]+", " ", low).strip()
    return _LOC_ALIAS.get(norm, "city_street")


def extract_cinema_cues(text):
    """Strip inline Cinema cues `[cam/enter/exit/motion/vehicle/weather/angle/action/...]` cleanly."""
    cues = {}

    def _collect(m):
        kind = m.group(1).lower()
        val = m.group(2).lower().replace("-", "_")
        if kind == "cam" and val in _VALID_CAMS:
            cues["cam"] = val
        elif kind in ("enter", "exit") and val in _VALID_DIRS:
            cues["actor_motion"] = f"{kind}_{val}"
        elif kind == "motion" and val in MOTION_SPEEDS:
            cues["world_motion"] = val
        elif kind == "vehicle" and val in VEHICLES:
            cues["vehicle"] = val
        elif kind == "weather" and val in WEATHERS:
            cues["weather"] = val
        elif kind == "scene":
            cues["scene"] = _resolve_location(m.group(2))
        elif kind == "transition" and val in _VALID_TRANSITIONS:
            cues["transition"] = val
        elif kind == "bgm":
            cues["bgm"] = val
        elif kind == "sfx":
            cues.setdefault("sfx", []).append(val)
        elif kind in ("gesture", "action"):
            cues["gesture"] = val
            cues["action"] = val
        elif kind == "angle" and val in _VALID_ANGLES:
            cues["angle"] = val
        elif kind == "facing" and val in _VALID_FACINGS:
            cues["facing"] = val
        return ""

    cleaned = re.sub(r" {2,}", " ", _CUE_RE.sub(_collect, text or "")).strip()
    return cleaned, cues


def _build_aliases(cast):
    vec_ids = set(list_movie_characters())
    valid_by_char = {}
    aliases = {}
    for idx, c in enumerate(cast):
        cid = c["char"]
        if c.get("vector") or cid in vec_ids:
            vspec = load_movie_character(cid)
            exprs = set(c.get("expressions") or EXPR_NAMES)
            name = c.get("name") or vspec["name"]
        else:
            exprs = set(c["expressions"]) if c.get("expressions") else set(Character(cid).names())
            name = c.get("name") or Character(cid).name
        valid_by_char[cid] = exprs
        aliases[_norm(cid)] = cid
        aliases[_norm(name)] = cid
        aliases[f"speaker {idx + 1}"] = cid
        aliases[f"char {idx + 1}"] = cid
    return valid_by_char, aliases


def parse_cinema_dialogue(script_text, cast, tag_map, max_chars=52, breaks=True):
    """Parse dialogue lines with turn indices (for per-line mic recording) + full Cinema cues."""
    if not cast or len(cast) < 2 or len(cast) > 4:
        raise ValueError("Pick between 2 and 4 characters for a movie.")
    cast_ids = [c["char"] for c in cast]
    if len(set(cast_ids)) != len(cast_ids):
        raise ValueError("Each slot in the cast must be a different character.")

    valid_by_char, aliases = _build_aliases(cast)
    lines = [ln for ln in (script_text or "").splitlines() if ln.strip()]
    if not lines:
        raise ValueError("Scene script is empty.")

    # Each non-empty dialogue line becomes one addressable turn (`turn_idx`) for optional mic recording
    turns = []
    cur_speaker = cast_ids[0]
    for ln in lines:
        m = _PREFIX_RE.match(ln)
        body = ln.strip()
        if m:
            cand = _norm(m.group(1))
            if cand in aliases:
                cur_speaker = aliases[cand]
                body = m.group(2).strip()
        if body:
            turns.append((cur_speaker, body))

    chunks = []
    for turn_idx, (speaker, body) in enumerate(turns):
        clean_body, cues = extract_cinema_cues(body)
        parsed = parse_script(clean_body, tag_map, valid_by_char[speaker], max_chars=max_chars, breaks=breaks)
        listeners = [cid for cid in cast_ids if cid != speaker]
        for ci, ch in enumerate(parsed):
            ch["speaker"] = speaker
            ch["turn_idx"] = turn_idx
            ch["reactions"] = infer_reactions(ch["expr"], ch["text"], listeners, valid_by_char, turn_idx + ci)
            for key in ("cam", "scene", "bgm", "transition", "gesture", "action", "facing", "angle", "world_motion", "vehicle", "weather"):
                if key in cues and ci == 0:
                    ch[key] = cues[key]
            if "actor_motion" in cues and ci == 0:
                ch["motion"] = cues["actor_motion"]
            if "sfx" in cues and ci == 0:
                ch["sfx"] = list(cues["sfx"])
            chunks.append(ch)
    return chunks, turns


def parse_cinema_script(raw_text):
    """Parse a complete multi-scene AI Cinema script into cast, locations, motion & BG prompts."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Paste an AI-generated Cinema script first.")

    m_fence = re.search(r"```(?:[a-zA-Z0-9_-]*)\n([\s\S]*?)```", text)
    if m_fence:
        text = m_fence.group(1).strip()

    all_chars = {}
    for cid in list_movie_characters():
        vs = load_movie_character(cid)
        all_chars[_norm(cid)] = (cid, True)
        all_chars[_norm(vs["name"])] = (cid, True)
    for cid in list_characters():
        ch = Character(cid)
        all_chars.setdefault(_norm(cid), (cid, False))
        all_chars.setdefault(_norm(ch.name), (cid, False))

    voice_lookup = {v["name"].lower(): v["id"] for v in all_voices()}
    voice_lookup.update({v["id"].lower(): v["id"] for v in all_voices()})

    title = "Untitled Cinema Episode"
    aspect = "16:9"
    subtitle_style = "cinema"
    end_text = "Subscribe @micd.own for Part 2!"
    cast_out = []
    seen_chars = set()
    scenes = []
    cur_scene = None
    in_cast = False

    def _ensure_scene(name=None):
        nonlocal cur_scene
        cur_scene = {
            "name": name or f"Scene {len(scenes) + 1}",
            "location": "city_street",
            "motion": "static",
            "vehicle": "none",
            "weather": "clear",
            "bg_speed": 1.0,
            "bg_prompt": "",
            "transition": "crossfade",
            "bgm": "quirky",
            "layout": "stage",
            "bgm_volume": 0.22,
            "sfx_volume": 0.45,
            "voice_overrides": {},
            "_lines": [],
        }
        scenes.append(cur_scene)

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue

        sm = _SCENE_HDR_RE.match(ln)
        if sm:
            in_cast = False
            sc_title = (sm.group(1) or "").strip() or f"Scene {len(scenes) + 1}"
            _ensure_scene(sc_title)
            continue

        if _CAST_HDR_RE.match(ln):
            in_cast = True
            continue

        mm = _META_LINE_RE.match(ln)
        if mm:
            key, val = mm.group(1).upper(), mm.group(2).strip()
            if cur_scene is None and key in ("TITLE", "ASPECT", "SUBTITLES", "END"):
                if key == "TITLE" and val:
                    title = val
                elif key == "ASPECT":
                    aspect = "9:16" if "9:16" in val else "16:9"
                elif key == "SUBTITLES":
                    subtitle_style = "reel" if "reel" in val.lower() else "cinema"
                elif key == "END":
                    end_text = val
                continue
            if cur_scene is None:
                _ensure_scene("Scene 1")
            vlow = val.lower().replace("-", "_").strip()
            if key == "LOCATION":
                loc = _resolve_location(val)
                cur_scene["location"] = loc
                meta = CINEMA_SCENES.get(loc)
                if meta:
                    if cur_scene["motion"] == "static":
                        cur_scene["motion"] = meta["default_motion"]
                    if cur_scene["vehicle"] == "none":
                        cur_scene["vehicle"] = meta["default_vehicle"]
                    if cur_scene["weather"] == "clear":
                        cur_scene["weather"] = meta["default_weather"]
            elif key == "MOTION" and vlow in MOTION_SPEEDS:
                cur_scene["motion"] = vlow
            elif key == "VEHICLE" and vlow in VEHICLES:
                cur_scene["vehicle"] = vlow
            elif key == "WEATHER" and vlow in WEATHERS:
                cur_scene["weather"] = vlow
            elif key == "BG_SPEED":
                try:
                    cur_scene["bg_speed"] = max(0.25, min(3.0, float(val)))
                except Exception:
                    pass
            elif key == "BG_PROMPT":
                cur_scene["bg_prompt"] = val
            elif key == "TRANSITION" and vlow in _VALID_TRANSITIONS:
                cur_scene["transition"] = vlow
            elif key == "BGM":
                cur_scene["bgm"] = vlow if vlow in ("quirky", "upbeat", "tense", "emotional", "none") else "quirky"
            elif key == "LAYOUT":
                cur_scene["layout"] = "cutaway" if "cut" in vlow else "stage"
            continue

        if in_cast and (ln.startswith("-") or "|" in ln):
            row = ln.lstrip("-•* ").strip()
            parts = [p.strip() for p in row.split("|")]
            cname = parts[0] if parts else ""
            cvoice = parts[1] if len(parts) > 1 else "Kokoro Adam"
            cspeed = parts[2].lower() if len(parts) > 2 else "normal"
            pair = all_chars.get(_norm(cname))
            if pair and pair[0] not in seen_chars and len(cast_out) < 4:
                cid, is_vec = pair
                seen_chars.add(cid)
                vid = voice_lookup.get(cvoice.lower(), "kokoro:am_adam")
                if cspeed not in ("slow", "normal", "fast"):
                    cspeed = "normal"
                cast_out.append({
                    "char": cid,
                    "voice": vid,
                    "speed": cspeed,
                    "vector": is_vec,
                    "voice_mode": "auto",
                    "color": CAST_COLORS[len(cast_out) % len(CAST_COLORS)],
                })
            continue

        in_cast = False
        if cur_scene is None:
            _ensure_scene("Scene 1")
        pm = _PREFIX_RE.match(ln)
        if pm:
            pair = all_chars.get(_norm(pm.group(1)))
            if pair and pair[0] not in seen_chars and len(cast_out) < 4:
                cid, is_vec = pair
                seen_chars.add(cid)
                def_v = "kokoro:af_heart" if cid in ("meera", "mic_didi") else "kokoro:am_adam"
                cast_out.append({"char": cid, "voice": def_v, "speed": "normal", "vector": is_vec, "voice_mode": "auto", "color": CAST_COLORS[len(cast_out) % len(CAST_COLORS)]})
        cur_scene["_lines"].append(ln)

    if len(cast_out) < 2:
        for cid in ("vikram", "meera", "kabir", "chintu"):
            if cid not in seen_chars:
                seen_chars.add(cid)
                def_v = "kokoro:af_heart" if cid == "meera" else "kokoro:am_adam"
                cast_out.append({"char": cid, "voice": def_v, "speed": "normal", "vector": True, "voice_mode": "auto", "color": CAST_COLORS[len(cast_out) % len(CAST_COLORS)]})
            if len(cast_out) >= 2:
                break

    final_scenes = []
    for sc in scenes:
        lines = sc.pop("_lines")
        if not lines:
            continue
        sc["script"] = "\n".join(lines)
        final_scenes.append(sc)
    if not final_scenes:
        raise ValueError("No scene dialogue found in the pasted Cinema script.")

    return {
        "title": title,
        "aspect": aspect,
        "subtitle_style": subtitle_style,
        "end_text": end_text,
        "cast": cast_out,
        "scenes": final_scenes,
    }
