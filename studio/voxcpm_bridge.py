"""Local VoxCPM HTTP & reference-cloning adapter (supports VoxCPM.cpp, vLLM-Omni & local sidecar)."""
import base64
import hashlib
import http.client
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
import numpy as np

from .config import VOICE_DIR

VOXCPM_CFG_PATH = os.path.join(VOICE_DIR, "voxcpm_config.json")
VOXCPM_REF_DIR = os.path.join(VOICE_DIR, "voxcpm_refs")
DEFAULT_VOXCPM_URL = "http://127.0.0.1:7865"
DEFAULT_VOXCPM_STEPS = max(4, min(30, int(os.environ.get("VOXCPM_DEFAULT_STEPS", "6"))))
_SENT_SPLIT_RE = re.compile(r"(?<=[।.!?…])\s+")
_TAG_STRIP_RE = re.compile(r"\[([^\]]+)\]")
_REF_B64_CACHE: dict[str, str] = {}

BUILTIN_VOXCPM_VOICES = [
    {
        "id": "voxcpm:default",
        "name": "VoxCPM Natural",
        "note": "Hindi & English · VoxCPM local",
        "engine": "voxcpm",
        "voice": "default",
        "cfg_value": 2.0,
        "steps": DEFAULT_VOXCPM_STEPS,
        "lang": "multi",
    },
    {
        "id": "voxcpm:expressive",
        "name": "VoxCPM Expressive",
        "note": "Hindi & English Comedy · VoxCPM local",
        "engine": "voxcpm",
        "voice": "expressive",
        "cfg_value": 2.15,
        "steps": DEFAULT_VOXCPM_STEPS,
        "lang": "multi",
    },
    {
        "id": "voxcpm:deep",
        "name": "VoxCPM Deep Narrator",
        "note": "Deep Storyteller · VoxCPM local",
        "engine": "voxcpm",
        "voice": "deep",
        "cfg_value": 1.9,
        "steps": DEFAULT_VOXCPM_STEPS,
        "lang": "multi",
    },
]


def _slug(name):
    return re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_-") or "custom_clone"


def get_voxcpm_config():
    cfg = {
        "url": os.environ.get("STUDIO_VOXCPM_URL") or DEFAULT_VOXCPM_URL,
        "model": os.environ.get("STUDIO_VOXCPM_MODEL") or "openbmb/VoxCPM2",
        "steps": DEFAULT_VOXCPM_STEPS,
    }
    if os.path.isfile(VOXCPM_CFG_PATH):
        try:
            with open(VOXCPM_CFG_PATH, encoding="utf-8") as f:
                saved = json.load(f)
            if saved.get("url") and not os.environ.get("STUDIO_VOXCPM_URL"):
                cfg["url"] = saved["url"].rstrip("/")
            if saved.get("model"):
                cfg["model"] = saved["model"]
            if saved.get("steps"):
                cfg["steps"] = int(saved["steps"])
        except Exception:
            pass
    cfg["url"] = cfg["url"].rstrip("/")
    return cfg


