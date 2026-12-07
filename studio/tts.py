"""Read a script aloud with a local Piper voice. Nothing leaves this computer after the voice is downloaded."""
import os, shutil, tempfile, wave
from pathlib import Path

import numpy as np

from .config import VOICE_DIR

# Pratham and Priyamvada are CC BY-NC-SA 4.0. Rohan's licence is IIT Madras's own; see README.
VOICES = [
    {"id": "hi_IN-rohan-medium", "name": "Rohan", "note": "male"},
    {"id": "hi_IN-pratham-medium", "name": "Pratham", "note": "male, not for commercial use"},
    {"id": "hi_IN-priyamvada-medium", "name": "Priyamvada", "note": "female, not for commercial use"},
]
SPEEDS = {"slow": 1.15, "normal": 1.0, "fast": 0.87}     # multiplies the length of every sound

LEAD_IN = 0.15
GAPS = {"pause": 0.8, "para": 0.6}
ENDINGS = ((("...", "…"), 0.55), ((".", "!", "?", "।"), 0.35), (("—",), 0.25), ((",", ";", ":"), 0.12))
SILENT_LINE = 0.4

_loaded = {}


def _model(voice_id):
    return os.path.join(VOICE_DIR, voice_id + ".onnx")


def is_ready(voice_id):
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


def speaker(voice_id, speed="normal"):
    """Returns (sample_rate, speak) where speak(text) gives int16 mono samples."""
    if voice_id not in {v["id"] for v in VOICES}:
        raise ValueError("Unknown voice.")
    if speed not in SPEEDS:
        raise ValueError("Unknown speed.")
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


def synthesize(chunks, rate, speak, out_path):
    """Write one wav for all the captions. Returns (timing, duration); timing is exact by construction."""
    def silence(seconds):
        return np.zeros(int(round(seconds * rate)), dtype=np.int16)

    pieces, starts = [silence(LEAD_IN)], []
    total, speech_end = len(pieces[0]), 0
    for i, chunk in enumerate(chunks):
        starts.append(total / rate if i else 0.0)
        text = _spoken(chunk["text"])
        said = _trim(speak(text), rate) if text else silence(0)
        if not len(said):
            said = silence(SILENT_LINE)
        gap = silence(_gap_after(chunk))
        pieces += [said, gap]
        speech_end = total + len(said)
        total = speech_end + len(gap)
    duration = total / rate
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.concatenate(pieces).astype("<i2").tobytes())
    ends = starts[1:] + [duration]
    return [[s, e] for s, e in zip(starts, ends)], duration
