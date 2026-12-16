"""Read a script aloud with a local Piper, Kokoro-82M, or VoxCPM voice."""
import atexit, hashlib, os, re, shutil, tempfile, urllib.request, wave
import json
from pathlib import Path

import numpy as np

from .config import TTS_CACHE_DIR as _DEFAULT_TTS_CACHE_DIR, VOICE_DIR
from . import voxcpm_bridge as VOXCPM

TTS_CACHE_DIR = _DEFAULT_TTS_CACHE_DIR
_TTS_CACHE_MAX_FILES = 1500
_CACHE_STATS = {"hits": 0, "misses": 0}

_TEMP_ANCHOR_FILES: list[str] = []


def _cleanup_anchors():
    for p in _TEMP_ANCHOR_FILES:
        if p and os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass


atexit.register(_cleanup_anchors)
_TAG_RE = re.compile(r"\[([^\]]+)\]")

# Pratham and Priyamvada are CC BY-NC-SA 4.0. Rohan's licence is IIT Madras's own; see README.
# Kokoro-82M voices are Apache 2.0.
VOICES = [
    {"id": "hi_IN-rohan-medium", "name": "Rohan", "note": "Hindi male · Piper", "engine": "piper", "lang": "hi"},
    {"id": "hi_IN-pratham-medium", "name": "Pratham", "note": "Hindi male · Piper, non-commercial", "engine": "piper", "lang": "hi"},
    {"id": "hi_IN-priyamvada-medium", "name": "Priyamvada", "note": "Hindi female · Piper, non-commercial", "engine": "piper", "lang": "hi"},
    {"id": "kokoro:hm_omega", "name": "Kokoro Om", "note": "Hindi male · Kokoro 82M", "engine": "kokoro", "voice": "hm_omega", "lang": "hi"},
    {"id": "kokoro:hm_psi", "name": "Kokoro Rishi", "note": "Hindi male · Kokoro 82M", "engine": "kokoro", "voice": "hm_psi", "lang": "hi"},
    {"id": "kokoro:hf_alpha", "name": "Kokoro Ananya", "note": "Hindi female · Kokoro 82M", "engine": "kokoro", "voice": "hf_alpha", "lang": "hi"},
    {"id": "kokoro:hf_beta", "name": "Kokoro Kavya", "note": "Hindi female · Kokoro 82M", "engine": "kokoro", "voice": "hf_beta", "lang": "hi"},
    {"id": "kokoro:am_adam", "name": "Kokoro Adam", "note": "English US male · Kokoro 82M", "engine": "kokoro", "voice": "am_adam", "lang": "en-us"},
    {"id": "kokoro:am_michael", "name": "Kokoro Michael", "note": "English US male · Kokoro 82M", "engine": "kokoro", "voice": "am_michael", "lang": "en-us"},
    {"id": "kokoro:am_puck", "name": "Kokoro Puck", "note": "English US male · Kokoro 82M", "engine": "kokoro", "voice": "am_puck", "lang": "en-us"},
    {"id": "kokoro:af_heart", "name": "Kokoro Heart", "note": "English US female · Kokoro 82M", "engine": "kokoro", "voice": "af_heart", "lang": "en-us"},
    {"id": "kokoro:af_bella", "name": "Kokoro Bella", "note": "English US female · Kokoro 82M", "engine": "kokoro", "voice": "af_bella", "lang": "en-us"},
    {"id": "kokoro:bm_george", "name": "Kokoro George", "note": "English UK male · Kokoro 82M", "engine": "kokoro", "voice": "bm_george", "lang": "en-gb"},
    {"id": "kokoro:bf_emma", "name": "Kokoro Emma", "note": "English UK female · Kokoro 82M", "engine": "kokoro", "voice": "bf_emma", "lang": "en-gb"},
]
_VOICE_MAP = {v["id"]: v for v in VOICES}


def all_voices():
    """Return built-in Piper/Kokoro voices plus local VoxCPM presets and custom cloned voices."""
    return list(VOICES) + VOXCPM.list_voxcpm_voices()


def _find_voice(voice_id):
    if voice_id in _VOICE_MAP:
        return _VOICE_MAP[voice_id]
    for v in VOXCPM.list_voxcpm_voices():
        if v["id"] == voice_id:
            return v
    return None
