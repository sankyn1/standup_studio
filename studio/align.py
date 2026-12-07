"""Work out when each caption chunk is spoken."""
import re
import numpy as np


def _clean_len(t):
    return max(3, len(re.sub(r"[\s\.\!\?,“”\"'—\-…।]", "", t)))


def proportional(chunks, t0, t1):
    w = np.array([_clean_len(c["text"]) for c in chunks], float)
    cum = np.concatenate([[0], np.cumsum(w)]) / w.sum()
    b = t0 + cum * (t1 - t0)
    return [[float(b[i]), float(b[i + 1])] for i in range(len(chunks))]


def speech_span(st, en, dur):
    t0 = en[0] if st and st[0] < 0.05 and en else 0.0
    t1 = st[-1] if len(st) > len(en) else dur
    if t1 - t0 < 1:
        t0, t1 = 0.0, dur
    return t0, t1


def align_pauses(chunks, st, en, dur):
    """Fit chunk boundaries onto natural pauses in the audio (no extra installs needed)."""
    n = len(chunks)
    t0, t1 = speech_span(st, en, dur)
    gaps = [(s, e) for s, e in zip(st, en) if s > t0 + 0.25 and e < t1 - 0.25 and e - s >= 0.1]
    if len(gaps) + 1 < n:
        return proportional(chunks, t0, t1)
    pts = np.array([t0] + [(s + e) / 2 for s, e in gaps] + [t1])
    gw = np.array([0.0] + [e - s for s, e in gaps] + [0.0])
    m = len(pts)
    w = np.array([_clean_len(c["text"]) for c in chunks], float)
    D = pts[None, :] - pts[:, None]               # D[k, j] = pts[j] - pts[k]
    best = None
    for rate in np.arange(0.05, 0.13, 0.006):
        for pad in (0.2, 0.5, 0.8):
            INF = 1e12
            dp = np.full(m, INF)
            e0 = rate * w[0] + pad
            dp[1:] = ((pts[1:] - pts[0] - e0) / (0.35 * e0)) ** 2
            if n > 1:
                dp = dp - 10 * gw
            back = [None]
            for i in range(1, n):
                e = rate * w[i] + pad
                cost = ((D - e) / (0.35 * e)) ** 2
                cost[D <= 0.05] = INF
                tot = dp[:, None] + cost            # [k, j]
                k_best = np.argmin(tot, axis=0)
                new = tot[k_best, np.arange(m)]
                if i < n - 1:
                    new = new - 10 * gw                # prefer real pauses for inner boundaries
                dp = new
                back.append(k_best)
            j = m - 1
            total = dp[j]
            if best is None or total < best[0]:
                path = [j]
                for i in range(n - 1, 0, -1):
                    j = int(back[i][j])
                    path.append(j)
                best = (total, path[::-1])
    if best is None or best[0] >= 1e11:
        return proportional(chunks, t0, t1)
    b = [t0] + [float(pts[j]) for j in best[1]]
    return [[b[i], b[i + 1]] for i in range(n)]


def whisper_words(wav_path, model_size="small", language="hi"):
    from faster_whisper import WhisperModel   # optional dependency
    model = WhisperModel(model_size, device="auto", compute_type="int8")
    segs, _ = model.transcribe(wav_path, language=None if language == "auto" else language,
                               word_timestamps=True, vad_filter=False)
    words = []
    for s in segs:
        for w in (s.words or []):
            words.append((w.word.strip(), float(w.start), float(w.end)))
    return words


def align_whisper(chunks, words, st, en, dur):
    """Place chunk boundaries using word timings from Whisper, snapped to nearby pauses."""
    if len(words) < len(chunks):
        return None
    N = len(words)
    k = np.array([max(1, len(c["text"].split())) for c in chunks], float)
    cum = np.cumsum(k) / k.sum()
    gaps = [((s + e) / 2) for s, e in zip(st, en) if e - s >= 0.1]
    t0 = words[0][1]
    bounds = [max(0.0, t0 - 0.05)]
    for i in range(len(chunks) - 1):
        idx = min(N - 1, max(1, int(round(cum[i] * N))))
        t = (words[idx - 1][2] + words[idx][1]) / 2
        near = [g for g in gaps if abs(g - t) <= 0.4]
        if near:
            t = min(near, key=lambda g: abs(g - t))
        bounds.append(t)
    bounds.append(min(dur, words[-1][2] + 0.15))
    for i in range(1, len(bounds)):      # keep it monotonic
        if bounds[i] <= bounds[i - 1] + 0.2:
            bounds[i] = bounds[i - 1] + 0.2
    return [[bounds[i], bounds[i + 1]] for i in range(len(chunks))]
