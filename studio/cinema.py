"""Cinema V2 projects, inline mic recordings, hybrid TTS+recording synthesis & cached rendering."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import wave
import numpy as np

from . import align as AL
from . import audio as A
from . import tts
from .character import Character
from .cinema_parse import parse_cinema_dialogue
from .cinema_render import render_cinema_video
from .config import CINEMA_CACHE_DIR, CINEMA_PROJECT_DIR, load_tag_map
from .expressions import NAMES as EXPR_NAMES
from .vector_char import list_movie_characters, load_movie_character

_RATE = 24000


def _slug(name):
    return re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_-") or "cinema_movie"


def list_cinema_projects():
    if not os.path.isdir(CINEMA_PROJECT_DIR):
        return []
    out = []
    for fn in sorted(os.listdir(CINEMA_PROJECT_DIR)):
        if not fn.endswith(".json"):
            continue
        pid = fn[:-5]
        p = os.path.join(CINEMA_PROJECT_DIR, fn)
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            out.append({
                "id": pid,
                "title": data.get("title", pid),
                "scenes": len(data.get("scenes", [])),
                "mtime": os.path.getmtime(p),
            })
        except Exception:
            continue
    return sorted(out, key=lambda x: -x["mtime"])


def save_cinema_project(proj):
    os.makedirs(CINEMA_PROJECT_DIR, exist_ok=True)
    pid = _slug(proj.get("id") or proj.get("title") or "untitled_cinema")
    payload = dict(proj)
    payload["id"] = pid
    with open(os.path.join(CINEMA_PROJECT_DIR, pid + ".json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return payload


def load_cinema_project(pid):
    path = os.path.join(CINEMA_PROJECT_DIR, _slug(pid) + ".json")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Cinema project '{pid}' not found.")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def recordings_dir(pid):
    return os.path.join(CINEMA_PROJECT_DIR, f"{_slug(pid)}_recordings")


def recording_key(scene_idx, turn_idx):
    return f"s{int(scene_idx)}_t{int(turn_idx)}"


def recording_path(pid, scene_idx, turn_idx):
    return os.path.join(recordings_dir(pid), f"{recording_key(scene_idx, turn_idx)}.wav")


def list_recordings(pid):
    rdir = recordings_dir(pid)
    if not os.path.isdir(rdir):
        return {}
    out = {}
    for fn in sorted(os.listdir(rdir)):
        if not fn.endswith(".wav"):
            continue
        key = fn[:-4]
        p = os.path.join(rdir, fn)
        dur = 0.0
        try:
            with wave.open(p, "rb") as w:
                dur = round(w.getnframes() / float(w.getframerate()), 2)
        except Exception:
            pass
        out[key] = {"key": key, "duration": dur, "mtime": os.path.getmtime(p)}
    return out


def _trim_and_normalize(samples_i16, rate=_RATE):
    """Trim leading/trailing silence safely and normalize RMS to match Kokoro TTS loudness."""
    if not len(samples_i16):
        return samples_i16
    x = samples_i16.astype(np.float32) / 32768.0
    # DC offset removal
    x = x - float(np.mean(x))
    win = max(1, int(0.015 * rate))
    amp = np.abs(x)
    # Trim edges below adaptive noise floor (keep 60ms breathing margin)
    thresh = max(0.012, float(np.max(amp)) * 0.035)
    active = np.where(amp > thresh)[0]
    if len(active):
        pad = int(0.06 * rate)
        i0 = max(0, int(active[0]) - pad)
        i1 = min(len(x), int(active[-1]) + pad)
        x = x[i0:i1]
    # RMS loudness match (-18 dBFS target) + gentle limiter
    rms = float(np.sqrt(np.mean(x * x) + 1e-12))
    if rms > 1e-4:
        gain = min(8.0, 0.125 / rms)
        x = np.tanh(x * gain * 0.92) / math.tanh(0.92)
    return np.clip(x * 32767.0, -32767, 32767).astype(np.int16)


import math


def save_recording(pid, scene_idx, turn_idx, raw_bytes):
    """Convert browser mic audio (WebM/Ogg/WAV) -> trimmed, normalized 24kHz mono WAV."""
    rdir = recordings_dir(pid)
    os.makedirs(rdir, exist_ok=True)
    out_wav = recording_path(pid, scene_idx, turn_idx)
    tmp_in = out_wav + ".upload"
    tmp_raw = out_wav + ".raw.wav"
    with open(tmp_in, "wb") as f:
        f.write(raw_bytes)
    try:
        ff = A.ffmpeg_exe()
        cmd = [ff, "-y", "-v", "error", "-i", tmp_in, "-ac", "1", "-ar", str(_RATE), "-c:a", "pcm_s16le", tmp_raw]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not os.path.isfile(tmp_raw):
            raise RuntimeError(f"Could not decode recorded audio: {res.stderr.strip()}")
        with wave.open(tmp_raw, "rb") as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        clean = _trim_and_normalize(pcm, _RATE)
        if len(clean) < int(0.08 * _RATE):
            raise ValueError("Recording was too short or silent. Check your microphone and speak clearly.")
        with wave.open(out_wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(_RATE)
            w.writeframes(clean.tobytes())
        dur = round(len(clean) / float(_RATE), 2)
        return {"key": recording_key(scene_idx, turn_idx), "duration": dur, "mtime": os.path.getmtime(out_wav)}
    finally:
        for p in (tmp_in, tmp_raw):
            if os.path.exists(p):
                os.remove(p)


def delete_recording(pid, scene_idx, turn_idx):
    p = recording_path(pid, scene_idx, turn_idx)
    if os.path.isfile(p):
        os.remove(p)
        return True
    return False


def _read_wav_mono(path, target_rate=_RATE):
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        if nch > 1:
            pcm = pcm.reshape(-1, nch).mean(axis=1).astype(np.int16)
    return tts.resample_int16(pcm, sr, target_rate)


def synthesize_cinema_scene_audio(pid, scene_idx, chunks, speakers_by_char, cast_cfg, voice_overrides, out_path, progress=None):
    """Build single WAV mixing Auto Kokoro/Piper TTS lines + user's own recorded lines with exact chunk alignment."""
    voice_mode_by_char = {c["char"]: c.get("voice_mode", "auto") for c in cast_cfg}
    overrides = voice_overrides or {}

    def sil(secs):
        return np.zeros(int(round(secs * _RATE)), dtype=np.int16)

    # Group chunks sequentially by turn_idx
    turn_groups = []
    for ci, ch in enumerate(chunks):
        t_id = ch.get("turn_idx", ci)
        if turn_groups and turn_groups[-1][0] == t_id:
            turn_groups[-1][1].append(ch)
        else:
            turn_groups.append((t_id, [ch]))

    pieces = [sil(tts.LEAD_IN)]
    total = len(pieces[0])
    timing = []
    used_sources = []
    total_chunks = max(len(chunks), 1)
    done_chunks = 0

    for g_idx, (t_id, t_chunks) in enumerate(turn_groups):
        spk = t_chunks[0]["speaker"]
        ov = overrides.get(str(t_id))
        want_rec = (ov == "recorded") or (ov != "auto" and voice_mode_by_char.get(spk) == "recorded")
        rec_file = recording_path(pid, scene_idx, t_id) if pid else ""

        if want_rec and rec_file and os.path.isfile(rec_file):
            if progress:
                progress(done_chunks, total_chunks, f"Aligning recording {done_chunks + 1}/{len(chunks)}")
            rec_pcm = _read_wav_mono(rec_file, _RATE)
            t_start = (total / _RATE) if g_idx > 0 else 0.0
            rec_dur = len(rec_pcm) / float(_RATE)
            if len(t_chunks) == 1:
                timing.append([t_start, t_start + rec_dur + tts.GAPS["turn"]])
            else:
                # Align caption chunks inside this recorded turn using natural pauses!
                rec_16k = tts.resample_int16(rec_pcm, _RATE, 16000).astype(np.float32) / 32768.0
                st, en = A.pauses(rec_16k, 16000)
                sub_t = AL.align_pauses(t_chunks, st, en, rec_dur)
                for k_c, (cs, ce) in enumerate(sub_t):
                    end_pad = tts.GAPS["turn"] if k_c == len(sub_t) - 1 else 0.0
                    timing.append([t_start + cs, t_start + ce + end_pad])
            gap = sil(tts.GAPS["turn"])
            pieces += [rec_pcm, gap]
            total += len(rec_pcm) + len(gap)
            used_sources.append(("recorded", round(os.path.getmtime(rec_file), 2)))
            done_chunks += len(t_chunks)
            if progress:
                progress(done_chunks, total_chunks, f"Aligned recording ({done_chunks}/{len(chunks)})")
        else:
            # Synthesize turn via AI TTS (batch same turn when using VoxCPM for consistent speaker & speed)
            rate, speak_fn = speakers_by_char[spk]
            is_vox = getattr(speak_fn, "_is_voxcpm", False)
            if is_vox and len(t_chunks) > 1:
                if progress:
                    progress(done_chunks, total_chunks, f"Generating turn {done_chunks + 1}-{done_chunks + len(t_chunks)}/{len(chunks)} ({spk})")
                joined = " ".join(tts._spoken(c["text"]) for c in t_chunks if tts._spoken(c["text"])).strip()
                emo = next((c.get("expr") for c in t_chunks if c.get("expr")), None)
                t_start = (total / _RATE) if g_idx > 0 else 0.0
                said = tts.resample_int16(tts._trim(speak_fn(joined, emotion=emo), rate), rate, _RATE) if joined else sil(0)
                if not len(said):
                    said = sil(tts.SILENT_LINE)
                turn_dur = len(said) / float(_RATE)
                rec_16k = tts.resample_int16(said, _RATE, 16000).astype(np.float32) / 32768.0
                st, en = A.pauses(rec_16k, 16000)
                sub_t = AL.align_pauses(t_chunks, st, en, turn_dur)
                for k_c, (cs, ce) in enumerate(sub_t):
                    end_pad = tts.GAPS["turn"] if k_c == len(sub_t) - 1 else 0.0
                    timing.append([t_start + cs, t_start + ce + end_pad])
                gap = sil(tts.GAPS["turn"])
                pieces += [said, gap]
                total += len(said) + len(gap)
                done_chunks += len(t_chunks)
                if progress:
                    progress(done_chunks, total_chunks, f"Generated audio {done_chunks}/{len(chunks)} ({spk})")
            else:
                for ci, chunk in enumerate(t_chunks):
                    if progress:
                        progress(done_chunks, total_chunks, f"Generating audio {done_chunks + 1}/{len(chunks)} ({spk})")
                    t_start = (total / _RATE) if (g_idx > 0 or ci > 0) else 0.0
                    spoken = tts._spoken(chunk["text"])
                    if spoken:
                        raw_said = speak_fn(spoken, emotion=chunk.get("expr")) if is_vox else speak_fn(spoken)
                        said = tts.resample_int16(tts._trim(raw_said, rate), rate, _RATE)
                    else:
                        said = sil(0)
                    if not len(said):
                        said = sil(tts.SILENT_LINE)
                    g_sec = tts.GAPS["turn"] if (ci == len(t_chunks) - 1) else tts._gap_after(chunk)
                    gap = sil(g_sec)
                    pieces += [said, gap]
                    total += len(said) + len(gap)
                    timing.append([t_start, total / _RATE])
                    done_chunks += 1
                    if progress:
                        progress(done_chunks, total_chunks, f"Generated audio {done_chunks}/{len(chunks)} ({spk})")
            used_sources.append(("auto", 0.0))

    duration = total / float(_RATE)
    # Close last chunk end cleanly onto final duration
    if timing:
        timing[-1][1] = duration

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_RATE)
        w.writeframes(np.concatenate(pieces).astype("<i2").tobytes())
    return timing, duration, used_sources