SPEEDS = {"slow": 1.15, "normal": 1.0, "fast": 0.87}     # multiplies the length of every sound
_KOKORO_ASSETS = {
    "kokoro-v1.0.int8.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}
_KOKORO_SR = 24000

LEAD_IN = 0.04
GAPS = {"pause": 0.55, "para": 0.40, "turn": 0.18}
ENDINGS = ((("...", "…"), 0.38), ((".", "!", "?", "।"), 0.22), (("—",), 0.16), ((",", ";", ":"), 0.08))
SILENT_LINE = 0.30

_loaded = {}
_kokoro = None


def _model(voice_id):
    return os.path.join(VOICE_DIR, voice_id + ".onnx")


def _kokoro_dir():
    return os.path.join(VOICE_DIR, "kokoro")


def _kokoro_model_path():
    kdir = _kokoro_dir()
    for name in ("kokoro-v1.0.onnx", "kokoro-v1.0.int8.onnx"):
        p = os.path.join(kdir, name)
        if os.path.exists(p):
            return p
    return os.path.join(kdir, "kokoro-v1.0.int8.onnx")


def _kokoro_voices_path():
    return os.path.join(_kokoro_dir(), "voices-v1.0.bin")


def voice_lang(voice_id):
    return (_find_voice(voice_id) or {}).get("lang", "hi")


def is_ready(voice_id):
    meta = _find_voice(voice_id)
    if meta and meta.get("engine") == "voxcpm":
        return VOXCPM.is_voxcpm_ready()
    if meta and meta.get("engine") == "kokoro":
        return os.path.exists(_kokoro_model_path()) and os.path.exists(_kokoro_voices_path())
    return os.path.exists(_model(voice_id)) and os.path.exists(_model(voice_id) + ".json")


def _download(voice_id):
    """Fetch into a temporary folder first, so a broken download is never mistaken for a voice."""
    from piper_tts.download_voices import download_voice

    os.makedirs(VOICE_DIR, exist_ok=True)
    tmp = tempfile.mkdtemp(dir=VOICE_DIR)
    try:
        download_voice(voice_id, Path(tmp))
        for name in (voice_id + ".onnx.json", voice_id + ".onnx"):
            os.replace(os.path.join(tmp, name), os.path.join(VOICE_DIR, name))
    except Exception as e:
        raise ValueError(f"Could not download this voice (about 60 MB, needed once). Check the internet. ({e})")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _download_kokoro():
    kdir = _kokoro_dir()
    os.makedirs(kdir, exist_ok=True)
    try:
        for name, url in _KOKORO_ASSETS.items():
            dst = os.path.join(kdir, name)
            if name == "kokoro-v1.0.int8.onnx" and os.path.exists(os.path.join(kdir, "kokoro-v1.0.onnx")):
                continue
            if os.path.exists(dst):
                continue
            part = dst + ".part"
            req = urllib.request.Request(url, headers={"User-Agent": "StandupStudio/1.0"})
            with urllib.request.urlopen(req, timeout=180) as resp, open(part, "wb") as f:
                while True:
                    chunk = resp.read(262144)
                    if not chunk:
                        break
                    f.write(chunk)
            os.replace(part, dst)
    except Exception as e:
        raise ValueError(f"Could not download Kokoro-82M model (~115 MB, needed once). Check the internet. ({e})")


_ref_hash_cache: dict[tuple[str, float, int], str] = {}


def _file_sig(path):
    if not path or not os.path.isfile(path):
        return ""
    try:
        st = os.stat(path)
        meta_k = (path, st.st_mtime, st.st_size)
        if meta_k in _ref_hash_cache:
            return _ref_hash_cache[meta_k]
        with open(path, "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()[:16]
        _ref_hash_cache[meta_k] = h
        return h
    except OSError:
        return ""


def _cache_enabled():
    return os.environ.get("STANDUP_TTS_CACHE", "1") != "0" and bool(TTS_CACHE_DIR)


def _tts_cache_path(engine, voice_id, speed, text, extra=None):
    payload = {
        "v": 1,
        "engine": engine,
        "voice": voice_id,
        "speed": speed,
        "text": text,
        "extra": extra or {},
    }
    key = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
    return os.path.join(TTS_CACHE_DIR, f"{engine}_{key}.wav")


def _cache_read(path, expected_rate):
    if not os.path.isfile(path):
        return None
    try:
        with wave.open(path, "rb") as w:
            if w.getframerate() != expected_rate or w.getnchannels() != 1 or w.getsampwidth() != 2:
                return None
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").copy()
        os.utime(path, None)
        _CACHE_STATS["hits"] += 1
        return pcm
    except Exception:
        return None


def _cache_write(path, rate, samples):
    if samples is None or not len(samples):
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, part = tempfile.mkstemp(prefix="ttsc_", suffix=".wav", dir=os.path.dirname(path))
        os.close(fd)
        with wave.open(part, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(rate))
            w.writeframes(samples.astype("<i2").tobytes())
        os.replace(part, path)
        _CACHE_STATS["misses"] += 1
        _prune_tts_cache()
    except OSError:
        pass


def _prune_tts_cache():
    if not TTS_CACHE_DIR or not os.path.isdir(TTS_CACHE_DIR):
        return
    try:
        files = [
            (os.path.getmtime(os.path.join(TTS_CACHE_DIR, f)), os.path.join(TTS_CACHE_DIR, f))
            for f in os.listdir(TTS_CACHE_DIR)
            if f.endswith(".wav")
        ]
        if len(files) <= _TTS_CACHE_MAX_FILES:
            return
        files.sort()
        for _, p in files[: len(files) - _TTS_CACHE_MAX_FILES]:
            try:
                os.remove(p)
            except OSError:
                pass
    except OSError:
        pass


def _kokoro_speaker(meta, speed):
    global _kokoro
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        raise ValueError("Kokoro TTS is not installed. Run: pip install kokoro-onnx (inside .venv).")
    if not is_ready(meta["id"]):
        _download_kokoro()
    if _kokoro is None:
        _kokoro = Kokoro(_kokoro_model_path(), _kokoro_voices_path())
    k_voice = meta["voice"]
    k_lang = meta["lang"]
    k_speed = round(1.0 / SPEEDS[speed], 3)

    def speak(text):
        if not any(c.isalnum() for c in text):
            return np.zeros(0, dtype=np.int16)
        cpath = _tts_cache_path("kokoro", meta["id"], speed, text) if _cache_enabled() else None
        if cpath:
            cached = _cache_read(cpath, _KOKORO_SR)
            if cached is not None:
                return cached
        samples, _ = _kokoro.create(text, voice=k_voice, speed=k_speed, lang=k_lang)
        if not len(samples):
            return np.zeros(0, dtype=np.int16)
        out = np.clip(np.asarray(samples, dtype=np.float32) * 32767.0, -32767, 32767).astype(np.int16)
        if cpath:
            _cache_write(cpath, _KOKORO_SR, out)
        return out

    return _KOKORO_SR, speak


def _voxcpm_speaker(meta, speed):
    spd = SPEEDS[speed]
    cfg = VOXCPM.get_voxcpm_config()
    info = VOXCPM.get_voxcpm_server_info(timeout=0.35)
    fallback_sr = 48000 if "VoxCPM2" in str(info.get("model") or cfg.get("model", "")) else 16000
    probe_rate = int(info.get("sample_rate") or fallback_sr)
    session_seed = int(hashlib.sha256((meta.get("id") or meta.get("voice") or "default").encode()).hexdigest()[:8], 16)
    anchor_state = {"ref_wav": meta.get("ref_wav")}

    def speak(text, emotion=None):
        clean = _spoken(text)
        if not any(c.isalnum() for c in clean):
            return np.zeros(0, dtype=np.int16)
        extra = {
            "url": cfg.get("url", ""),
            "model": cfg.get("model", ""),
            "steps": cfg.get("steps", 6),
            "emotion": emotion or "",
            "seed": session_seed,
            "ref": _file_sig(anchor_state["ref_wav"]),
        }
        cpath = _tts_cache_path("voxcpm", meta["id"], speed, clean, extra=extra) if _cache_enabled() else None
        out = _cache_read(cpath, probe_rate) if cpath else None
        if out is None:
            sr, pcm = VOXCPM.voxcpm_synthesize(
                clean,
                meta,
                speed_scale=spd,
                emotion=emotion,
                seed=session_seed,
                ref_wav_override=anchor_state["ref_wav"],
            )
            out = resample_int16(pcm, sr, probe_rate) if sr != probe_rate else pcm
            if cpath:
                _cache_write(cpath, probe_rate, out)
        # Auto-anchor zero-shot built-in voices on first non-trivial chunk (even on cache hit!)
        if not anchor_state["ref_wav"] and len(out) >= int(probe_rate * 0.65):
            try:
                fd, tmp_anchor = tempfile.mkstemp(prefix="vox_anchor_", suffix=".wav")
                os.close(fd)
                clip = out[:int(probe_rate * 6.0)]
                with wave.open(tmp_anchor, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(probe_rate)
                    w.writeframes(clip.astype("<i2").tobytes())
                anchor_state["ref_wav"] = tmp_anchor
                _TEMP_ANCHOR_FILES.append(tmp_anchor)
            except OSError:
                pass
        return out

    speak._is_voxcpm = True
    return probe_rate, speak


def speaker(voice_id, speed="normal"):
    """Returns (sample_rate, speak) where speak(text) gives int16 mono samples."""
    meta = _find_voice(voice_id)
    if meta is None:
        raise ValueError("Unknown voice.")
    if speed not in SPEEDS:
        raise ValueError("Unknown speed.")
    if meta.get("engine") == "voxcpm":
        return _voxcpm_speaker(meta, speed)
    if meta.get("engine") == "kokoro":
        return _kokoro_speaker(meta, speed)
    try:
        from piper_tts import PiperVoice, SynthesisConfig
    except ImportError:
        raise ValueError("The voice engine is not installed. Run: pip install -r requirements.txt (inside .venv).")
    if not is_ready(voice_id):
        _download(voice_id)
    if voice_id not in _loaded:
        _loaded[voice_id] = PiperVoice.load(_model(voice_id))
    voice = _loaded[voice_id]
    settings = SynthesisConfig(length_scale=voice.config.length_scale * SPEEDS[speed])

    def speak(text):
        if not any(c.isalnum() for c in text):
            return np.zeros(0, dtype=np.int16)
        cpath = _tts_cache_path("piper", voice_id, speed, text) if _cache_enabled() else None
        if cpath:
            cached = _cache_read(cpath, voice.config.sample_rate)
            if cached is not None:
                return cached
        parts = [c.audio_int16_array for c in voice.synthesize(text, settings)]
        out = np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)
        if cpath:
            _cache_write(cpath, voice.config.sample_rate, out)
        return out

    return voice.config.sample_rate, speak


def _spoken(text):
    text = _TAG_RE.sub("", text or "")
    for mark in '"“”‘’':
        text = text.replace(mark, "")
    return re.sub(r"\s+", " ", text.replace("—", ", ")).strip()


def _match_rms_int16(samples, target_rms=0.055):
    if not len(samples):
        return samples
    f = samples.astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(f ** 2)))
    if rms < 1e-4:
        return samples
    gain = max(0.7, min(1.55, target_rms / rms))
    return np.clip(f * gain * 32767.0, -32767, 32767).astype(np.int16)