def save_voxcpm_config(url=None, model=None, steps=None):
    os.makedirs(VOICE_DIR, exist_ok=True)
    cfg = get_voxcpm_config()
    if url is not None:
        u = url.strip().rstrip("/")
        if u and not u.startswith(("http://", "https://")):
            raise ValueError("VoxCPM URL must start with http:// or https://")
        cfg["url"] = u or DEFAULT_VOXCPM_URL
    if model is not None and model.strip():
        cfg["model"] = model.strip()
    if steps is not None:
        cfg["steps"] = max(4, min(30, int(steps)))
    with open(VOXCPM_CFG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    return cfg


def list_voxcpm_voices():
    """Return built-in VoxCPM presets plus custom reference voice clones in `voices/voxcpm_refs/`."""
    out = [dict(v) for v in BUILTIN_VOXCPM_VOICES]
    if os.path.isdir(VOXCPM_REF_DIR):
        for fn in sorted(os.listdir(VOXCPM_REF_DIR)):
            if not fn.lower().endswith(".wav"):
                continue
            slug = fn[:-4]
            meta_p = os.path.join(VOXCPM_REF_DIR, slug + ".json")
            txt_p = os.path.join(VOXCPM_REF_DIR, slug + ".txt")
            label = slug.replace("_", " ").title()
            prompt_text = ""
            if os.path.isfile(meta_p):
                try:
                    with open(meta_p, encoding="utf-8") as f:
                        m = json.load(f)
                    label = m.get("name") or label
                    prompt_text = m.get("prompt_text") or ""
                except Exception:
                    pass
            elif os.path.isfile(txt_p):
                try:
                    prompt_text = open(txt_p, encoding="utf-8").read().strip()
                except Exception:
                    pass
            out.append({
                "id": f"voxcpm:ref:{slug}",
                "name": f"VoxCPM Clone: {label}",
                "note": "Cloned voice · VoxCPM local",
                "engine": "voxcpm",
                "voice": slug,
                "ref_wav": os.path.join(VOXCPM_REF_DIR, fn),
                "prompt_text": prompt_text,
                "cfg_value": 2.0,
                "steps": get_voxcpm_config()["steps"],
                "lang": "multi",
            })
    return out


def save_voxcpm_reference(name, audio_bytes, prompt_text=""):
    """Save a normalized 16k/24k mono WAV reference clip for VoxCPM zero-shot voice cloning."""
    from . import audio as A
    import subprocess
    os.makedirs(VOXCPM_REF_DIR, exist_ok=True)
    slug = _slug(name)
    out_wav = os.path.join(VOXCPM_REF_DIR, f"{slug}.wav")
    tmp_in = out_wav + ".upload"
    with open(tmp_in, "wb") as f:
        f.write(audio_bytes)
    try:
        cmd = [A.ffmpeg_exe(), "-y", "-v", "error", "-i", tmp_in, "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", out_wav]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not os.path.isfile(out_wav):
            raise ValueError(f"Could not convert reference audio to WAV: {res.stderr.strip()}")
    finally:
        if os.path.exists(tmp_in):
            os.remove(tmp_in)
    meta = {"name": (name or slug).strip(), "prompt_text": (prompt_text or "").strip()}
    with open(os.path.join(VOXCPM_REF_DIR, f"{slug}.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return {"id": f"voxcpm:ref:{slug}", "name": f"VoxCPM Clone: {meta['name']}", "slug": slug}


def get_voxcpm_server_info(url=None, timeout=0.6):
    """Query `/health` for readiness and native model sample rate."""
    base = (url or get_voxcpm_config()["url"]).rstrip("/")
    for path in ("/health", "/v1/models"):
        try:
            req = urllib.request.Request(base + path, headers={"User-Agent": "StandupStudio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
                    if isinstance(data, dict):
                        return dict(data, ready=True)
                    return {"ready": True}
        except Exception:
            continue
    return {"ready": False}


def is_voxcpm_ready(url=None, timeout=0.6):
    """Verify an actual VoxCPM HTTP server responds with HTTP 200 on `/health` or `/v1/models`."""
    return bool(get_voxcpm_server_info(url=url, timeout=timeout).get("ready"))


def chunk_hindi_sentences(text, max_sentences=3, max_chars=320):
    """Group Hindi/English text cleanly at sentence boundaries without splitting words or punctuation."""
    clean = re.sub(r"\s+", " ", _TAG_STRIP_RE.sub("", text or "")).strip()
    if not clean:
        return []
    sents = [s.strip() for s in _SENT_SPLIT_RE.split(clean) if s and s.strip()]
    if not sents:
        return [clean]
    chunks, cur, count = [], "", 0
    for sent in sents:
        cand = f"{cur} {sent}".strip() if cur else sent
        if cur and (count >= max_sentences or len(cand) > max_chars):
            chunks.append(cur)
            cur, count = sent, 1
        else:
            cur, count = cand, count + 1
    if cur:
        chunks.append(cur)
    return chunks


def _decode_wav_bytes(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        if nch > 1:
            pcm = pcm.reshape(-1, nch).mean(axis=1).astype(np.int16)
    return sr, pcm


def _read_b64_cached(path):
    st = os.stat(path)
    key = f"{path}:{int(st.st_mtime_ns)}:{st.st_size}"
    cached = _REF_B64_CACHE.get(key)
    if cached is None:
        with open(path, "rb") as f:
            cached = base64.b64encode(f.read()).decode("ascii")
        _REF_B64_CACHE[key] = cached
    return cached


class _TransientVoxError(RuntimeError):
    """Retryable HTTP 5xx / transport error from local VoxCPM server."""


def _post_json(base, endpoint, body_bytes, timeout=240):
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme == "http" and parsed.hostname:
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=timeout)
        try:
            full_path = (parsed.path.rstrip("/") + endpoint) or endpoint
            conn.request(
                "POST",
                full_path,
                body=body_bytes,
                headers={"Content-Type": "application/json", "User-Agent": "StandupStudio/1.0"},
            )
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status == 404:
                raise urllib.error.HTTPError(base + endpoint, 404, "Not Found", resp.headers, None)
            if resp.status >= 500:
                detail = raw.decode("utf-8", errors="replace")
                raise _TransientVoxError(f"VoxCPM server error ({resp.status}): {detail[:240]}")
            if resp.status >= 400:
                detail = raw.decode("utf-8", errors="replace")
                raise ValueError(f"VoxCPM server error ({resp.status}): {detail[:240]}")
            return raw
        finally:
            conn.close()
    req = urllib.request.Request(
        base + endpoint,
        data=body_bytes,
        headers={"Content-Type": "application/json", "User-Agent": "StandupStudio/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise
        detail = e.read().decode("utf-8", errors="replace")
        if e.code >= 500:
            raise _TransientVoxError(f"VoxCPM server error ({e.code}): {detail[:240]}")
        raise ValueError(f"VoxCPM server error ({e.code}): {detail[:240]}")


def voxcpm_synthesize(
    text,
    voice_meta,
    speed_scale=1.0,
    url=None,
    emotion=None,
    seed=None,
    ref_wav_override=None,
    chunk_by_sentence=False,
    max_retries=2,
):
    """Synthesize speech from a local/LAN VoxCPM server via OpenAI `/v1/audio/speech` or `/synthesize`."""
    cfg = get_voxcpm_config()
    base = (url or cfg["url"]).rstrip("/")
    rate_speed = round(1.0 / max(0.5, float(speed_scale or 1.0)), 3)
    spoken = re.sub(r"\s+", " ", _TAG_STRIP_RE.sub("", text or "")).strip()
    if not spoken:
        return 48000 if "VoxCPM2" in cfg.get("model", "") else 16000, np.zeros(0, dtype=np.int16)

    steps = int(voice_meta.get("steps") or cfg.get("steps") or DEFAULT_VOXCPM_STEPS)
    if seed is None:
        seed = int(hashlib.sha256((voice_meta.get("id") or voice_meta.get("voice") or "default").encode()).hexdigest()[:8], 16)

    payload = {
        "model": cfg["model"],
        "input": spoken,
        "text": spoken,
        "voice": voice_meta.get("voice", "default"),
        "speed": rate_speed,
        "response_format": "wav",
        "cfg_value": float(voice_meta.get("cfg_value", 2.0)),
        "inference_timesteps": steps,
        "seed": int(seed),
        "use_continuation": False,
        "chunk_by_sentence": bool(chunk_by_sentence),
    }
    if emotion:
        payload["emotion"] = str(emotion).strip().lower()

    ref_wav = ref_wav_override or voice_meta.get("ref_wav")
    if ref_wav and os.path.isfile(ref_wav):
        payload["prompt_wav_b64"] = _read_b64_cached(ref_wav)
        payload["prompt_wav_path"] = ref_wav
        if voice_meta.get("prompt_text"):
            payload["prompt_text"] = voice_meta["prompt_text"]

    body = json.dumps(payload).encode("utf-8")
    last_err = None
    for attempt in range(max_retries + 1):
        for endpoint in ("/v1/audio/speech", "/synthesize"):
            try:
                wav_bytes = _post_json(base, endpoint, body, timeout=240)
                if not wav_bytes or wav_bytes[:4] != b"RIFF":
                    raise ValueError(f"VoxCPM server at {base}{endpoint} did not return WAV audio.")
                return _decode_wav_bytes(wav_bytes)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    last_err = f"{endpoint} -> 404"
                    continue
                raise
            except _TransientVoxError as e:
                last_err = str(e)
                break
            except ValueError:
                raise
            except Exception as e:
                last_err = str(e)
                continue
        if attempt < max_retries:
            time.sleep(0.2 * (attempt + 1))

    raise ValueError(
        f"Local VoxCPM server is not reachable at {base} ({last_err}). "
        f"Start run_voxcpm_server.bat (or VoxCPM.cpp voxcpm-server), or change the server URL in VoxCPM Settings."
    )
