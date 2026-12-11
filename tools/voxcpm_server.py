"""Isolated Local VoxCPM HTTP Server (requires Python 3.10-3.12 + voxcpm + torch).

Exposes `/health`, `/v1/audio/speech` (OpenAI-compatible) and `/synthesize` for Standup Studio.
Run via `run_voxcpm_server.bat` so Standup Studio's Python 3.14 .venv remains untouched.
"""
import argparse
import base64
import io
import os
import tempfile
import wave

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

app = FastAPI(title="Standup Studio Local VoxCPM Server")
_MODEL = None
_MODEL_ID = "openbmb/VoxCPM2"


class SpeechRequest(BaseModel):
    model: str = "openbmb/VoxCPM2"
    input: str = ""
    text: str = ""
    voice: str = "default"
    speed: float = 1.0
    cfg_value: float = 2.0
    inference_timesteps: int = 10
    prompt_wav_path: str | None = None
    prompt_wav_b64: str | None = None
    prompt_text: str | None = None


def _get_model():
    global _MODEL
    if _MODEL is None:
        try:
            import torch
            from voxcpm import VoxCPM
        except ImportError as e:
            raise RuntimeError(
                f"voxcpm / torch not installed in this Python environment ({e}). "
                f"Use Python 3.10-3.12 and run: pip install voxcpm torch fastapi uvicorn"
            )
        has_cuda = torch.cuda.is_available()
        device = "cuda" if has_cuda else "cpu"
        print(f"[VoxCPM Server] Loading {_MODEL_ID} on {device}...")
        _MODEL = VoxCPM.from_pretrained(
            _MODEL_ID,
            load_denoiser=False,
            device=device,
            optimize=has_cuda,
        )
        print("[VoxCPM Server] Model loaded and ready!")
    return _MODEL


def _wav_bytes(samples, sr):
    pcm = np.clip(np.asarray(samples, dtype=np.float32) * 32767.0, -32767, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


@app.get("/health")
@app.get("/v1/models")
def health():
    return {"status": "ok", "model": _MODEL_ID, "loaded": _MODEL is not None}


@app.post("/v1/audio/speech")
@app.post("/synthesize")
def synthesize(req: SpeechRequest):
    spoken = (req.input or req.text or "").strip()
    if not spoken:
        raise HTTPException(400, "Empty input text.")
    model = _get_model()

    tmp_ref = None
    ref_path = None
    try:
        if req.prompt_wav_b64:
            raw = base64.b64decode(req.prompt_wav_b64)
            fd, tmp_ref = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            with open(tmp_ref, "wb") as f:
                f.write(raw)
            ref_path = tmp_ref
        elif req.prompt_wav_path and os.path.isfile(req.prompt_wav_path):
            ref_path = req.prompt_wav_path

        has_pt = bool(ref_path and (req.prompt_text or "").strip())
        wav = model.generate(
            text=spoken,
            prompt_wav_path=ref_path if has_pt else None,
            prompt_text=req.prompt_text.strip() if has_pt else None,
            reference_wav_path=ref_path if ref_path else None,
            cfg_value=float(req.cfg_value or 2.0),
            inference_timesteps=int(req.inference_timesteps or 10),
            normalize=True,
        )
        sr = getattr(getattr(model, "tts_model", None), "sample_rate", 44100)
        return Response(content=_wav_bytes(wav, sr), media_type="audio/wav")
    finally:
        if tmp_ref and os.path.exists(tmp_ref):
            os.remove(tmp_ref)


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7865)
    parser.add_argument("--model", default=os.environ.get("STUDIO_VOXCPM_MODEL", "openbmb/VoxCPM2"))
    args = parser.parse_args()
    _MODEL_ID = args.model
    print(f"[VoxCPM Server] Listening on http://{args.host}:{args.port} (model={_MODEL_ID})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