def _group_chunks(chunks, max_chars=320, max_sentences=3, same_speaker=False):
    """Merge short caption chunks at sentence/break boundaries into 3-4 sentence VoxCPM groups."""
    groups = []
    cur = []
    cur_text = ""
    sent_count = 0
    for ch in chunks:
        txt = _spoken(ch["text"])
        cand = f"{cur_text} {txt}".strip() if cur_text else txt
        is_sent_end = ch["text"].rstrip().endswith((".", "!", "?", "।", "…"))
        prev_has_break = bool(cur and cur[-1].get("gap") in ("pause", "turn"))
        speaker_changed = bool(same_speaker and cur and cur[-1].get("speaker") != ch.get("speaker"))
        if cur and (prev_has_break or speaker_changed or sent_count >= max_sentences or len(cand) > max_chars):
            groups.append(cur)
            cur = [ch]
            cur_text = txt
            sent_count = 1 if is_sent_end else 0
        else:
            cur.append(ch)
            cur_text = cand
            if is_sent_end:
                sent_count += 1
    if cur:
        groups.append(cur)
    return groups


def _subalign_group(group_chunks, start_t, audio_pcm, rate):
    """Map individual visual caption timings across one synthesized multi-chunk audio segment."""
    dur = len(audio_pcm) / float(rate)
    if len(group_chunks) == 1:
        return [[start_t, start_t + dur]]
    from . import align as AL
    from . import audio as A
    pcm_16k = resample_int16(audio_pcm, rate, 16000).astype(np.float32) / 32768.0
    st, en = A.pauses(pcm_16k, 16000)
    sub_t = AL.align_pauses(group_chunks, st, en, dur)
    return [[start_t + s, start_t + e] for s, e in sub_t]