def _scene_hash(scene_dict, chunks, timing, sources, opts):
    blob = json.dumps(
        {"scene": scene_dict, "chunks": chunks, "timing": timing, "sources": sources, "opts": opts},
        sort_keys=True, ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:20]


def render_cinema_movie(project, out_path, *, draft=False, workers=None, progress=None, cache_dir=CINEMA_CACHE_DIR):
    """Synthesize hybrid TTS+recordings & render a full multi-scene Cinema V2 movie with scene cache."""
    prog = progress or (lambda f, m="": None)
    scenes = [s for s in project.get("scenes", []) if (s.get("script") or "").strip()]
    if not scenes:
        raise ValueError("Add at least one scene with dialogue before rendering.")
    cast_cfg = project.get("cast", [])
    if len(cast_cfg) < 2 or len(cast_cfg) > 4:
        raise ValueError("Pick between 2 and 4 characters in the Cinema cast.")

    pid = project.get("id") or _slug(project.get("title") or "untitled_cinema")
    tag_map = load_tag_map()
    vec_ids = set(list_movie_characters())
    speakers_by_char = {}
    cast_enriched = []
    for c in cast_cfg:
        cid = c["char"]
        is_vec = bool(c.get("vector")) or cid in vec_ids
        speakers_by_char[cid] = tts.speaker(c["voice"], c.get("speed", "normal"))
        if is_vec:
            vs = load_movie_character(cid)
            cast_enriched.append({"char": cid, "name": vs["name"], "expressions": list(EXPR_NAMES), "vector": True, "color": c.get("color")})
        else:
            ch = Character(cid)
            cast_enriched.append({"char": cid, "name": ch.name, "expressions": ch.names(), "vector": False, "color": c.get("color")})

    aspect = project.get("aspect", "16:9")
    quality = "draft" if draft else ("draft" if project.get("quality") == "draft" else "hd")
    fps = 24 if draft else int(project.get("fps", 30))
    subtitle_style = project.get("subtitle_style", "cinema")
    cinema_cam = bool(project.get("cinema_cam", True))
    face_each_other = bool(project.get("face_each_other", True))
    auto_sfx = bool(project.get("auto_sfx", True))
    wm_on = bool(project.get("watermark_on", True))
    wm_name = project.get("watermark_name", "Mic Down")
    wm_handle = project.get("watermark_handle", "@micd.own")
    wm_pos = project.get("watermark_pos", "top-right")
    wm_op = float(project.get("watermark_opacity", 0.78))

    movie_opts = {
        "cast": [{"char": c["char"], "voice": c["voice"], "speed": c.get("speed", "normal"), "voice_mode": c.get("voice_mode", "auto")} for c in cast_cfg],
        "aspect": aspect, "quality": quality, "fps": fps,
        "subtitle_style": subtitle_style, "cinema_cam": cinema_cam, "face_each_other": face_each_other,
        "auto_sfx": auto_sfx,
        "wm": (wm_on, wm_name, wm_handle, wm_pos, wm_op),
    }

    os.makedirs(cache_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="cinema_mv_")
    scene_mp4s = []
    try:
        n_scenes = len(scenes)
        for idx, sc in enumerate(scenes):
            label = sc.get("name") or f"Scene {idx + 1}"
            base_f = idx / n_scenes
            span_f = 0.92 / n_scenes
            prog(base_f + 0.01, f"{label}: Building voices & recordings ({idx + 1}/{n_scenes})")

            chunks, _turns = parse_cinema_dialogue(sc["script"], cast_enriched, tag_map, max_chars=int(project.get("max_chars", 52)))
            location = sc.get("location") or "city_street"
            world_motion = sc.get("motion") or "static"
            vehicle = sc.get("vehicle") or "none"
            weather = sc.get("weather") or "clear"
            fx_mode = sc.get("fx") or "auto"
            bg_speed = float(sc.get("bg_speed", 1.0))
            bgm = sc.get("bgm") or "none"

            def _cin_audio_prog(done, total_c, msg=""):
                prog(base_f + (0.01 + 0.14 * (done / max(total_c, 1))) * span_f, f"{label}: {msg}")

            wav_path = os.path.join(tmp, f"cscene_{idx:03d}.wav")
            timing, _dur, used_src = synthesize_cinema_scene_audio(
                pid, idx, chunks, speakers_by_char, cast_cfg, sc.get("voice_overrides") or {}, wav_path,
                progress=_cin_audio_prog,
            )

            key = _scene_hash(
                {
                    "location": location, "motion": world_motion, "vehicle": vehicle,
                    "weather": weather, "fx": fx_mode, "bg_speed": bg_speed, "bgm": bgm,
                    "layout": sc.get("layout", "stage"),
                    "transition": sc.get("transition", "crossfade"),
                    "is_first_scene": idx == 0,
                    "bgm_volume": sc.get("bgm_volume", 0.22),
                    "sfx_volume": sc.get("sfx_volume", 0.45),
                },
                chunks, [[round(s, 3), round(e, 3)] for s, e in timing], used_src, movie_opts,
            )
            cached_mp4 = os.path.join(cache_dir, f"{key}.mp4")
            if os.path.isfile(cached_mp4) and os.path.getsize(cached_mp4) > 10_000:
                prog(base_f + span_f, f"{label}: Loaded from cache")
                scene_mp4s.append(cached_mp4)
                continue

            tail = 1.6 if idx == n_scenes - 1 else 0.28
            end_text = (project.get("end_text") or "") if idx == n_scenes - 1 else ""

            def _sc_prog(frac, msg=""):
                prog(base_f + frac * span_f, f"{label}: {msg}")

            render_cinema_video(
                wav_path, chunks, timing, cached_mp4,
                cast=cast_enriched, scene=location, world_motion=world_motion,
                vehicle=vehicle, weather=weather, fx=fx_mode, bg_speed=bg_speed,
                layout=sc.get("layout") or "stage", bgm=bgm,
                bgm_volume=float(sc.get("bgm_volume", 0.22)),
                sfx_volume=float(sc.get("sfx_volume", 0.45)),
                aspect=aspect, quality=quality, fps=fps, subtitle_style=subtitle_style,
                cinema_cam=cinema_cam, face_each_other=face_each_other,
                tail=tail, end_text=end_text,
                watermark_on=wm_on, watermark_name=wm_name, watermark_handle=wm_handle,
                watermark_pos=wm_pos, watermark_opacity=wm_op,
                auto_sfx=auto_sfx,
                scene_transition=sc.get("transition") or "crossfade",
                is_first_scene=(idx == 0),
                workers=workers, progress=_sc_prog,
            )
            scene_mp4s.append(cached_mp4)

        prog(0.95, "Stitching Cinema scenes")
        ff = A.ffmpeg_exe()
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        if len(scene_mp4s) == 1:
            shutil.copyfile(scene_mp4s[0], out_path)
        else:
            lst = os.path.join(tmp, "concat.txt")
            with open(lst, "w", encoding="utf-8") as f:
                for p in scene_mp4s:
                    f.write("file '" + p.replace("\\", "/") + "'\n")
            part = out_path + ".part.mp4"
            cmd = [ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                   "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", part]
            if subprocess.run(cmd).returncode != 0:
                raise RuntimeError("ffmpeg failed while stitching Cinema scenes.")
            os.replace(part, out_path)
        prog(1.0, "Done")
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def replace_opening_hook(script_text, new_hook):
    """Replace only the first spoken dialogue line in `script_text`, preserving scene metadata & tags."""
    hook = (new_hook or "").strip()
    if not hook:
        raise ValueError("Enter a non-empty Hook B line.")
    meta_prefixes = ("LOCATION:", "MOTION:", "VEHICLE:", "WEATHER:", "BG_SPEED:", "BG_PROMPT:", "TRANSITION:", "BGM:", "LAYOUT:", "===")
    lines = (script_text or "").splitlines()
    for idx, raw in enumerate(lines):
        s = raw.strip()
        if not s or any(s.upper().startswith(p) for p in meta_prefixes):
            continue
        # Found first spoken line: preserve "Speaker: " and optional leading [tags] if hook omits them
        m = re.match(r"^([^:\n]{1,36}):\s*(.*)$", s)
        if m and ":" not in hook.split("]")[0]:
            spk = m.group(1).strip()
            existing_tags = " ".join(re.findall(r"\[[^\]]+\]", m.group(2)))
            clean_h = hook if hook.startswith("[") or not existing_tags else f"{existing_tags} {hook}"
            lines[idx] = f"{spk}: {clean_h}"
        else:
            lines[idx] = hook
        return "\n".join(lines)
    raise ValueError("Scene 1 has no spoken dialogue line to replace.")


