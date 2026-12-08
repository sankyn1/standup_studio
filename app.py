"""Standup Studio - local web app. Run:  python app.py  (or use run.bat / run.sh)"""
import json, os, re, shutil, socket, subprocess, threading, time, uuid, webbrowser

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from studio import audio as A
from studio.expressions import FALLBACK, resolve
from studio.character import list_characters, Character
from studio.config import CHAR_DIR, FONT_DIR, OUT_DIR, ROOT
from studio.maker_api import make_router
from studio.pipeline import analyze, speak
from studio.render import render_video
from studio import tts

WEB_DIR = os.path.join(ROOT, "web")
UPLOAD_DIR = os.path.join(OUT_DIR, ".uploads")
THUMB_DIR = os.path.join(OUT_DIR, ".thumbs")
EXAMPLE_AUDIO = os.path.join(ROOT, "examples", "panchayat_notice_period.mp3")
EXAMPLE_SCRIPT = os.path.join(ROOT, "examples", "panchayat_notice_period.txt")
EXAMPLE_HINDI = os.path.join(ROOT, "examples", "panchayat_office_roast_hindi.txt")
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"}

app = FastAPI(title="Standup Studio", docs_url=None, redoc_url=None)

JOBS = {}                        # job id -> state dict
RENDER_LOCK = threading.Lock()   # one render at a time; the others wait their turn
app.include_router(make_router(RENDER_LOCK))
SPEAK_LOCK = threading.Lock()    # the voice models are shared, so one script is read at a time


def _default_workers():
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def _character(char_id):
    if char_id not in list_characters():
        raise HTTPException(400, "Unknown character.")
    return Character(char_id)


def _audio_path(audio_id):
    if not re.fullmatch(r"[0-9a-f]{32}\.[a-z0-9]+", audio_id or ""):
        raise HTTPException(400, "Add the audio and analyze it first.")
    path = os.path.join(UPLOAD_DIR, audio_id)
    if not os.path.exists(path):
        raise HTTPException(400, "That audio is no longer available. Add it again and re-analyze.")
    return path


def _video_path(name):
    path = os.path.join(OUT_DIR, name)
    if os.path.basename(name) != name or not name.lower().endswith(".mp4") or not os.path.isfile(path):
        raise HTTPException(404, "Video not found.")
    return path


# ------------------------------------------------------------------ setup data
@app.get("/api/config")
def config():
    chars = []
    for cid in list_characters():
        ch = Character(cid)
        chars.append({"id": cid, "name": ch.name, "expressions": ch.names()})
    script, hindi = _read_text(EXAMPLE_SCRIPT), _read_text(EXAMPLE_HINDI)
    voices = [dict(v, ready=tts.is_ready(v["id"]), size_mb=(115 if v.get("engine") == "kokoro" else 60))
              for v in tts.VOICES]
    return {"characters": chars, "fallback": FALLBACK, "default_workers": _default_workers(),
            "has_example": os.path.exists(EXAMPLE_AUDIO) and bool(script), "example_script": script,
            "example_hindi": hindi, "voices": voices}