def _trim(samples, rate):
    """Cut the silence a voice puts around each line; the gaps are added on purpose instead."""
    loud = np.flatnonzero(np.abs(samples.astype(np.int32)) > 300)
    if not len(loud):
        return samples[:0]
    keep = rate // 50
    return samples[max(0, loud[0] - keep):loud[-1] + keep]


def _gap_after(chunk):
    end = chunk["text"].rstrip('"”’\' ')
    by_text = next((seconds for marks, seconds in ENDINGS if end.endswith(marks)), 0.06)
    return max(by_text, GAPS.get(chunk.get("gap"), 0))


def synthesize(chunks, rate, speak, out_path, progress=None):
    """Write one wav for all the captions. Returns (timing, duration); timing is exact by construction.

    If `progress(done, total, msg)` is supplied, it is called as each caption chunk is spoken.
    """
    def silence(seconds):
        return np.zeros(int(round(seconds * rate)), dtype=np.int16)

    if getattr(speak, "_is_voxcpm", False) and len(chunks) > 1:
        groups = _group_chunks(chunks, max_chars=320, max_sentences=3, same_speaker=False)
        pieces = [silence(LEAD_IN)]
        total = len(pieces[0])
        timing = []
        n_chunks = max(len(chunks), 1)
        done = 0
        target_rms = None
        for g_idx, grp in enumerate(groups):
            if progress:
                progress(done, n_chunks, f"Generating speech batch {g_idx + 1}/{len(groups)} (lines {done + 1}-{done + len(grp)})")
            joined = " ".join(_spoken(c["text"]) for c in grp if _spoken(c["text"])).strip()
            emo = next((c.get("expr") for c in grp if c.get("expr")), None)
            said = _trim(speak(joined, emotion=emo), rate) if joined else silence(0)
            if not len(said):
                said = silence(SILENT_LINE)
            if target_rms is None:
                f0 = said.astype(np.float32) / 32768.0
                target_rms = max(0.035, min(0.10, float(np.sqrt(np.mean(f0 ** 2))) or 0.055))
            said = _match_rms_int16(said, target_rms)
            t0 = total / rate if g_idx > 0 else 0.0
            grp_timings = _subalign_group(grp, t0, said, rate)
            gap = silence(_gap_after(grp[-1]))
            pieces += [said, gap]
            total += len(said) + len(gap)
            if grp_timings:
                grp_timings[-1][1] = total / rate
            timing.extend(grp_timings)
            done += len(grp)
            if progress:
                progress(done, n_chunks, f"Generated speech batch {g_idx + 1}/{len(groups)}")
        duration = total / rate
        if timing:
            timing[-1][1] = duration
        with wave.open(out_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(np.concatenate(pieces).astype("<i2").tobytes())
        return timing, duration

    pieces, starts = [silence(LEAD_IN)], []
    total, speech_end = len(pieces[0]), 0
    n_chunks = max(len(chunks), 1)
    is_vox = getattr(speak, "_is_voxcpm", False)
    for i, chunk in enumerate(chunks):
        if progress:
            progress(i, n_chunks, f"Generating audio line {i + 1} of {len(chunks)}")
        starts.append(total / rate if i else 0.0)
        text = _spoken(chunk["text"])
        if text:
            raw_said = speak(text, emotion=chunk.get("expr")) if is_vox else speak(text)
            said = _trim(raw_said, rate)
        else:
            said = silence(0)
        if not len(said):
            said = silence(SILENT_LINE)
        gap = silence(_gap_after(chunk))
        pieces += [said, gap]
        speech_end = total + len(said)
        total = speech_end + len(gap)
        if progress:
            progress(i + 1, n_chunks, f"Generated audio line {i + 1} of {len(chunks)}")
    duration = total / rate
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.concatenate(pieces).astype("<i2").tobytes())
    ends = starts[1:] + [duration]
    return [[s, e] for s, e in zip(starts, ends)], duration


