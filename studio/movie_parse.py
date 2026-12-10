"""Parse a full multi-scene AI movie script into structured vector cast, voices, locations, and scenes."""
import re

from .character import Character, list_characters
from .dialogue import _PREFIX_RE, _norm
from .tts import all_voices
from .vector_char import list_movie_characters, load_movie_character

AI_MOVIE_PROMPT = """Write a funny 2 to 4 minute multi-scene animated comedy script formatted for Standup Studio auto-import.

MOVIE VECTOR CHARACTERS (mic-free, full-body 2D animated cast — use exact names):
- Vikram: Sharp, sarcastic older-brother lead in charcoal blazer.
- Meera: Quick-witted, expressive woman in maroon jacket.
- Kabir: Young, hyped-up buddy in navy bomber hoodie.
- Chintu: Deadpan, literal cartoon buddy who asks funny innocent questions.

AVAILABLE VOICES (pick exact voice matching script language):
- Pure English dialogue (Kokoro 82M — recommended):
  Male: Kokoro Adam, Kokoro Michael, Kokoro Puck, Kokoro George
  Female: Kokoro Heart, Kokoro Bella, Kokoro Emma
- Pure Devanagari Hindi (हिंदी) dialogue (Kokoro 82M):
  Male: Kokoro Om, Kokoro Rishi | Female: Kokoro Ananya, Kokoro Kavya
- Multilingual Expressive / Cloned Voices (Local VoxCPM, Hindi & English):
  VoxCPM Natural, VoxCPM Expressive, VoxCPM Deep Narrator
- Speed: slow | normal | fast

AVAILABLE SCENE SETTINGS:
- LOCATION: living_room | office | cafe | street | phone_call | stage
- TRANSITION: crossfade | fade_black | whip_pan | cut
- BGM: quirky | upbeat | tense | emotional | none
- LAYOUT: stage | cutaway

INLINE ANIMATION, CAMERA & SFX CUES (place right inside any dialogue line):
- Facial expressions: [deadpan], [smug], [sarcastic], [teasing], [laugh], [excited], [shock], [angry], [confused], [shrug], [sad], [thinking]
- Full-body Vector Actions (arms, legs, hands, hair all move!):
  [action: walk], [action: run], [action: clap], [action: wave], [action: point], [action: shrug], [action: laugh_hard], [action: facepalm], [action: sit], [action: dance], [action: jump], [action: cross_arms], [action: phone_hold], [action: typing]
- Character Facing / Entrances: [facing: left|right|front], [enter: left|right], [exit: left|right]
- Camera shots: [cam: wide], [cam: closeup], [cam: twoshot], [cam: pan_left], [cam: pan_right], [cam: shake]
- Sound effects: [sfx: phone_ring], [sfx: ping], [sfx: door_slam], [sfx: vine_boom], [sfx: record_scratch], [sfx: crickets], [sfx: whoosh], [sfx: footsteps]

TTS PRONUNCIATION RULES:
1. Keep each character 100% in natural spoken English (no Roman Hinglish like "Yaar"/"mummy") if assigned an English voice, OR 100% Devanagari Hindi if assigned a Hindi voice.
2. Spell out all numbers, times, and acronyms as spoken ("fifteen", "ten in the morning", "H R" — NEVER "15", "10 AM", "HR", "lol", or emojis).
3. Put NOTHING outside the single code block below, and match header keys EXACTLY so Standup Studio imports everything in one click.

REQUIRED OUTPUT FORMAT (put everything inside ONE ```text code block):
```text
TITLE: <Short Funny Episode Title>
ASPECT: 16:9
SUBTITLES: cinema
END: Subscribe @micd.own for Part 2!

CAST:
- <Character Name> | <Exact Voice Name> | <slow|normal|fast>
- <Character Name> | <Exact Voice Name> | <slow|normal|fast>

=== SCENE 1: <Scene Title> ===
LOCATION: <living_room|office|cafe|street|phone_call|stage>
TRANSITION: <crossfade|fade_black|whip_pan|cut>
BGM: <quirky|upbeat|tense|emotional|none>
LAYOUT: <stage|cutaway>
<Character Name>: [smug] [action: phone_hold] [sfx: phone_ring] Spoken line here...
<Character Name>: [shock] [action: jump] [cam: closeup] Spoken reaction here...

=== SCENE 2: <Scene Title> ===
...
```

Create 3 to 5 funny interconnected scenes (roughly 25–40 dialogue turns total) with lively body actions (`walk`, `run`, `clap`, `point`, `dance`, `sit`, `facepalm`) and strong comedic timing!
TOPIC: [Put your episode topic here, e.g. "Trying to sneak out of the office early on Friday" or "Morning gym resolution disaster"]
LANGUAGE: English"""