def generate_cover_thumbnail(mp4_path, title_text, out_jpg, hook_line=""):
    """Extract an active hero frame from `mp4_path` and stamp a high-contrast grid cover banner."""
    import cv2
    from PIL import Image
    from . import captions as C

    cap = cv2.VideoCapture(mp4_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
    pick_fi = min(max(0, n_frames - 1), max(0, int(round(min(0.45, (n_frames / max(fps, 1.0)) * 0.25) * fps))))
    cap.set(cv2.CAP_PROP_POS_FRAMES, pick_fi)
    ok, frame = cap.read()
    if not ok:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise RuntimeError("Could not read video frame for cover thumbnail.")

    h, w = frame.shape[:2]
    label = (hook_line or "").strip()
    label = re.sub(r"^[^:\n]{1,36}:\s*", "", label)
    label = re.sub(r"\[[^\]]+\]", "", label).strip()
    cover_text = label if (label and len(label) <= 58) else (title_text or "Standup Studio")
    eyebrow = title_text if (label and label != cover_text) else "MIC DOWN · @micd.own"

    tmp = tempfile.mkdtemp(prefix="cover_")
    try:
        badge_png = os.path.join(tmp, "badge.png")
        C.render_cover_badge(badge_png, cover_text, eyebrow=eyebrow)
        badge = np.array(Image.open(badge_png).convert("RGBA"))
        max_w = int(w * (0.86 if h >= w else 0.62))
        if badge.shape[1] > max_w:
            sc = max_w / float(badge.shape[1])
            badge = cv2.resize(badge, (max(1, int(badge.shape[1] * sc)), max(1, int(badge.shape[0] * sc))), interpolation=cv2.INTER_AREA)
        bh, bw = badge.shape[:2]
        x0 = max(0, (w - bw) // 2)
        y0 = int(h * (0.14 if h >= w else 0.08))
        y1 = min(h, y0 + bh)
        x1 = min(w, x0 + bw)
        if y1 > y0 and x1 > x0:
            src = badge[:y1 - y0, :x1 - x0]
            al = src[:, :, 3:4].astype(np.float32) / 255.0
            roi = frame[y0:y1, x0:x1].astype(np.float32)
            rgb = src[:, :, :3][:, :, ::-1].astype(np.float32)
            frame[y0:y1, x0:x1] = np.clip(roi * (1.0 - al) + rgb * al, 0, 255).astype(np.uint8)
        os.makedirs(os.path.dirname(os.path.abspath(out_jpg)), exist_ok=True)
        cv2.imwrite(out_jpg, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 93])
        return out_jpg
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
