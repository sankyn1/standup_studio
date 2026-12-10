"""Local VoxCPM HTTP & reference-cloning adapter (supports VoxCPM.cpp, vLLM-Omni & local sidecar)."""
import base64
import io
import json
import os
import re
import urllib.error
import urllib.request
import wave
import numpy as np

from .config import VOICE_DIR

VOXCPM_CFG_PATH = os.path.join(VOICE_DIR, "voxcpm_config.json")
VOXCPM_REF_DIR = os.path.join(VOICE_DIR, "voxcpm_refs")
DEFAULT_VOXCPM_URL = "http://127.0.0.1:8080"

BUILTIN_VOXCPM_VOICES = [
    {
        "id": "voxcpm:default",
        "name": "VoxCPM Natural",
        "note": "Hindi & English · VoxCPM local",
        "engine": "voxcpm",
        "voice": "default",
        "cfg_value": 2.0,
        "steps": 10,
        "lang": "multi",
    },
    {
        "id": "voxcpm:expressive",
        "name": "VoxCPM Expressive",
        "note": "Hindi & English Comedy · VoxCPM local",
        "engine": "voxcpm",
        "voice": "expressive",
        "cfg_value": 2.4,
        "steps": 12,
        "lang": "multi",
    },
    {
        "id": "voxcpm:deep",
        "name": "VoxCPM Deep Narrator",
        "note": "Deep Storyteller · VoxCPM local",
        "engine": "voxcpm",
        "voice": "deep",
        "cfg_value": 1.8,
        "steps": 10,
        "lang": "multi",
    },
]


def _slug(name):
    return re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_-") or "custom_clone"


def get_voxcpm_config():
    cfg = {
        "url": os.environ.get("STUDIO_VOXCPM_URL") or DEFAULT_VOXCPM_URL,
        "model": os.environ.get("STUDIO_VOXCPM_MODEL") or "openbmb/VoxCPM2",
        "steps": 10,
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


def is_voxcpm_ready(url=None, timeout=0.6):
    """Quickly check whether a local/LAN VoxCPM HTTP server responds."""
    base = (url or get_voxcpm_config()["url"]).rstrip("/")
    for path in ("/health", "/v1/models", "/"):
        try:
            req = urllib.request.Request(base + path, headers={"User-Agent": "StandupStudio/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 500:
                    return True
        except urllib.error.HTTPError as e:
            if e.code < 500:
                return True
        except Exception:
            continue
    return False


def _decode_wav_bytes(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sr = w.getframerate()
        nch = w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        if nch > 1:
            pcm = pcm.reshape(-1, nch).mean(axis=1).astype(np.int16)
    return sr, pcm


def voxcpm_synthesize(text, voice_meta, speed_scale=1.0, url=None):
    """Synthesize speech from a local/LAN VoxCPM server via OpenAI `/v1/audio/speech` or `/synthesize`."""
    cfg = get_voxcpm_config()
    base = (url or cfg["url"]).rstrip("/")
    rate_speed = round(1.0 / max(0.5, float(speed_scale or 1.0)), 3)

    payload = {
        "model": cfg["model"],
        "input": text,
        "text": text,
        "voice": voice_meta.get("voice", "default"),
        "speed": rate_speed,
        "response_format": "wav",
        "cfg_value": float(voice_meta.get("cfg_value", 2.0)),
        "inference_timesteps": int(voice_meta.get("steps", cfg.get("steps", 10))),
    }
    ref_wav = voice_meta.get("ref_wav")
    if ref_wav and os.path.isfile(ref_wav):
        with open(ref_wav, "rb") as f:
            payload["prompt_wav_b64"] = base64.b64encode(f.read()).decode("ascii")
        payload["prompt_wav_path"] = ref_wav
        if voice_meta.get("prompt_text"):
            payload["prompt_text"] = voice_meta["prompt_text"]

    body = json.dumps(payload).encode("utf-8")
    last_err = None
    for endpoint in ("/v1/audio/speech", "/synthesize"):
        req = urllib.request.Request(
            base + endpoint,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "StandupStudio/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=240) as resp:
                wav_bytes = resp.read()
            if not wav_bytes or wav_bytes[:4] != b"RIFF":
                raise ValueError(f"VoxCPM server at {base}{endpoint} did not return WAV audio.")
            return _decode_wav_bytes(wav_bytes)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                last_err = f"{endpoint} -> 404"
                continue
            detail = e.read().decode("utf-8", errors="replace")
            raise ValueError(f"VoxCPM server error ({e.code}): {detail[:240]}")
        except Exception as e:
            last_err = str(e)
            continue

    raise ValueError(
        f"Local VoxCPM server is not reachable at {base} ({last_err}). "
        f"Start run_voxcpm_server.bat (or VoxCPM.cpp voxcpm-server), or change the server URL in VoxCPM Settings."
    )