def resample_int16(samples, src_rate, dst_rate):
    """Resample mono int16 samples from `src_rate` to `dst_rate`."""
    if src_rate == dst_rate or not len(samples):
        return samples.astype(np.int16, copy=False)
    n_out = max(1, int(round(len(samples) * dst_rate / src_rate)))
    x_old = np.arange(len(samples), dtype=np.float64)
    x_new = np.linspace(0.0, len(samples) - 1, n_out)
    out = np.interp(x_new, x_old, samples.astype(np.float64))
    return np.clip(out, -32767, 32767).astype(np.int16)


def synthesize_dialogue(chunks, speakers_by_char, out_path, target_rate=_KOKORO_SR, progress=None):
    """Synthesize multi-speaker chunks into one WAV at `target_rate`. Returns (timing, duration).

    If `progress(done, total, msg)` is supplied, it is called as each turn chunk is spoken.
    """
    def silence(seconds):
        return np.zeros(int(round(seconds * target_rate)), dtype=np.int16)

    has_vox = any(getattr(fn, "_is_voxcpm", False) for _sr, fn in speakers_by_char.values())
    if has_vox and len(chunks) > 1:
        groups = _group_chunks(chunks, max_chars=320, max_sentences=3, same_speaker=True)
        pieces = [silence(LEAD_IN)]
        total = len(pieces[0])
        timing = []
        n_chunks = max(len(chunks), 1)
        done = 0
        for g_idx, grp in enumerate(groups):
            spk = grp[0]["speaker"]
            rate, speak_fn = speakers_by_char[spk]
            is_vox = getattr(speak_fn, "_is_voxcpm", False)
            if not is_vox and len(grp) > 1:
                for sub_c in grp:
                    if progress:
                        progress(done, n_chunks, f"Generating line {done + 1} of {len(chunks)} ({spk})")
                    t0 = total / target_rate if done > 0 else 0.0
                    txt = _spoken(sub_c["text"])
                    said = resample_int16(_trim(speak_fn(txt), rate), rate, target_rate) if txt else silence(0)
                    if not len(said):
                        said = silence(SILENT_LINE)
                    gap = silence(_gap_after(sub_c))
                    pieces += [said, gap]
                    total += len(said) + len(gap)
                    timing.append([t0, total / target_rate])
                    done += 1
                    if progress:
                        progress(done, n_chunks, f"Generated line {done} of {len(chunks)} ({spk})")
                continue

            if progress:
                progress(done, n_chunks, f"Generating lines {done + 1}-{done + len(grp)} of {len(chunks)} ({spk})")
            joined = " ".join(_spoken(c["text"]) for c in grp if _spoken(c["text"])).strip()
            emo = next((c.get("expr") for c in grp if c.get("expr")), None)
            if joined:
                raw_said = speak_fn(joined, emotion=emo) if is_vox else speak_fn(joined)
                said = resample_int16(_trim(raw_said, rate), rate, target_rate)
            else:
                said = silence(0)
            if not len(said):
                said = silence(SILENT_LINE)
            t0 = total / target_rate if g_idx > 0 else 0.0
            grp_timings = _subalign_group(grp, t0, said, target_rate)
            gap = silence(_gap_after(grp[-1]))
            pieces += [said, gap]
            total += len(said) + len(gap)
            if grp_timings:
                grp_timings[-1][1] = total / target_rate
            timing.extend(grp_timings)
            done += len(grp)
            if progress:
                progress(done, n_chunks, f"Generated lines through {done} of {len(chunks)} ({spk})")
        duration = total / target_rate
        if timing:
            timing[-1][1] = duration
        with wave.open(out_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(target_rate)
            w.writeframes(np.concatenate(pieces).astype("<i2").tobytes())
        return timing, duration

    pieces, starts = [silence(LEAD_IN)], []
    total = len(pieces[0])
    n_chunks = max(len(chunks), 1)
    for i, chunk in enumerate(chunks):
        speaker_name = chunk.get("speaker") or chunk.get("character") or ""
        if progress:
            label = f" ({speaker_name})" if speaker_name else ""
            progress(i, n_chunks, f"Generating line {i + 1} of {len(chunks)}{label}")
        starts.append(total / target_rate if i else 0.0)
        rate, speak_fn = speakers_by_char[chunk["speaker"]]
        text = _spoken(chunk["text"])
        if text:
            raw_said = speak_fn(text, emotion=chunk.get("expr")) if getattr(speak_fn, "_is_voxcpm", False) else speak_fn(text)
            said = resample_int16(_trim(raw_said, rate), rate, target_rate)
        else:
            said = silence(0)
        if not len(said):
            said = silence(SILENT_LINE)
        gap = silence(_gap_after(chunk))
        pieces += [said, gap]
        total += len(said) + len(gap)
        if progress:
            label = f" ({speaker_name})" if speaker_name else ""
            progress(i + 1, n_chunks, f"Generated line {i + 1} of {len(chunks)}{label}")
    duration = total / target_rate
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(target_rate)
        w.writeframes(np.concatenate(pieces).astype("<i2").tobytes())
    ends = starts[1:] + [duration]
    return [[s, e] for s, e in zip(starts, ends)], duration
