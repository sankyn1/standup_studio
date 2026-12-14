"""Isolated Local VoxCPM HTTP Server (requires Python 3.10-3.12 + voxcpm + torch).

Exposes `/health`, `/v1/audio/speech` (OpenAI-compatible), `/synthesize`, and `/synthesize_batch` for Standup Studio.
Optimized for CPU inference: physical-core thread tuning, serialized execution lock, SHA-256 prompt-cache reuse,
deterministic seed pinning, emotion delivery control without identity drift, and smooth audio assembly.
"""
import argparse
from collections import OrderedDict
import base64
import gc
import hashlib
import io
import os
import re
import tempfile
import threading
import time
import wave

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

app = FastAPI(title="Standup Studio Local VoxCPM Server")
_MODEL = None
_MODEL_ID = os.environ.get("STUDIO_VOXCPM_MODEL", "openbmb/VoxCPM2")
_MODEL_LOAD_LOCK = threading.Lock()
_GEN_LOCK = threading.Lock()
_PROMPT_CACHE: OrderedDict[tuple, dict] = OrderedDict()
_MAX_PROMPT_CACHE = 16
_THREADS_CONFIGURED = False

_DEFAULT_TIMESTEPS = max(4, min(30, int(os.environ.get("VOXCPM_DEFAULT_STEPS", "6"))))
_TAG_RE = re.compile(r"\[([^\]]+)\]")
_SENT_SPLIT_RE = re.compile(r"(?<=[।.!?…])\s+")

# Subtle delivery modulation only — keeps speaker reference + seed + timesteps consistent
_EMOTION_CFG_DELTA = {
    "deadpan": -0.15,
    "serious": -0.10,
    "calm": -0.10,
    "shock": 0.15,
    "shocked": 0.15,
    "confused": 0.05,
    "angry": 0.20,
    "smug": 0.00,
    "sarcastic": 0.05,
    "laugh": 0.10,
    "laughing": 0.10,
    "shrug": -0.05,
    "wink": 0.05,
    "teasing": 0.05,
    "sad": -0.10,
    "thinking": -0.05,
    "point": 0.10,
}


class SpeechRequest(BaseModel):
    model: str = "openbmb/VoxCPM2"
    input: str = ""
    text: str = ""
    voice: str = "default"
    speed: float = 1.0
    cfg_value: float = 2.0
    inference_timesteps: int = _DEFAULT_TIMESTEPS
    prompt_wav_path: str | None = None
    prompt_wav_b64: str | None = None
    prompt_text: str | None = None
    emotion: str | None = None
    seed: int | None = None
    use_continuation: bool = False
    chunk_by_sentence: bool = False
    sentences_per_chunk: int = 3
    max_chars_per_chunk: int = 320


