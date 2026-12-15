import re, subprocess, shutil
import numpy as np


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("ffmpeg not found. Run: pip install imageio-ffmpeg")
        return exe


def decode_mono16k(path):
    cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.float32).copy()
    if len(x) == 0:
        raise RuntimeError("Could not read audio: " + path)
    return x


def write_wav16k(path, out_wav):
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-i", path, "-ar", "16000", "-ac", "1", out_wav], check=True)


def silences(path, noise_db=-33, min_dur=0.1):
    """Return (starts, ends) of silent stretches in seconds."""
    cmd = [ffmpeg_exe(), "-i", path, "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"]
    err = subprocess.run(cmd, capture_output=True, text=True).stderr
    st = [float(v) for v in re.findall(r"silence_start: (-?[\d.]+)", err)]
    en = [float(v) for v in re.findall(r"silence_end: (-?[\d.]+)", err)]
    return st, en


def pauses(x, sr=16000, min_dur=0.09):
    """Return (starts, ends) in seconds of natural pauses from an in-memory float32 waveform."""
    arr = np.asarray(x, dtype=np.float32).reshape(-1)
    hop = max(1, int(sr * 0.02))
    n_win = len(arr) // hop
    if n_win <= 0:
        return [], []
    frames = arr[:n_win * hop].reshape(n_win, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    peak_p95 = float(np.percentile(rms, 95)) if len(rms) else 0.0
    thresh = max(0.012, 0.08 * peak_p95)
    silent = rms < thresh
    st, en = [], []
    start_idx = None
    for idx, is_sil in enumerate(silent):
        if is_sil and start_idx is None:
            start_idx = idx
        elif not is_sil and start_idx is not None:
            dur = (idx - start_idx) * 0.02
            if dur >= min_dur:
                st.append(round(start_idx * 0.02, 3))
                en.append(round(idx * 0.02, 3))
            start_idx = None
    if start_idx is not None:
        dur = (n_win - start_idx) * 0.02
        if dur >= min_dur:
            st.append(round(start_idx * 0.02, 3))
            en.append(round(n_win * 0.02, 3))
    return st, en


def envelope(x, fps, n_frames, speech_end_s):
    """Loudness per video frame, normalised so loud speech ~ 1.0."""
    hop = 16000 // fps
    env = np.zeros(n_frames)
    for i in range(n_frames):
        c = i * hop + hop // 2
        seg = x[max(0, c - 320):c + 320]
        env[i] = np.sqrt(np.mean(seg ** 2)) if len(seg) else 0.0
    ref = env[: max(1, int(speech_end_s * fps))]
    p = np.percentile(ref, 95) if len(ref) else 1.0
    return np.clip(env / (p if p > 1e-6 else 1.0), 0, 1.3)


def viseme_envelope(x, fps, n_frames, speech_end_s):
    """Return `(env, hopen, envs, mouth_shape)` using frequency-band acoustic viseme approximation.

    Note: `mouth_shape` (`[-1.0 .. +1.0]`) approximates rounded `'O'/'U'` vs wide `'E'/'I'/'S'` energy ratio
    (F1 low band vs F2 high band) with explicit silence-floor snap so mouths close naturally during pauses.
    This is acoustic band-ratio approximation, not forced phoneme alignment.
    """
    arr = np.asarray(x, dtype=np.float32).reshape(-1)
    hop = max(1, 16000 // max(1, int(fps)))
    env = np.zeros(n_frames, dtype=np.float32)
    shape = np.zeros(n_frames, dtype=np.float32)
    win = np.hanning(640).astype(np.float32)
    freqs = np.fft.rfftfreq(640, d=1.0 / 16000.0)
    f1_mask = (freqs >= 240.0) & (freqs <= 780.0)
    f2_mask = (freqs >= 1650.0) & (freqs <= 4400.0)

    for i in range(n_frames):
        c = i * hop + hop // 2
        seg = arr[max(0, c - 320):c + 320]
        if len(seg) < 16:
            continue
        env[i] = float(np.sqrt(np.mean(seg ** 2)))
        if len(seg) == 640:
            spec = np.abs(np.fft.rfft(seg * win))
            e_lo = float(np.mean(spec[f1_mask])) + 1e-6
            e_hi = float(np.mean(spec[f2_mask])) + 1e-6
            ratio = (e_hi / (e_lo + e_hi)) * 2.0 - 1.0  # negative = rounded F1 dominant, positive = wide F2/fricative
            shape[i] = float(np.clip(ratio * 1.4, -1.0, 1.0))

    ref = env[:max(1, int(speech_end_s * fps))]
    p = float(np.percentile(ref, 95)) if len(ref) else 1.0
    env = np.clip(env / (p if p > 1e-6 else 1.0), 0.0, 1.3)
    # Snap true quiet noise frames firmly to 0.0 so mouth closes cleanly in pauses
    quiet_gate = max(0.065, float(np.percentile(ref, 15)) * 1.15 if len(ref) else 0.065)
    gated = np.where(env >= quiet_gate, (env - quiet_gate) / max(0.25, 0.80 - quiet_gate), 0.0)
    hopen = np.clip(gated, 0.0, 1.0) ** 0.82
    hopen = np.convolve(hopen, [0.22, 0.56, 0.22], mode="same")
    hopen = np.where(env < quiet_gate * 0.9, 0.0, hopen)
    envs = np.convolve(env, np.ones(7, dtype=np.float32) / 7.0, mode="same")
    shape = np.convolve(shape, [0.25, 0.5, 0.25], mode="same")
    return env, hopen, envs, np.clip(shape, -1.0, 1.0)
