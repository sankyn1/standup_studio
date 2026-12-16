"""Automatic comedy-club crowd reaction planning and audio mixing."""
import os
import subprocess
import wave

import numpy as np

from . import audio as A
from .config import SFX_DIR, MUSIC_DIR

CLIP_FILES = {
    "laugh": "laugh.wav",
    "chuckle": "chuckle.wav",
    "applause": "applause.wav",
    "whoosh": "whoosh.wav",
    "ping": "ping.wav",
    "pop": "pop.wav",
    "notification": "ping.wav",
    "phone_ring": "phone_ring.wav",
    "door_slam": "door_slam.wav",
    "vine_boom": "vine_boom.wav",
    "dramatic_boom": "vine_boom.wav",
    "record_scratch": "record_scratch.wav",
    "crickets": "crickets.wav",
    "footsteps": "footsteps.wav",
}
BGM_FILES = {
    "quirky": "quirky.wav",
    "upbeat": "upbeat.wav",
    "tense": "tense.wav",
    "emotional": "emotional.wav",
}
SR = 44100
_PUNCH_EXPRS = {"wink", "smirk", "point", "shocked", "shrug"}


def _write_stereo_wav(path, sig):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    peak = float(np.max(np.abs(sig))) if len(sig) else 0.0
    if peak > 0.92:
        sig = sig * (0.92 / peak)
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def ensure_movie_audio_assets():
    """Create lightweight local foley SFX and seamless BGM loops if missing."""
    rng = np.random.RandomState(2026)

    def _sfx(fname, gen):
        p = os.path.join(SFX_DIR, fname)
        if not os.path.isfile(p):
            _write_stereo_wav(p, gen())

    def _bgm(fname, gen):
        p = os.path.join(MUSIC_DIR, fname)
        if not os.path.isfile(p):
            _write_stereo_wav(p, gen())

    def _whoosh():
        t = np.arange(int(0.42 * SR), dtype=np.float32) / SR
        noise = rng.normal(0, 1, len(t)).astype(np.float32)
        # Smooth bandpass-like swell + stereo pan
        k = np.ones(18, np.float32) / 18.0
        lp = np.convolve(noise, k, mode="same") - np.convolve(noise, np.ones(65, np.float32) / 65.0, mode="same")
        env = np.maximum(0.0, np.sin(np.pi * t / t[-1])) ** 1.6
        pan = t / t[-1]
        return np.stack([lp * env * (1.0 - pan * 0.7), lp * env * (0.3 + pan * 0.7)], axis=1) * 1.8

    def _ping():
        t = np.arange(int(0.55 * SR), dtype=np.float32) / SR
        s1 = np.sin(2 * np.pi * 1046.5 * t) * np.exp(-t * 9.0) * (t < 0.25)
        t2 = np.maximum(0.0, t - 0.11)
        s2 = np.sin(2 * np.pi * 1318.5 * t2) * np.exp(-t2 * 7.5) * (t >= 0.11)
        m = (s1 + s2) * 0.45
        return np.stack([m, m], axis=1)

    def _phone_ring():
        t = np.arange(int(1.25 * SR), dtype=np.float32) / SR
        carrier = np.sin(2 * np.pi * 440.0 * t) + 0.8 * np.sin(2 * np.pi * 480.0 * t)
        gate = ((t < 0.40) | ((t >= 0.55) & (t < 0.95))).astype(np.float32)
        trill = 0.65 + 0.35 * np.sin(2 * np.pi * 22.0 * t)
        m = carrier * gate * trill * 0.24
        return np.stack([m, m], axis=1)

    def _door_slam():
        t = np.arange(int(0.55 * SR), dtype=np.float32) / SR
        sub = np.sin(2 * np.pi * (95.0 - 55.0 * np.minimum(1.0, t * 5.0)) * t) * np.exp(-t * 14.0)
        crack = rng.normal(0, 1, len(t)).astype(np.float32) * np.exp(-t * 32.0)
        m = np.tanh((sub * 0.9 + crack * 0.65) * 1.4) * 0.75
        return np.stack([m, m * 0.96], axis=1)

    def _vine_boom():
        t = np.arange(int(1.25 * SR), dtype=np.float32) / SR
        f = 78.0 * np.exp(-t * 2.5) + 34.0
        phase = 2 * np.pi * np.cumsum(f) / SR
        sub = np.tanh(np.sin(phase) * 1.8) * np.exp(-t * 2.8)
        hit = rng.normal(0, 1, len(t)).astype(np.float32) * np.exp(-t * 24.0) * 0.35
        m = (sub + hit) * 0.78
        return np.stack([m, m], axis=1)

    def _scratch():
        t = np.arange(int(0.50 * SR), dtype=np.float32) / SR
        f = 950.0 * np.exp(-t * 6.5) + 220.0 * np.sin(2 * np.pi * 14.0 * t)
        m = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 4.0) * 0.45
        m += rng.normal(0, 0.08, len(t)).astype(np.float32) * np.exp(-t * 6.0)
        return np.stack([m, m], axis=1)

    def _crickets():
        t = np.arange(int(1.6 * SR), dtype=np.float32) / SR
        tone = np.sin(2 * np.pi * 4150.0 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 38.0 * t))
        chirp = np.maximum(0.0, np.sin(2 * np.pi * 3.2 * t)) ** 4
        m = tone * chirp * 0.16
        return np.stack([m * 0.9, m * 1.0], axis=1)

    def _footsteps():
        t = np.arange(int(0.85 * SR), dtype=np.float32) / SR
        m = np.zeros_like(t)
        for st in (0.05, 0.26, 0.47, 0.68):
            dt = t - st
            idx = dt >= 0
            m[idx] += np.sin(2 * np.pi * 125.0 * dt[idx]) * np.exp(-dt[idx] * 28.0) * 0.5
        return np.stack([m, m], axis=1)

    def _bgm_loop(notes_hz, tempo_s, pad=False):
        dur = 8.0
        n = int(dur * SR)
        t = np.arange(n, dtype=np.float32) / SR
        l, r = np.zeros(n, np.float32), np.zeros(n, np.float32)
        step = 0
        pos = 0.0
        while pos < dur - 0.02:
            freq = notes_hz[step % len(notes_hz)]
            i0 = int(pos * SR)
            mlen = min(n - i0, int((tempo_s * (1.8 if pad else 0.85)) * SR))
            dt = np.arange(mlen, dtype=np.float32) / SR
            env = np.minimum(1.0, dt / 0.02) * np.exp(-dt * (1.6 if pad else 7.5))
            wave_n = (np.sin(2 * np.pi * freq * dt) + 0.35 * np.sin(2 * np.pi * freq * 2.0 * dt)) * env
            l[i0:i0 + mlen] += wave_n * (0.18 if step % 2 == 0 else 0.14)
            r[i0:i0 + mlen] += wave_n * (0.14 if step % 2 == 0 else 0.18)
            step += 1
            pos += tempo_s
        fade = int(0.08 * SR)
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        l[:fade] *= ramp; r[:fade] *= ramp
        l[-fade:] *= ramp[::-1]; r[-fade:] *= ramp[::-1]
        return np.stack([l, r], axis=1)

    def _pop():
        t = np.arange(int(0.14 * SR), dtype=np.float32) / SR
        f = 240.0 + 420.0 * np.exp(-t * 36.0)
        phase = 2 * np.pi * np.cumsum(f) / SR
        m = np.sin(phase) * np.minimum(1.0, t / 0.004) * np.exp(-t * 28.0) * 0.62
        return np.stack([m, m], axis=1)

    _sfx("whoosh.wav", _whoosh)
    _sfx("ping.wav", _ping)
    _sfx("pop.wav", _pop)
    _sfx("phone_ring.wav", _phone_ring)
    _sfx("door_slam.wav", _door_slam)
    _sfx("vine_boom.wav", _vine_boom)
    _sfx("record_scratch.wav", _scratch)
    _sfx("crickets.wav", _crickets)
    _sfx("footsteps.wav", _footsteps)
    _bgm("quirky.wav", lambda: _bgm_loop([261.6, 329.6, 392.0, 329.6, 293.7, 349.2, 440.0, 392.0], 0.25))
    _bgm("upbeat.wav", lambda: _bgm_loop([392.0, 493.9, 587.3, 493.9, 440.0, 523.3, 659.3, 587.3], 0.20))
    _bgm("tense.wav", lambda: _bgm_loop([146.8, 155.6, 146.8, 164.8], 0.50, pad=True))
    _bgm("emotional.wav", lambda: _bgm_loop([220.0, 261.6, 329.6, 293.7], 1.00, pad=True))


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


