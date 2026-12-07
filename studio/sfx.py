"""Automatic comedy-club crowd reaction planning and audio mixing."""
import os
import subprocess
import wave

import numpy as np

from . import audio as A
from .config import SFX_DIR

CLIP_FILES = {
    "laugh": "laugh.wav",
    "chuckle": "chuckle.wav",
    "applause": "applause.wav",
}
SR = 44100
_PUNCH_EXPRS = {"wink", "smirk", "point", "shocked", "shrug"}


def clip_durations():
    """Return {kind: seconds} for the clips available in SFX_DIR."""
    durs = {}
    for kind, fname in CLIP_FILES.items():
        path = os.path.join(SFX_DIR, fname)
        if not os.path.isfile(path):
            continue
        try:
            with wave.open(path, "rb") as w:
                durs[kind] = w.getnframes() / max(1, w.getframerate())
        except Exception:
            x = A.decode_mono16k(path)
            durs[kind] = len(x) / 16000.0
    return durs


def _find_pause_start(rms, hop_s, t_lo, t_hi, thresh, min_pause_s=0.22):
    """Find the earliest quiet pause >= min_pause_s in [t_lo, t_hi], or None."""
    i0 = max(0, int(t_lo / hop_s))
    i1 = min(len(rms), int(t_hi / hop_s))
    if i1 <= i0:
        return None
    need = max(1, int(round(min_pause_s / hop_s)))
    quiet = rms[i0:i1] < thresh
    run = 0
    for k, q in enumerate(quiet):
        run = run + 1 if q else 0
        if run >= need:
            return (i0 + k - run + 1) * hop_s
    return None


def plan_reactions(x_16k, chunks, timing, dur, tail=2.4):
    """Decide when laugh/chuckle/applause reactions fire.

    Returns (reactions, windows) where:
      reactions = [(start_s, kind), ...]
      windows   = [[start_s, end_s, kind], ...] for visual crowd animation
    """
    durs = clip_durations()
    if not durs or not chunks or not timing:
        return [], []

    hop_s = 0.02
    hop = int(16000 * hop_s)
    n = max(1, len(x_16k) // hop)
    rms = np.sqrt(np.mean(x_16k[:n * hop].reshape(n, hop) ** 2, axis=1))
    ref = float(np.percentile(rms, 90)) if len(rms) else 0.1
    thresh = max(0.012, 0.11 * ref)

    reactions = []
    last_t = -10.0
    cooldown = 5.2

    for i, (ch, (s, e)) in enumerate(zip(chunks, timing)):
        expr = (ch.get("expr") or "").lower()
        text = (ch.get("text") or "").strip()
        is_laugh_tag = expr == "laughing"
        pause_t = _find_pause_start(rms, hop_s, max(s + 0.25, e - 0.9), min(dur, e + 0.35), thresh, 0.22)

        if is_laugh_tag:
            if e - last_t < 3.0:
                continue
            t_start = pause_t if pause_t is not None else max(s + 0.15, e - 0.35)
            kind = "laugh" if "laugh" in durs else next(iter(durs))
        else:
            if e < 2.2 or e - last_t < cooldown or pause_t is None:
                continue
            strong_punct = text.endswith(("!", "?", "...", "।"))
            is_punch = expr in _PUNCH_EXPRS
            long_pause = _find_pause_start(rms, hop_s, max(s + 0.25, e - 0.9), min(dur, e + 0.35), thresh, 0.42) is not None
            if not (is_punch or strong_punct or long_pause):
                continue
            if (expr in ("wink", "smirk") or strong_punct) and long_pause and "laugh" in durs:
                kind = "laugh"
            else:
                kind = "chuckle" if "chuckle" in durs else ("laugh" if "laugh" in durs else next(iter(durs)))
            t_start = pause_t

        if t_start > dur - 0.6 and tail < 0.8:
            continue
        reactions.append((round(float(t_start), 3), kind))
        last_t = t_start

    if tail >= 1.0 and "applause" in durs and dur >= 2.0:
        t_app = max(0.5, dur - 0.15)
        if not reactions or t_app - reactions[-1][0] >= 1.5:
            reactions.append((round(float(t_app), 3), "applause"))

    total = dur + tail
    windows = []
    for t0, kind in reactions:
        cdur = durs.get(kind, 2.5)
        windows.append([t0, min(total, round(t0 + cdur, 3)), kind])
    return reactions, windows


def _load_stereo_44k(path):
    cmd = [A.ffmpeg_exe(), "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    if not raw:
        raise RuntimeError("Could not decode audio: " + path)
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def mix_sfx(audio_path, out_wav, reactions, total_dur, volume=0.42):
    """Mix `reactions` onto `audio_path` with speech ducking, writing 16-bit stereo WAV."""
    base = _load_stereo_44k(audio_path)
    n_out = max(len(base), int(round(total_dur * SR)))
    speech = np.zeros((n_out, 2), np.float32)
    speech[:len(base)] = base

    if not reactions or volume <= 0.0:
        out_sig = speech
    else:
        clips = {}
        for _, kind in reactions:
            if kind not in clips:
                p = os.path.join(SFX_DIR, CLIP_FILES[kind])
                if os.path.isfile(p):
                    clips[kind] = _load_stereo_44k(p)

        sfx = np.zeros((n_out, 2), np.float32)
        for t0, kind in reactions:
            c = clips.get(kind)
            if c is None:
                continue
            i0 = max(0, int(round(t0 * SR)))
            if i0 >= n_out:
                continue
            take = min(len(c), n_out - i0)
            sfx[i0:i0 + take] += c[:take]

        # Duck SFX smoothly while speaker is talking so dialogue stays clear
        mono = np.abs(speech).mean(axis=1)
        hop = SR // 50  # 20ms frames
        nf = n_out // hop
        env = mono[:nf * hop].reshape(nf, hop).mean(axis=1)
        ref = float(np.percentile(env, 92)) if len(env) else 0.1
        active = np.clip((env / max(0.015, ref) - 0.14) / 0.25, 0.0, 1.0)
        # Smooth attack/release (~160ms)
        k = np.ones(9, np.float32) / 9.0
        active = np.convolve(active, k, mode="same")
        gain_f = 1.0 - 0.65 * active
        gain = np.interp(np.arange(n_out, dtype=np.float32), np.arange(nf, dtype=np.float32) * hop + hop / 2, gain_f)
        out_sig = speech + sfx * (float(volume) * gain[:, None])

    peak = float(np.max(np.abs(out_sig)))
    if peak > 0.95:
        out_sig = out_sig * (0.95 / peak)

    pcm = np.clip(out_sig * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out_wav
