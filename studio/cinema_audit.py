"""Cinema V2 Production Director Audit & Script Validator."""
import os
import re

from . import cinema_scenes as CS
from . import sfx
from .character import Character, list_characters
from .cinema import list_recordings
from .cinema_parse import _VALID_CAMS, _VALID_FACINGS, _VALID_TRANSITIONS, _build_aliases, parse_cinema_dialogue
from .cinema_rig import CINEMA_ACTIONS, CINEMA_ANGLES
from .config import load_tag_map
from .dialogue import _PREFIX_RE, _norm
from .script_parse import TAG_RE
from .tts import all_voices
from .vector_char import list_movie_characters, load_movie_character

_RAW_CUE_RE = re.compile(
    r"\[([a-zA-Z0-9_-]+)\s*:\s*([^\]]*)\]",
    re.IGNORECASE,
)
_FILLER_OPENERS = (
    "hi guys", "hello guys", "hello everyone", "hey guys", "welcome back",
    "today we", "today i want to", "aaj hum", "नमस्कार दोस्तों", "हेलो दोस्तों",
)
_AI_TELL_RE = re.compile(
    r"(let's dive in|here's the thing|here is what you need to know|the real question is|"
    r"truth bomb|game changer|not just .{1,30} but |it's not .{1,30}, it's )",
    re.IGNORECASE,
)


def clean_cinema_script(raw_text):
    """Non-destructive safe script formatting cleanup (never alters user comedy lines)."""
    lines = []
    for ln in (raw_text or "").splitlines():
        s = ln.strip()
        if not s:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        # Normalize extra spaces around dialogue colons or repeated spaces
        s = re.sub(r"\s{2,}", " ", s)
        # Remove empty [] brackets left accidentally
        s = re.sub(r"\[\s*\]", "", s).strip()
        lines.append(s)
    return "\n".join(lines).strip()