_SCENE_HDR_RE = re.compile(r"^(?:={2,}|-{2,}|#{1,3})?\s*SCENE(?:\s+\d+)?\s*(?:[:\-–—]\s*(.*?))?\s*(?:={2,}|-{2,})?\s*$", re.IGNORECASE)
_META_LINE_RE = re.compile(r"^(TITLE|ASPECT|SUBTITLES|END|LOCATION|TRANSITION|BGM|LAYOUT|SFX_VOLUME|BGM_VOLUME)\s*:\s*(.*)$", re.IGNORECASE)
_CAST_HDR_RE = re.compile(r"^CAST\s*:?\s*$", re.IGNORECASE)

_LOC_MAP = {
    "stage": "stage", "club": "stage", "standup": "stage", "comedy club": "stage", "standup stage": "stage",
    "living room": "living_room", "living_room": "living_room", "home": "living_room", "room": "living_room", "apartment": "living_room", "couch": "living_room",
    "office": "office", "desk": "office", "office desk": "office", "work": "office", "cubicle": "office",
    "cafe": "cafe", "cozy cafe": "cafe", "coffee shop": "cafe", "restaurant": "cafe",
    "street": "street", "park": "street", "road": "street", "outside": "street", "street / park": "street",
    "phone": "phone_call", "phone call": "phone_call", "phone_call": "phone_call", "call": "phone_call", "split screen": "phone_call",
}
_TRANS_MAP = {
    "crossfade": "crossfade", "fade": "fade_black", "fade to black": "fade_black", "fade_black": "fade_black",
    "whip": "whip_pan", "whip pan": "whip_pan", "whip_pan": "whip_pan", "pan": "whip_pan",
    "cut": "cut", "hard cut": "cut",
}
_BGM_MAP = {
    "none": "none", "off": "none", "silence": "none",
    "quirky": "quirky", "quirky comedy": "quirky", "comedy": "quirky", "funny": "quirky",
    "upbeat": "upbeat", "upbeat groove": "upbeat", "happy": "upbeat", "cheerful": "upbeat",
    "tense": "tense", "suspense": "tense", "awkward": "tense", "dramatic": "tense",
    "emotional": "emotional", "emotional warm": "emotional", "sad": "emotional", "warm": "emotional",
}


def _strip_fences(text):
    s = (text or "").strip()
    m = re.match(r"^```[A-Za-z0-9_-]*\s*\n(.*)\n```\s*$", s, re.DOTALL)
    return m.group(1).strip() if m else s


def _resolve_char(token, char_aliases):
    k = _norm(token)
    if k in char_aliases:
        return char_aliases[k]
    for alias, cid in char_aliases.items():
        if k and (k in alias or alias in k):
            return cid
    return None


def _resolve_voice(token, default_idx=0, hindi_hint=False):
    k = _norm(token)
    if k:
        for v in all_voices():
            if k == _norm(v["id"]) or k == _norm(v["name"]) or k in _norm(v["id"]) or k in _norm(v["name"]):
                return v["id"]
    en_defaults = ["kokoro:am_adam", "kokoro:af_heart", "kokoro:am_puck", "kokoro:bm_george"]
    hi_defaults = ["kokoro:hm_omega", "kokoro:hf_alpha", "kokoro:hm_psi", "kokoro:hf_beta"]
    pool = hi_defaults if hindi_hint else en_defaults
    return pool[default_idx % len(pool)]


def _looks_hindi(text):
    return any("\u0900" <= ch <= "\u097f" for ch in (text or ""))


