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