def _speech_duck_gain(speech, n_out, duck_depth=0.68):
    """Return smooth per-sample ducking gain `[0.32..1.0]` lowering music/SFX while speech plays."""
    mono = np.abs(speech).mean(axis=1)
    hop = SR // 50
    nf = max(1, n_out // hop)
    env = mono[:nf * hop].reshape(nf, hop).mean(axis=1)
    ref = float(np.percentile(env, 92)) if len(env) else 0.1
    active = np.clip((env / max(0.015, ref) - 0.12) / 0.24, 0.0, 1.0)
    k = np.ones(11, np.float32) / 11.0
    active = np.convolve(active, k, mode="same")
    gain_f = 1.0 - duck_depth * active
    return np.interp(np.arange(n_out, dtype=np.float32), np.arange(nf, dtype=np.float32) * hop + hop / 2, gain_f)


def plan_retention_sfx(chunks, timing, dur, *, scene_transition=None, is_first_scene=True, cooldown=2.2):
    """Build weighted pattern-interrupt foley `(t_s, kind, weight)` for Frame-0 hooks, pans & reactions."""
    if not chunks or not timing:
        return []
    ensure_movie_audio_assets()
    cues = []
    explicit_times = []
    for i, ch in enumerate(chunks):
        if i < len(timing) and (ch.get("sfx") or []):
            explicit_times.append(float(timing[i][0]))

    def _near_existing(t_s):
        if any(abs(t_s - et) < 1.2 for et in explicit_times):
            return True
        return any(abs(t_s - ct) < cooldown for ct, _, _ in cues)

    if not is_first_scene and (scene_transition or "") in ("whip_pan", "fade_black") and not (chunks[0].get("sfx") or []):
        cues.append((0.02, "whoosh", 0.62))
    elif is_first_scene and not (chunks[0].get("sfx") or []):
        cues.append((0.01, "pop", 0.65))

    for i, (ch, (s, _e)) in enumerate(zip(chunks, timing)):
        if i == 0:
            continue
        if ch.get("sfx"):
            continue
        t0 = float(s)
        if t0 >= max(0.2, float(dur) - 0.15):
            continue
        cam = (ch.get("cam") or "").lower()
        expr = (ch.get("expr") or "").lower()
        pick = None
        if cam in ("pan_left", "pan_right"):
            pick = (max(0.0, t0 - 0.05), "whoosh", 0.52)
        elif cam == "shake" or expr == "shocked":
            pick = (t0, "vine_boom", 0.55)
        elif cam in ("closeup", "reaction") and expr in ("smirk", "point", "angry"):
            pick = (t0, "pop", 0.48)
        elif expr == "confused":
            pick = (t0, "record_scratch", 0.42)
        if pick and not _near_existing(pick[0]):
            cues.append(pick)
    return cues


def mix_sfx(audio_path, out_wav, reactions, total_dur, volume=0.42):
    """Mix `reactions` onto `audio_path` with speech ducking, writing 16-bit stereo WAV."""
    return mix_movie_audio(audio_path, out_wav, reactions, [], [], total_dur, sfx_volume=volume, bgm_volume=0.0)


def mix_movie_audio(audio_path, out_wav, reactions, sfx_cues, bgm_segments, total_dur, sfx_volume=0.42, bgm_volume=0.22):
    """Mix dialogue + reactions + foley SFX cues + scene-looped auto-ducking BGM."""
    ensure_movie_audio_assets()
    base = _load_stereo_44k(audio_path)
    n_out = max(len(base), int(round(total_dur * SR)))
    speech = np.zeros((n_out, 2), np.float32)
    speech[:len(base)] = base
    out_sig = speech.copy()

    all_cues = list(reactions or []) + list(sfx_cues or [])
    gain = _speech_duck_gain(speech, n_out, duck_depth=0.65) if all_cues else None

    if all_cues and sfx_volume > 0.0:
        clips = {}
        parsed_cues = []
        for item in all_cues:
            if len(item) >= 3:
                t0, kind, w = float(item[0]), item[1], float(item[2])
            else:
                t0, kind, w = float(item[0]), item[1], 1.0
            parsed_cues.append((t0, kind, w))
            if kind not in clips and kind in CLIP_FILES:
                p = os.path.join(SFX_DIR, CLIP_FILES[kind])
                if os.path.isfile(p):
                    clips[kind] = _load_stereo_44k(p)
        sfx_buf = np.zeros((n_out, 2), np.float32)
        for t0, kind, w in parsed_cues:
            c = clips.get(kind)
            if c is None:
                continue
            i0 = max(0, int(round(t0 * SR)))
            if i0 >= n_out:
                continue
            take = min(len(c), n_out - i0)
            sfx_buf[i0:i0 + take] += c[:take] * w
        out_sig = out_sig + sfx_buf * (float(sfx_volume) * gain[:, None])

    if bgm_segments and bgm_volume > 0.0:
        bgm_buf = np.zeros((n_out, 2), np.float32)
        music_cache = {}
        fade_len = int(0.45 * SR)
        for s_t, e_t, mood in bgm_segments:
            if not mood or mood == "none" or mood not in BGM_FILES:
                continue
            if mood not in music_cache:
                mp = os.path.join(MUSIC_DIR, BGM_FILES[mood])
                if os.path.isfile(mp):
                    music_cache[mood] = _load_stereo_44k(mp)
            loop = music_cache.get(mood)
            if loop is None or not len(loop):
                continue
            i0 = max(0, int(round(s_t * SR)))
            i1 = min(n_out, int(round(e_t * SR)))
            seg_len = i1 - i0
            if seg_len <= 0:
                continue
            reps = (seg_len // len(loop)) + 1
            seg = np.tile(loop, (reps, 1))[:seg_len].copy()
            if seg_len > 2 * fade_len:
                r = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)[:, None]
                seg[:fade_len] *= r
                seg[-fade_len:] *= r[::-1]
            bgm_buf[i0:i1] += seg
        duck_bgm = _speech_duck_gain(speech, n_out, duck_depth=0.74)
        out_sig = out_sig + bgm_buf * (float(bgm_volume) * duck_bgm[:, None])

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