def parse_movie_script(raw_text, prefer_vector=True):
    """Parse an AI-generated screenplay into `{title, aspect, subtitle_style, end_text, cast, scenes, warnings}`."""
    text = _strip_fences(raw_text)
    if not text:
        raise ValueError("Paste a movie script first.")

    vec_ids = list_movie_characters()
    cut_ids = list_characters()
    avail_ids = vec_ids if (prefer_vector and len(vec_ids) >= 2) else cut_ids
    if len(avail_ids) < 2:
        raise ValueError("At least 2 characters are needed.")

    char_aliases = {}
    for cid in vec_ids:
        vs = load_movie_character(cid)
        char_aliases[_norm(cid)] = cid
        char_aliases[_norm(vs["name"])] = cid
    # Also map standup character aliases smoothly (or exact cutout ids if not shadowed)
    for cid in cut_ids:
        ch = Character(cid)
        if not prefer_vector:
            char_aliases[_norm(cid)] = cid
            char_aliases[_norm(ch.name)] = cid
        else:
            char_aliases.setdefault(_norm(cid), cid)
            char_aliases.setdefault(_norm(ch.name), cid)

    title = "My Comedy Episode"
    aspect = "16:9"
    subtitle_style = "cinema"
    end_text = ""

    explicit_cast = []
    scenes = []
    cur_scene = None
    in_cast = False
    warnings = []

    def ensure_scene():
        nonlocal cur_scene
        if cur_scene is None:
            cur_scene = {
                "name": f"Scene {len(scenes) + 1}",
                "location": "living_room",
                "transition": "crossfade",
                "bgm": "quirky",
                "bgm_volume": 0.22,
                "sfx_volume": 0.45,
                "layout": "stage",
                "lines": [],
            }
            scenes.append(cur_scene)
        return cur_scene

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue

        if _CAST_HDR_RE.match(ln):
            in_cast = True
            continue

        m_sc = _SCENE_HDR_RE.match(ln)
        if m_sc and ":" not in ln.split("SCENE", 1)[0]:
            in_cast = False
            sc_title = (m_sc.group(1) or "").strip() or f"Scene {len(scenes) + 1}"
            cur_scene = {
                "name": sc_title,
                "location": "living_room",
                "transition": "crossfade",
                "bgm": "quirky",
                "bgm_volume": 0.22,
                "sfx_volume": 0.45,
                "layout": "stage",
                "lines": [],
            }
            scenes.append(cur_scene)
            continue

        m_meta = _META_LINE_RE.match(ln)
        if m_meta:
            key = m_meta.group(1).upper()
            val = m_meta.group(2).strip()
            in_cast = False
            if key == "TITLE" and val:
                title = val[:60]
            elif key == "ASPECT" and ("9:16" in val or "16:9" in val):
                aspect = "9:16" if "9:16" in val else "16:9"
            elif key == "SUBTITLES":
                subtitle_style = "reel" if "reel" in val.lower() else "cinema"
            elif key == "END":
                end_text = val[:80]
            elif key == "LOCATION":
                sc = ensure_scene()
                sc["location"] = _LOC_MAP.get(_norm(val), "living_room")
            elif key == "TRANSITION":
                sc = ensure_scene()
                sc["transition"] = _TRANS_MAP.get(_norm(val), "crossfade")
            elif key == "BGM":
                sc = ensure_scene()
                sc["bgm"] = _BGM_MAP.get(_norm(val), "quirky")
            elif key == "LAYOUT":
                sc = ensure_scene()
                sc["layout"] = "cutaway" if "cut" in val.lower() else "stage"
            continue

        if in_cast:
            entry = ln.lstrip("-*• ").strip()
            parts = [p.strip() for p in re.split(r"\s*\|\s*", entry) if p.strip()]
            if len(parts) == 1 and ":" in entry:
                c_part, rest = entry.split(":", 1)
                parts = [c_part.strip()] + [p.strip() for p in re.split(r"[,/()]+", rest) if p.strip()]
            cid = _resolve_char(parts[0], char_aliases) if parts else None
            if cid and not any(c["char"] == cid for c in explicit_cast):
                v_tok = parts[1] if len(parts) > 1 else ""
                s_tok = (parts[2] if len(parts) > 2 else "normal").lower()
                speed = s_tok if s_tok in ("slow", "normal", "fast") else "normal"
                explicit_cast.append({"char": cid, "voice": v_tok, "speed": speed})
                continue
            elif not _PREFIX_RE.match(ln):
                if parts and parts[0]:
                    warnings.append(f"Skipped unrecognized cast entry '{parts[0]}'.")
                continue
            in_cast = False

        sc = ensure_scene()
        sc["lines"].append(ln)

    out_scenes = []
    detected_speakers = []
    hindi_lines = 0
    total_lines = 0
    for sc in scenes:
        if not sc["lines"]:
            continue
        for ln in sc["lines"]:
            total_lines += 1
            if _looks_hindi(ln):
                hindi_lines += 1
            mp = _PREFIX_RE.match(ln)
            if mp:
                cid = _resolve_char(mp.group(1), char_aliases)
                if cid and cid not in detected_speakers:
                    detected_speakers.append(cid)
        out_scenes.append({
            "name": sc["name"],
            "location": sc["location"],
            "transition": sc["transition"],
            "bgm": sc["bgm"],
            "bgm_volume": sc["bgm_volume"],
            "sfx_volume": sc["sfx_volume"],
            "layout": sc["layout"],
            "script": "\n".join(sc["lines"]),
        })

    if not out_scenes:
        raise ValueError("No dialogue lines found. Format lines as 'Character Name: [tag] Line'.")

    hindi_script = (hindi_lines / max(1, total_lines)) > 0.3

    final_cast = []
    seen = set()
    for idx, c in enumerate(explicit_cast):
        if len(final_cast) >= 4:
            break
        if c["char"] in seen:
            continue
        seen.add(c["char"])
        final_cast.append({
            "char": c["char"],
            "voice": _resolve_voice(c["voice"], idx, hindi_hint=hindi_script),
            "speed": c["speed"],
        })
    for cid in detected_speakers:
        if len(final_cast) >= 4:
            break
        if cid not in seen:
            seen.add(cid)
            final_cast.append({
                "char": cid,
                "voice": _resolve_voice("", len(final_cast), hindi_hint=hindi_script),
                "speed": "normal",
            })
    for cid in avail_ids:
        if len(final_cast) >= 2:
            break
        if cid not in seen:
            seen.add(cid)
            final_cast.append({
                "char": cid,
                "voice": _resolve_voice("", len(final_cast), hindi_hint=hindi_script),
                "speed": "normal",
            })

    return {
        "title": title,
        "aspect": aspect,
        "subtitle_style": subtitle_style,
        "end_text": end_text,
        "cast": final_cast,
        "scenes": out_scenes,
        "warnings": warnings,
    }