def _read_text(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


@app.get("/api/characters/{char_id}/{expression}")
def character_image(char_id: str, expression: str):
    ch = _character(char_id)
    if expression not in ch.expressions:
        raise HTTPException(404, "Unknown expression.")
    return FileResponse(os.path.join(CHAR_DIR, char_id, ch.expressions[expression]["file"]))


@app.get("/api/example-audio")
def example_audio():
    if not os.path.exists(EXAMPLE_AUDIO):
        raise HTTPException(404, "No example audio.")
    return FileResponse(EXAMPLE_AUDIO, media_type="audio/mpeg", filename=os.path.basename(EXAMPLE_AUDIO))


# ------------------------------------------------------------------ analyze
@app.post("/api/analyze")
def do_analyze(audio: UploadFile = File(...), script: str = Form(""), character: str = Form(...),
               mode: str = Form("pauses"), max_chars: int = Form(46), whisper_model: str = Form("small"),
               language: str = Form("hi")):
    ch = _character(character)
    ext = os.path.splitext(audio.filename or "")[1].lower()
    if ext not in AUDIO_EXTS:
        raise HTTPException(400, "Use an audio file such as mp3 or wav.")
    if not script.strip():
        raise HTTPException(400, "Paste the script you used to make the audio.")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex + ext
    path = os.path.join(UPLOAD_DIR, audio_id)
    with open(path, "wb") as f:
        shutil.copyfileobj(audio.file, f)
    try:
        chunks, timing, notes, dur = analyze(path, script, character, mode, max(24, min(70, max_chars)),
                                             whisper_model, language)
    except Exception as e:
        os.remove(path)
        raise HTTPException(400, str(e))
    return _captions_reply(ch, audio_id, chunks, timing, notes, dur)


def _captions_reply(ch, audio_id, chunks, timing, notes, dur):
    rows = [{"text": c["text"], "start": round(t[0], 2), "end": round(t[1], 2), "expr": c["expr"]}
            for c, t in zip(chunks, timing)]
    return {"audio_id": audio_id, "rows": rows, "duration": round(dur, 2), "notes": notes,
            "expressions": ch.names()}


@app.post("/api/speak")
def do_speak(script: str = Form(""), character: str = Form(...), voice: str = Form(...),
             speed: str = Form("normal"), max_chars: int = Form(46)):
    ch = _character(character)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex + ".wav"
    path = os.path.join(UPLOAD_DIR, audio_id)
    try:
        with SPEAK_LOCK:
            chunks, timing, notes, dur = speak(script, character, voice, speed, path, max(24, min(70, max_chars)))
    except Exception as e:
        if os.path.exists(path):
            os.remove(path)
        raise HTTPException(400, str(e))
    return _captions_reply(ch, audio_id, chunks, timing, notes, dur)


@app.get("/api/audio/{audio_id}")
def audio_file(audio_id: str):
    try:
        return FileResponse(_audio_path(audio_id))
    except HTTPException:
        raise HTTPException(404, "That audio is no longer available.")


# ------------------------------------------------------------------ render
class Row(BaseModel):
    text: str = ""
    start: float
    end: float
    expr: str = ""


class RenderRequest(BaseModel):
    audio_id: str
    audio_name: str = "video"
    character: str
    rows: list[Row]
    preview: bool = False
    sign: str = ""
    spoiler: str = ""
    end_text: str = ""
    tail: float = 2.4
    offset: float = 0.0
    workers: int | None = None
    stage_fx: bool = True
    auto_laugh: bool = True
    laugh_volume: float = 0.42
    aspect: str = "9:16"
    bg_style: str = "brick"
    lighting: str = "club"
    audience_type: str = "cheering"
    audience_pos: str = "bottom"
    watermark_on: bool = True
    watermark_name: str = "Mic Down"
    watermark_handle: str = "@micd.own"
    watermark_pos: str = "top-right"
    watermark_opacity: float = 0.78


def _rows_to_inputs(rows, character, offset):
    valid = set(Character(character).names())
    chunks, timing = [], []
    for n, r in enumerate(rows, 1):
        text = r.text.strip()
        if not text:
            continue
        s, e = r.start + offset, r.end + offset
        if e <= s:
            raise HTTPException(400, f"Caption {n}: End must be after Start.")
        ex = r.expr.strip().lower()
        chunks.append({"text": text, "expr": resolve(ex, valid)})
        timing.append([max(0.0, s), e])
    if not chunks:
        raise HTTPException(400, "There are no captions. Analyze the audio first.")
    for i in range(1, len(timing)):     # keep captions in order with no gaps
        if timing[i][0] < timing[i - 1][0]:
            raise HTTPException(400, f"Caption {i + 1} starts before caption {i}. Fix the Start times.")
        timing[i - 1][1] = timing[i][0]
    return chunks, timing


def _run_job(job, req, audio_path, chunks, timing):
    with RENDER_LOCK:
        job.update(status="running", message="Starting")
        started = time.time()
        out = os.path.join(OUT_DIR, job["file"])
        try:
            aspect = req.aspect if req.aspect in ("9:16", "16:9") else "9:16"
            bg_style = req.bg_style if req.bg_style in ("brick", "curtain", "neon_brick", "minimal") else "brick"
            lighting = req.lighting if req.lighting in ("club", "warm", "neon", "none") else "club"
            audience_type = req.audience_type if req.audience_type in ("cheering", "subtle", "none") else "cheering"
            audience_pos = req.audience_pos if req.audience_pos in ("bottom", "sides", "low") else "bottom"
            wm_pos = req.watermark_pos if req.watermark_pos in ("top-left", "top-right", "bottom-left", "bottom-right", "center-top") else "top-right"
            if not req.stage_fx:
                lighting, audience_type = "none", "none"
            render_video(audio_path, chunks, timing, req.character, out, tail=max(0.0, min(5.0, req.tail)),
                         end_text=req.end_text, sign_text=req.sign, spoiler_text=req.spoiler,
                         preview_seconds=(12 if req.preview else None),
                         workers=max(1, min(8, req.workers or _default_workers())),
                         stage_fx=req.stage_fx, auto_laugh=req.auto_laugh,
                         laugh_volume=max(0.0, min(1.0, req.laugh_volume)), aspect=aspect,
                         bg_style=bg_style, lighting=lighting, audience_type=audience_type,
                         audience_pos=audience_pos, watermark_on=req.watermark_on,
                         watermark_name=req.watermark_name[:40], watermark_handle=req.watermark_handle[:40],
                         watermark_pos=wm_pos, watermark_opacity=max(0.2, min(1.0, req.watermark_opacity)),
                         progress=lambda f, m="": job.update(progress=float(f), message=m))
            meta = {"character": Character(req.character).name, "preview": req.preview, "title": job["title"]}
            with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False)
            job.update(status="done", progress=1.0, message="Done", seconds=round(time.time() - started))
        except Exception as e:
            job.update(status="error", message=str(e))