def audit_cinema_project(proj):
    """Run comprehensive 12-category Director Scene Audit & Script Validation on a Cinema V2 project dict.

    Returns:
      {
        "summary": {"critical": int, "warning": int, "suggestion": int, "score": int, "passed": bool},
        "checks": [{"name": str, "status": "pass"|"warn"|"fail"|"info", "detail": str}, ...],
        "issues": [{"severity": "critical"|"warning"|"suggestion", "category": str, "scene_idx": int|None, "message": str, "fix_hint": str}, ...],
        "cleaned_scenes": [str, ...],
      }
    """
    issues = []

    def add(severity, category, message, fix_hint="", scene_idx=None):
        issues.append({
            "severity": severity,
            "category": category,
            "scene_idx": scene_idx,
            "message": message,
            "fix_hint": fix_hint,
        })

    cast = proj.get("cast") or []
    scenes = proj.get("scenes") or []
    aspect = proj.get("aspect") or "16:9"
    pid = proj.get("id") or ""
    cinema_cam = bool(proj.get("cinema_cam", True))

    vec_ids = set(list_movie_characters())
    char_ids = set(list_characters())
    known_voices = {v["id"]: v for v in all_voices()}
    tag_map = load_tag_map()
    valid_sfx = set(sfx.CLIP_FILES.keys())
    valid_bg_ids = {b["id"] for b in CS.list_cinema_backgrounds()}

    # 1-3. Cast, Character Assets & Consistency
    if len(cast) < 2 or len(cast) > 4:
        add("critical", "character_consistency", f"Cast must have 2 to 4 characters (found {len(cast)}).", "Select 2-4 characters in Step 2.")

    cutout_chars = []
    seen_cast = set()
    for c in cast:
        cid = c.get("char", "")
        if not cid:
            continue
        if cid in seen_cast:
            add("critical", "character_consistency", f"Duplicate cast character '{cid}'.", "Pick distinct characters.")
        seen_cast.add(cid)

        if cid in vec_ids:
            load_movie_character(cid)
        elif cid in char_ids:
            ch = Character(cid)
            if not ch.names():
                add("critical", "character_visibility", f"Character '{cid}' has no expression image sprites in characters/{cid}/.", "Add valid sprite PNGs.")
            cutout_chars.append(ch.name)
        else:
            add("critical", "character_visibility", f"Missing character asset '{cid}'.", "Choose an existing vector or sprite character.")

        vid = c.get("voice", "")
        if c.get("voice_mode") != "recorded" and vid not in known_voices:
            add("warning", "audio_sync", f"Character '{cid}' uses unrecognized voice '{vid}'.", "Select a valid Kokoro, Piper, or VoxCPM voice.")

    if cutout_chars:
        add(
            "suggestion",
            "character_movement",
            f"Legacy cutout character(s) {', '.join(cutout_chars)} use head/torso sprites only (no separable vector arm/leg animation).",
            "For running, driving, sleeping, or full-body hand gestures, pick Vikram, Meera, Kabir, or Chintu.",
        )

    if len(cast) >= 3 and aspect == "9:16":
        add(
            "warning",
            "character_positioning",
            f"{len(cast)} characters placed in vertical 9:16 frame may crowd close together.",
            "Switch Aspect to 16:9 Widescreen or use Cutaway layout on crowded scenes.",
        )

    # Recordings lookup if project saved
    recs = list_recordings(pid) if pid else {}
    aliases = _build_aliases(cast)[1] if 2 <= len(cast) <= 4 else {}

    if not scenes:
        add("critical", "scene_structure", "Project has no scenes.", "Click Add Scene or Auto-build from an AI script.")

    total_turns = 0
    total_est_dur = 0.0
    transitions_used = set()
    cleaned_scenes = []

    for s_idx, sc in enumerate(scenes):
        sname = sc.get("name") or f"Scene {s_idx + 1}"
        loc = sc.get("location") or "city_street"
        mot = sc.get("motion") or "static"
        veh = sc.get("vehicle") or "none"
        tr = sc.get("transition") or "crossfade"
        transitions_used.add(tr)
        script = sc.get("script") or ""
        cleaned_scenes.append(clean_cinema_script(script))

        # 1. Background suitability & existence
        if loc.startswith("custom:"):
            if not CS.resolve_custom_bg_path(loc):
                add("critical", "background", f"{sname}: Custom background '{loc}' image file is missing from backgrounds/.", "Re-upload the custom image or switch location.", s_idx)
        elif loc not in valid_bg_ids:
            add("warning", "background", f"{sname}: Unknown location '{loc}' falls back to city_street.", "Select a valid background from the dropdown.", s_idx)

        meta = CS.CINEMA_SCENES.get(loc, {})
        if meta.get("indoors") and veh not in ("none", "train_cabin"):
            add("warning", "background", f"{sname}: Outdoor vehicle '{veh}' placed inside indoor location '{loc}'.", "Change location to highway_drive / city_street or set Vehicle to none.", s_idx)
        if loc in ("highway_drive", "highway_night") and mot == "static":
            add("warning", "background", f"{sname}: Location '{loc}' has motion='static' — highway background will stay frozen.", "Set Motion to drive_right or drive_left.", s_idx)

        # Script validation line by line
        raw_lines = [ln.strip() for ln in script.splitlines() if ln.strip()]
        if not raw_lines:
            add("critical", "dialogue_mapping", f"{sname}: Scene has zero dialogue lines.", "Add spoken dialogue or remove the empty scene.", s_idx)
            continue

        # Syntax check for unclosed brackets & unknown cues/expressions/speakers
        scene_cams = []
        scene_exprs = []
        hidden_actors = set()
        for l_no, ln in enumerate(raw_lines, start=1):
            if ln.count("[") != ln.count("]"):
                add("warning", "script_syntax", f"{sname} line {l_no}: Unmatched '[' or ']' bracket.", "Close every tag bracket properly.", s_idx)

            m_spk = _PREFIX_RE.match(ln)
            body = ln
            if m_spk:
                raw_spk = m_spk.group(1).strip()
                if _norm(raw_spk) not in aliases:
                    add("warning", "dialogue_mapping", f"{sname} line {l_no}: Speaker '{raw_spk}' is not in your selected cast.", f"Rename to match selected cast or add '{raw_spk}' to cast.", s_idx)
                body = m_spk.group(2).strip()
                if not body or not re.sub(r"\[[^\]]*\]", "", body).strip():
                    add("warning", "dialogue_mapping", f"{sname} line {l_no}: Speaker '{raw_spk}' has no spoken words.", "Add spoken text after the speaker name.", s_idx)

            for m_cue in _RAW_CUE_RE.finditer(ln):
                ck, cv = m_cue.group(1).lower(), m_cue.group(2).strip().lower().replace("-", "_")
                if ck == "cam":
                    if cv not in _VALID_CAMS:
                        add("warning", "camera_composition", f"{sname} line {l_no}: Invalid camera cue '[cam: {cv}]'.", f"Use one of: {', '.join(sorted(_VALID_CAMS))}.", s_idx)
                    else:
                        scene_cams.append(cv)
                elif ck in ("action", "gesture"):
                    if cv not in CINEMA_ACTIONS:
                        add("warning", "character_movement", f"{sname} line {l_no}: Unsupported action '[action: {cv}]'.", f"Supported actions: {', '.join(CINEMA_ACTIONS)}.", s_idx)
                    elif cv == "sleep" and veh not in ("none", "train_cabin"):
                        add("warning", "character_movement", f"{sname} line {l_no}: 'sleep' pose inside moving vehicle '{veh}' clips character bounds.", "Use sit_talk or drive inside vehicles.", s_idx)
                elif ck == "angle" and cv not in CINEMA_ANGLES:
                    add("warning", "character_consistency", f"{sname} line {l_no}: Invalid angle '[angle: {cv}]'.", f"Supported angles: {', '.join(CINEMA_ANGLES)}.", s_idx)
                elif ck == "facing" and cv not in _VALID_FACINGS:
                    add("warning", "character_positioning", f"{sname} line {l_no}: Invalid facing '[facing: {cv}]'.", "Use left, right, or front.", s_idx)
                elif ck == "sfx" and cv not in valid_sfx:
                    add("warning", "audio_sync", f"{sname} line {l_no}: Unknown SFX '[sfx: {cv}]' will be ignored.", f"Valid SFX: {', '.join(sorted(valid_sfx))}.", s_idx)
                elif ck == "fx":
                    bad_fx = [p.strip() for p in cv.split(",") if p.strip() and p.strip() not in CS.AMBIENT_FX]
                    if bad_fx:
                        add("warning", "background", f"{sname} line {l_no}: Unknown living FX '[fx: {cv}]'.", f"Supported FX: {', '.join(CS.AMBIENT_FX)}.", s_idx)
                elif ck in ("enter", "exit"):
                    if cv not in ("left", "right"):
                        add("warning", "character_positioning", f"{sname} line {l_no}: Invalid motion direction '[{ck}: {cv}]'.", "Use left or right.", s_idx)
                    elif ck == "exit" and m_spk:
                        hidden_actors.add(_norm(m_spk.group(1)))

            for m_tag in TAG_RE.finditer(ln):
                inner = m_tag.group(1).strip().lower()
                if ":" in inner or "pause" in inner:
                    continue
                if not any(k in inner for k in tag_map):
                    add("warning", "expression_selection", f"{sname} line {l_no}: Unrecognized expression tag '[{m_tag.group(1)}]' falls back to punctuation.", "Use valid tag from tag_map.json (e.g. deadpan, smug, shock, angry, laugh, confused).", s_idx)

        # Parse actual chunks using Cinema parser if cast valid
        if 2 <= len(cast) <= 4:
            try:
                chunks, turns = parse_cinema_dialogue(script, cast, tag_map, max_chars=int(proj.get("max_chars", 52)))
                total_turns += len(turns)
                est_scene_s = 0.0
                for ci, ch in enumerate(chunks):
                    txt = ch.get("text", "")
                    words = len(txt.split())
                    est_scene_s += max(0.8, words * 0.42)
                    if len(txt) > 130:
                        add("warning", "captions", f"{sname}: Caption chunk exceeds 130 chars ({len(txt)}) and may wrap too tall.", "Split long sentence with punctuation or [pause].", s_idx)
                    scene_exprs.append(ch.get("expr"))
                total_est_dur += est_scene_s

                if len(turns) >= 4 and len(set(scene_exprs)) <= 1:
                    add("suggestion", "expression_selection", f"{sname}: Every line uses the same expression ('{scene_exprs[0]}').", "Vary delivery tags ([smug], [shock], [thinking], [laugh]) for livelier comedy.", s_idx)

                if len(turns) >= 4 and len(set(scene_cams)) == 0 and not cinema_cam:
                    add("warning", "camera_composition", f"{sname}: Auto Cinema Camera is disabled and no [cam:] cues were specified.", "Enable Cinema Dynamic Camera or add [cam: wide/medium/closeup/reaction] cues.", s_idx)

                # Check recorded line presence when cast uses voice_mode == "recorded"
                for c in cast:
                    if c.get("voice_mode") == "recorded":
                        missing_turns = [
                            ti + 1 for ti, (spk, _b) in enumerate(turns)
                            if spk == c["char"]
                            and (sc.get("voice_overrides") or {}).get(str(ti)) != "auto"
                            and f"s{s_idx}_t{ti}" not in recs
                        ]
                        if missing_turns:
                            add("warning", "audio_sync", f"{sname}: Recorded voice mode chosen for '{c['char']}', missing mic clips on turn(s) {missing_turns[:4]} (will auto-fallback to TTS).", "Record those lines in the inline Voice Studio or switch turn to Auto TTS.", s_idx)
            except Exception as e:
                add("critical", "dialogue_mapping", f"{sname}: Script failed to parse ({e}).", "Check Speaker: dialogue syntax.", s_idx)

    if len(scenes) >= 3 and len(transitions_used) == 1:
        add("suggestion", "transitions", f"All {len(scenes)} scenes use identical transition '{next(iter(transitions_used))}'.", "Mix crossfade, whip_pan, and fade_black for stronger scene rhythm.")

    if total_turns and total_est_dur < 6.0:
        add("suggestion", "scene_duration", f"Estimated total dialogue duration is very short (~{total_est_dur:.1f}s).", "Consider adding setup/punchline exchanges.")

    # 13-15: Content & Virality Audit Checks (Virality, Viral-Hook-Writer, Humanizer, On-Screen-Text)
    if scenes:
        first_script = (scenes[0].get("script") or "").strip()
        first_lines = [ln.strip() for ln in first_script.splitlines() if ln.strip()]
        if first_lines:
            l0_clean = re.sub(r"\[[^\]]*\]", "", _PREFIX_RE.sub(r"\2", first_lines[0])).strip()
            l0_low = l0_clean.lower()
            w_cnt = len(l0_clean.split())
            if any(op in l0_low for op in _FILLER_OPENERS):
                add("warning", "hook_virality", "Scene 1 line 1 opens with a generic greeting ('Hi guys' / filler). Viewers decide in 0-3s.", "Open straight into conflict, a bold claim, or a visual surprise on Frame 0.", 0)
            elif w_cnt > 14:
                add("suggestion", "hook_virality", f"Opening hook has {w_cnt} words; hooks under 12 spoken words punch harder in the first 3 seconds.", "Tighten Scene 1 line 1 so the payoff lands within 1.5s.", 0)

        all_clean_spoken = []
        long_chunks = 0
        ai_hits = []
        for s_i, sc in enumerate(scenes):
            for ln in (sc.get("script") or "").splitlines():
                txt = re.sub(r"\[[^\]]*\]", "", _PREFIX_RE.sub(r"\2", ln)).strip()
                if not txt:
                    continue
                all_clean_spoken.append(txt)
                if len(txt.split()) > 14:
                    long_chunks += 1
                m_ai = _AI_TELL_RE.search(txt)
                if m_ai:
                    ai_hits.append(f"S{s_i + 1}: '{m_ai.group(0).strip()}'")
        if ai_hits:
            add("suggestion", "humanizer_voice", f"Detected generic AI writing tells ({', '.join(ai_hits[:2])}).", "Rewrite in punchy, natural spoken comedy without staged openers or Not-X-but-Y phrasing.")
        if long_chunks > 2:
            add("suggestion", "mute_readability", f"{long_chunks} dialogue lines exceed ~14 words; shorter punchy lines read faster for mute viewers.", "Split long speeches into snappy 7-12 word exchanges.")
        if not (proj.get("end_text") or "").strip():
            add("suggestion", "mute_readability", "End CTA / subscribe card (`end_text`) is empty.", "Add a crisp CTA such as 'Comment WORD or Follow @micd.own for Part 2!'.")

    crit_n = sum(1 for x in issues if x["severity"] == "critical")
    warn_n = sum(1 for x in issues if x["severity"] == "warning")
    sug_n = sum(1 for x in issues if x["severity"] == "suggestion")
    score = max(0, min(100, 100 - crit_n * 30 - warn_n * 8 - sug_n * 2))

    # Build explicit 12-item verification ledger based on actually inspected categories
    by_cat = {}
    for it in issues:
        cur = by_cat.get(it["category"])
        rank = {"critical": 3, "warning": 2, "suggestion": 1}
        if not cur or rank[it["severity"]] > rank[cur["severity"]]:
            by_cat[it["category"]] = it

    def _chk(label, cats):
        worst = None
        for cat in cats:
            it = by_cat.get(cat)
            if it and (worst is None or (it["severity"] == "critical") or (it["severity"] == "warning" and worst["severity"] == "suggestion")):
                worst = it
        if not worst:
            return {"name": label, "status": "pass", "detail": "Verified clean"}
        st = "fail" if worst["severity"] == "critical" else ("warn" if worst["severity"] == "warning" else "info")
        return {"name": label, "status": st, "detail": worst["message"]}

    checks = [
        _chk("1. Background suitability & files", ["background"]),
        _chk("2. Character visibility & assets", ["character_visibility"]),
        _chk("3. Character consistency", ["character_consistency"]),
        _chk("4. Character positioning & framing", ["character_positioning"]),
        _chk("5. Expression selection", ["expression_selection"]),
        _chk("6. Dialogue & speaker mapping", ["dialogue_mapping", "script_syntax"]),
        _chk("7. Lip-sync timing & voice mode", ["audio_sync"]),
        _chk("8. Caption alignment & length", ["captions"]),
        _chk("9. Shot & camera composition", ["camera_composition"]),
        _chk("10. Scene duration & pacing", ["scene_duration", "scene_structure"]),
        _chk("11. Transition variety", ["transitions"]),
        _chk("12. Movement & vector actions", ["character_movement"]),
        _chk("13. First-3s Hook & retention", ["hook_virality"]),
        _chk("14. Humanizer natural dialogue", ["humanizer_voice"]),
        _chk("15. Mute captions & CTA payoff", ["mute_readability"]),
    ]

    return {
        "summary": {
            "critical": crit_n,
            "warning": warn_n,
            "suggestion": sug_n,
            "score": score,
            "passed": crit_n == 0,
            "est_duration_s": round(total_est_dur, 1),
            "turns": total_turns,
        },
        "checks": checks,
        "issues": issues,
        "cleaned_scenes": cleaned_scenes,
    }