def _configure_cpu_threads():
    global _THREADS_CONFIGURED
    if _THREADS_CONFIGURED:
        return 2, 1
    _THREADS_CONFIGURED = True
    import torch

    logical = os.cpu_count() or 2
    # On hyperthreaded dual/quad CPUs, intra_op matched to physical cores outperforms 2x HT threads.
    default_intra = max(1, min(4, logical // 2 if logical >= 4 else logical))
    intra = max(1, int(os.environ.get("VOXCPM_THREADS", str(default_intra))))
    interop = max(1, int(os.environ.get("VOXCPM_INTEROP_THREADS", "1")))
    torch.set_num_threads(intra)
    try:
        torch.set_num_interop_threads(interop)
    except RuntimeError:
        pass
    os.environ.setdefault("OMP_NUM_THREADS", str(intra))
    os.environ.setdefault("MKL_NUM_THREADS", str(intra))
    os.environ.setdefault("OPENBLAS_NUM_THREADS", str(intra))
    return intra, interop


def _get_model():
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    with _MODEL_LOAD_LOCK:
        if _MODEL is not None:
            return _MODEL
        try:
            import torch
            from voxcpm import VoxCPM
        except ImportError as e:
            raise RuntimeError(
                f"voxcpm / torch not installed in this Python environment ({e}). "
                f"Use Python 3.10-3.12 and run: pip install voxcpm torch fastapi uvicorn"
            )
        intra, interop = _configure_cpu_threads()
        has_cuda = torch.cuda.is_available()
        device = "cuda" if has_cuda else "cpu"
        t0 = time.perf_counter()
        print(f"[VoxCPM Server] Loading {_MODEL_ID} on {device} (threads={intra}, interop={interop})...")
        try:
            _MODEL = VoxCPM.from_pretrained(
                _MODEL_ID,
                load_denoiser=False,
                device=device,
                optimize=has_cuda,
                local_files_only=True,
            )
        except Exception:
            _MODEL = VoxCPM.from_pretrained(
                _MODEL_ID,
                load_denoiser=False,
                device=device,
                optimize=has_cuda,
                local_files_only=False,
            )
        # Pre-initialize text normalizer once & release temporary loader allocations
        if getattr(_MODEL, "text_normalizer", None) is None:
            try:
                from voxcpm.utils.text_normalize import TextNormalizer
                _MODEL.text_normalizer = TextNormalizer()
            except Exception:
                pass
        gc.collect()
        print(f"[VoxCPM Server] Model loaded in {time.perf_counter() - t0:.1f}s and ready!")
        return _MODEL


def _strip_tags_and_emotion(raw_text: str, explicit_emotion: str | None = None) -> tuple[str | None, str]:
    found_emo = explicit_emotion.strip().lower() if explicit_emotion else None
    if not raw_text:
        return found_emo, ""
    if not found_emo:
        for m in _TAG_RE.finditer(raw_text):
            tag = m.group(1).strip().lower()
            for key in _EMOTION_CFG_DELTA:
                if key in tag:
                    found_emo = key
                    break
            if found_emo:
                break
    cleaned = re.sub(r"\s+", " ", _TAG_RE.sub("", raw_text)).strip()
    return found_emo, cleaned


def chunk_sentences(text: str, max_sentences: int = 3, max_chars: int = 320) -> list[str]:
    """Split text cleanly at sentence boundaries without breaking words or punctuation."""
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return []
    sents = [s.strip() for s in _SENT_SPLIT_RE.split(text) if s and s.strip()]
    if not sents:
        return [text]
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


def _get_or_build_prompt_cache(model, wav_bytes: bytes | None, ref_path: str | None, prompt_text: str | None, use_continuation: bool):
    if wav_bytes is None and not ref_path:
        return None
    if wav_bytes is None and ref_path and os.path.isfile(ref_path):
        with open(ref_path, "rb") as f:
            wav_bytes = f.read()
    if not wav_bytes:
        return None
    pt = (prompt_text or "").strip() if use_continuation else ""
    mode = "cont" if (use_continuation and pt) else "ref"
    digest = hashlib.sha256(wav_bytes).hexdigest()
    key = (digest, mode, pt)
    if key in _PROMPT_CACHE:
        _PROMPT_CACHE.move_to_end(key)
        return _PROMPT_CACHE[key]

    tmp_file = None
    actual_path = ref_path
    try:
        if not (actual_path and os.path.isfile(actual_path)):
            fd, tmp_file = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            with open(tmp_file, "wb") as f:
                f.write(wav_bytes)
            actual_path = tmp_file

        if mode == "cont":
            cache = model.tts_model.build_prompt_cache(prompt_text=pt, prompt_wav_path=actual_path)
        else:
            cache = model.tts_model.build_prompt_cache(reference_wav_path=actual_path)
        _PROMPT_CACHE[key] = cache
        while len(_PROMPT_CACHE) > _MAX_PROMPT_CACHE:
            _PROMPT_CACHE.popitem(last=False)
        return cache
    finally:
        if tmp_file and os.path.exists(tmp_file):
            try:
                os.remove(tmp_file)
            except OSError:
                pass


def _effective_seed(req: SpeechRequest) -> int:
    if req.seed is not None:
        return int(req.seed) & 0x7FFFFFFF
    h = hashlib.sha256(f"{req.voice or 'default'}:{bool(req.prompt_wav_b64 or req.prompt_wav_path)}".encode()).hexdigest()
    return int(h[:8], 16)


def _generate_one(model, text: str, prompt_cache: dict | None, base_cfg: float, emotion: str | None,
                  timesteps: int, seed: int, max_retries: int = 2) -> np.ndarray:
    import torch

    delta = _EMOTION_CFG_DELTA.get(emotion or "", 0.0)
    cfg = max(1.6, min(2.35, float(base_cfg) + delta))
    norm_text = text
    if getattr(model, "text_normalizer", None) is not None:
        norm_text = model.text_normalizer.normalize(text)
    norm_text = re.sub(r"\s+", " ", norm_text.replace("\n", " ")).strip()

    last_err = None
    for attempt in range(max_retries + 1):
        try:
            torch.manual_seed(seed)
            wav_t, _, _ = next(model.tts_model._generate_with_prompt_cache(
                target_text=norm_text,
                prompt_cache=prompt_cache,
                min_len=2,
                max_len=2000,
                inference_timesteps=int(timesteps),
                cfg_value=cfg,
                retry_badcase=True,
            ))
            return np.asarray(wav_t.squeeze(0).cpu().numpy(), dtype=np.float32)
        except Exception as e:
            last_err = e
            if attempt >= max_retries:
                raise
            time.sleep(0.15 * (attempt + 1))
    raise last_err  # pragma: no cover


def _stitch_chunks(pieces: list[np.ndarray], sr: int) -> np.ndarray:
    """Match chunk loudness consistently and crossfade seams smoothly with short natural breaths."""
    valid = [p for p in pieces if len(p) > 0]
    if not valid:
        return np.zeros(0, dtype=np.float32)
    if len(valid) == 1:
        return valid[0]

    target_rms = float(np.sqrt(np.mean(valid[0] ** 2))) or 0.05
    target_rms = max(0.03, min(0.11, target_rms))
    xfade = max(1, int(0.015 * sr))
    pause = np.zeros(int(0.12 * sr), dtype=np.float32)

    normalized = []
    for p in valid:
        rms = float(np.sqrt(np.mean(p ** 2)))
        if rms > 1e-4:
            gain = max(0.65, min(1.6, target_rms / rms))
            p = np.clip(p * gain, -0.96, 0.96)
        normalized.append(p)

    out = normalized[0]
    for nxt in normalized[1:]:
        out = np.concatenate([out, pause])
        if len(out) > xfade and len(nxt) > xfade:
            fade_out = np.linspace(1.0, 0.0, xfade, dtype=np.float32)
            fade_in = np.linspace(0.0, 1.0, xfade, dtype=np.float32)
            out[-xfade:] = out[-xfade:] * fade_out + nxt[:xfade] * fade_in
            out = np.concatenate([out, nxt[xfade:]])
        else:
            out = np.concatenate([out, nxt])
    return out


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
    sr = getattr(getattr(_MODEL, "tts_model", None), "sample_rate", 48000 if "VoxCPM2" in _MODEL_ID else 16000)
    return {
        "status": "ok",
        "model": _MODEL_ID,
        "loaded": _MODEL is not None,
        "sample_rate": sr,
        "default_steps": _DEFAULT_TIMESTEPS,
        "cached_voices": len(_PROMPT_CACHE),
    }


@app.post("/v1/audio/speech")
@app.post("/synthesize")
def synthesize(req: SpeechRequest):
    raw_spoken = (req.input or req.text or "").strip()
    emotion, spoken = _strip_tags_and_emotion(raw_spoken, req.emotion)
    if not spoken:
        raise HTTPException(400, "Empty input text.")
    model = _get_model()

    wav_bytes = base64.b64decode(req.prompt_wav_b64) if req.prompt_wav_b64 else None
    ref_path = req.prompt_wav_path if (req.prompt_wav_path and os.path.isfile(req.prompt_wav_path)) else None
    steps = max(4, min(30, int(req.inference_timesteps or _DEFAULT_TIMESTEPS)))
    base_cfg = float(req.cfg_value or 2.0)
    seed = _effective_seed(req)

    with _GEN_LOCK:
        prompt_cache = _get_or_build_prompt_cache(model, wav_bytes, ref_path, req.prompt_text, bool(req.use_continuation))
        sr = getattr(getattr(model, "tts_model", None), "sample_rate", 48000)
        if req.chunk_by_sentence and len(spoken) > req.max_chars_per_chunk:
            groups = chunk_sentences(spoken, max_sentences=max(1, req.sentences_per_chunk), max_chars=max(80, req.max_chars_per_chunk))
        else:
            groups = [spoken]

        # If zero-shot (no ref clip) spans multiple sentence groups, anchor Chunk 1's voice for Chunks 2..N
        anchor_tmp = None
        try:
            pieces = []
            for idx, g_txt in enumerate(groups):
                wav_arr = _generate_one(model, g_txt, prompt_cache, base_cfg, emotion, steps, seed)
                pieces.append(wav_arr)
                if idx == 0 and prompt_cache is None and len(groups) > 1 and len(wav_arr) >= int(sr * 0.6):
                    fd, anchor_tmp = tempfile.mkstemp(suffix=".wav")
                    os.close(fd)
                    with open(anchor_tmp, "wb") as af:
                        af.write(_wav_bytes(wav_arr[:int(sr * 6.0)], sr))
                    prompt_cache = _get_or_build_prompt_cache(model, None, anchor_tmp, None, False)
            full_wav = _stitch_chunks(pieces, sr)
        finally:
            if anchor_tmp and os.path.exists(anchor_tmp):
                try:
                    os.remove(anchor_tmp)
                except OSError:
                    pass

    return Response(content=_wav_bytes(full_wav, sr), media_type="audio/wav")


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7865)
    parser.add_argument("--model", default=os.environ.get("STUDIO_VOXCPM_MODEL", "openbmb/VoxCPM2"))
    args = parser.parse_args()
    _MODEL_ID = args.model
    _configure_cpu_threads()
    print(f"[VoxCPM Server] Listening on http://{args.host}:{args.port} (model={_MODEL_ID}, steps={_DEFAULT_TIMESTEPS})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