@app.post("/api/render")
def do_render(req: RenderRequest):
    _character(req.character)
    audio_path = _audio_path(req.audio_id)
    chunks, timing = _rows_to_inputs(req.rows, req.character, req.offset)
    stem = os.path.splitext(os.path.basename(req.audio_name))[0]
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)[:40].strip("._") or "video"
    job_id = uuid.uuid4().hex
    file = f"{safe}{'_preview' if req.preview else ''}_{time.strftime('%Y%m%d-%H%M%S')}_{job_id[:4]}.mp4"
    job = {"id": job_id, "status": "queued", "progress": 0.0, "message": "Waiting for the current render",
           "file": file, "title": stem or "video", "preview": req.preview, "created": time.time()}
    JOBS[job_id] = job
    threading.Thread(target=_run_job, args=(job, req, audio_path, chunks, timing), daemon=True).start()
    return job


@app.get("/api/jobs/active")
def active_job():
    live = [j for j in JOBS.values() if j["status"] in ("queued", "running")]
    return {"job": max(live, key=lambda j: j["created"]) if live else None}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "That render is not known. The app may have restarted.")
    return JOBS[job_id]


# ------------------------------------------------------------------ library
def _duration(path):
    err = subprocess.run([A.ffmpeg_exe(), "-i", path], capture_output=True, text=True, errors="replace").stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else None


_DURATIONS = {}   # (name, mtime) -> seconds


@app.get("/api/videos")
def videos():
    items = []
    if os.path.isdir(OUT_DIR):
        for name in os.listdir(OUT_DIR):
            path = os.path.join(OUT_DIR, name)
            if not name.lower().endswith(".mp4") or name.endswith(".part.mp4") or not os.path.isfile(path):
                continue
            st = os.stat(path)
            meta = {}
            try:
                with open(os.path.splitext(path)[0] + ".json", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
            key = (name, st.st_mtime)
            if key not in _DURATIONS:
                _DURATIONS[key] = _duration(path)
            items.append({"name": name, "title": meta.get("title") or os.path.splitext(name)[0],
                          "character": meta.get("character"), "preview": meta.get("preview", "_preview" in name),
                          "size": st.st_size, "created": st.st_mtime, "duration": _DURATIONS[key]})
    items.sort(key=lambda v: v["created"], reverse=True)
    return {"videos": items, "folder": OUT_DIR}


@app.get("/videos/{name}")
def video_file(name: str, download: bool = False):
    path = _video_path(name)
    return FileResponse(path, media_type="video/mp4", filename=name if download else None)


@app.get("/api/videos/{name}/thumb")
def video_thumb(name: str):
    path = _video_path(name)
    os.makedirs(THUMB_DIR, exist_ok=True)
    thumb = os.path.join(THUMB_DIR, name + ".jpg")
    if not os.path.exists(thumb) or os.path.getmtime(thumb) < os.path.getmtime(path):
        subprocess.run([A.ffmpeg_exe(), "-v", "error", "-y", "-ss", "1", "-i", path, "-frames:v", "1",
                        "-vf", "scale=360:-2", thumb])
    if not os.path.exists(thumb):
        raise HTTPException(404, "No thumbnail.")
    return FileResponse(thumb, media_type="image/jpeg")


app.mount("/fonts", StaticFiles(directory=FONT_DIR), name="fonts")
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")


# ------------------------------------------------------------------ start-up
def _load_env(path):
    """Tiny .env reader (KEY=VALUE lines), no extra dependency."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _clean_old_uploads(days=7):
    if os.path.isdir(UPLOAD_DIR):
        for name in os.listdir(UPLOAD_DIR):
            path = os.path.join(UPLOAD_DIR, name)
            if time.time() - os.path.getmtime(path) > days * 86400:
                os.remove(path)


if __name__ == "__main__":
    import uvicorn

    _load_env(os.path.join(ROOT, ".env"))
    os.makedirs(OUT_DIR, exist_ok=True)
    _clean_old_uploads()
    port = int(os.environ.get("STUDIO_PORT") or "7860")
    print(f"[Standup Studio] laptop: http://localhost:{port}")
    try:
        print(f"[Standup Studio] phone on same Wi-Fi: http://{socket.gethostbyname(socket.gethostname())}:{port}")
    except Exception:
        pass
    print("[Standup Studio] No login: anyone who can reach these addresses can use the app.")
    if not os.environ.get("STUDIO_NO_BROWSER"):
        threading.Timer(1.2, webbrowser.open, [f"http://localhost:{port}"]).start()
    # 0.0.0.0 = reachable from this laptop's browser AND from a phone on the same Wi-Fi
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
