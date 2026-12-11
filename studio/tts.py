"""Read a script aloud with a local Piper or Kokoro-82M voice. Nothing leaves this computer after the voice is downloaded."""
import os, shutil, tempfile, urllib.request, wave
from pathlib import Path

import numpy as np

from .config import VOICE_DIR
from . import voxcpm_bridge as VOXCPM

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

LEAD_IN = 0.15
GAPS = {"pause": 0.8, "para": 0.6, "turn": 0.32}
ENDINGS = ((("...", "…"), 0.55), ((".", "!", "?", "।"), 0.35), (("—",), 0.25), ((",", ";", ":"), 0.12))
SILENT_LINE = 0.4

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
        samples, _ = _kokoro.create(text, voice=k_voice, speed=k_speed, lang=k_lang)
        if not len(samples):
            return np.zeros(0, dtype=np.int16)
        return np.clip(np.asarray(samples, dtype=np.float32) * 32767.0, -32767, 32767).astype(np.int16)

    return _KOKORO_SR, speak


def _voxcpm_speaker(meta, speed):
    spd = SPEEDS[speed]
    # Use native VoxCPM server sample rate cleanly (44.1kHz / 48kHz / 24kHz depending on model version)
    cfg = VOXCPM.get_voxcpm_config()
    probe_rate = 44100 if "VoxCPM2" in cfg.get("model", "") else 16000

    def speak(text):
        if not any(c.isalnum() for c in text):
            return np.zeros(0, dtype=np.int16)
        sr, pcm = VOXCPM.voxcpm_synthesize(text, meta, speed_scale=spd)
        return resample_int16(pcm, sr, probe_rate) if sr != probe_rate else pcm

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
        parts = [c.audio_int16_array for c in voice.synthesize(text, settings)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)

    return voice.config.sample_rate, speak


def _spoken(text):
    for mark in '"“”‘’':
        text = text.replace(mark, "")
    return text.replace("—", ", ").strip()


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

    pieces, starts = [silence(LEAD_IN)], []
    total, speech_end = len(pieces[0]), 0
    n_chunks = max(len(chunks), 1)
    for i, chunk in enumerate(chunks):
        if progress:
            progress(i, n_chunks, f"Generating audio line {i + 1} of {len(chunks)}")
        starts.append(total / rate if i else 0.0)
        text = _spoken(chunk["text"])
        said = _trim(speak(text), rate) if text else silence(0)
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
        said = resample_int16(_trim(speak_fn(text), rate), rate, target_rate) if text else silence(0)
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
