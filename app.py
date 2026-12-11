"""Standup Studio - local web app. Run:  python app.py  (or use run.bat / run.sh)"""
import json, os, re, shutil, socket, subprocess, threading, time, uuid, webbrowser

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from studio import audio as A
from studio.expressions import FALLBACK, resolve
from studio.character import list_characters, Character
from studio.config import CHAR_DIR, FONT_DIR, OUT_DIR, ROOT
from studio.maker_api import make_router
from studio.cinema_api import make_cinema_router
from studio.pipeline import analyze, speak, speak_dialogue
from studio.render import render_video
from studio import movie as MV
from studio.movie_parse import AI_MOVIE_PROMPT, parse_movie_script
from studio.vector_char import list_movie_characters, load_movie_character
from studio.vector_rig import pose_at, render_vector_actor
from studio import tts
from studio import voxcpm_bridge as VOXCPM
from studio import ai_prompts as AP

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


app.include_router(make_cinema_router(JOBS, RENDER_LOCK, SPEAK_LOCK, _default_workers))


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
    vcfg = VOXCPM.get_voxcpm_config()
    vox_online = VOXCPM.is_voxcpm_ready(vcfg["url"], timeout=0.35)
    voices = []
    for v in tts.all_voices():
        eng = v.get("engine")
        rdy = vox_online if eng == "voxcpm" else tts.is_ready(v["id"])
        sz = 0 if eng == "voxcpm" else (115 if eng == "kokoro" else 60)
        voices.append(dict(v, ready=rdy, size_mb=sz))
    return {"characters": chars, "fallback": FALLBACK, "default_workers": _default_workers(),
            "has_example": os.path.exists(EXAMPLE_AUDIO) and bool(script), "example_script": script,
            "example_hindi": hindi, "voices": voices, "voxcpm": dict(vcfg, ready=vox_online)}


class VoxcpmConfigReq(BaseModel):
    url: str | None = None
    model: str | None = None
    steps: int | None = None


@app.get("/api/voices/voxcpm")
def get_voxcpm_status():
    cfg = VOXCPM.get_voxcpm_config()
    ready = VOXCPM.is_voxcpm_ready(cfg["url"], timeout=0.8)
    return dict(cfg, ready=ready, voices=VOXCPM.list_voxcpm_voices())


@app.post("/api/voices/voxcpm")
def update_voxcpm_config(req: VoxcpmConfigReq):
    try:
        cfg = VOXCPM.save_voxcpm_config(url=req.url, model=req.model, steps=req.steps)
        ready = VOXCPM.is_voxcpm_ready(cfg["url"], timeout=1.0)
        return dict(cfg, ready=ready, voices=VOXCPM.list_voxcpm_voices())
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/voices/voxcpm/clone")
async def clone_voxcpm_voice(
    file: UploadFile = File(...),
    name: str = Form("Custom Voice"),
    prompt_text: str = Form(""),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty reference audio file.")
    try:
        created = VOXCPM.save_voxcpm_reference(name, raw, prompt_text=prompt_text)
        cfg = VOXCPM.get_voxcpm_config()
        ready = VOXCPM.is_voxcpm_ready(cfg["url"], timeout=0.5)
        voices = [dict(v, ready=(ready if v.get("engine") == "voxcpm" else tts.is_ready(v["id"])),
                       size_mb=(0 if v.get("engine") == "voxcpm" else (115 if v.get("engine") == "kokoro" else 60)))
                  for v in tts.all_voices()]
        return {"created": created, "voices": voices}
    except ValueError as e:
        raise HTTPException(400, str(e))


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


def _job_view(job: dict) -> dict:
    """Return a JSON-safe snapshot of a job with live elapsed_seconds and smoothed eta_seconds."""
    now = time.time()
    status = job.get("status", "queued")
    started = job.get("started") or job.get("created") or now
    elapsed = max(0.0, now - started) if status in ("running", "done") else 0.0
    p = max(0.0, min(1.0, float(job.get("progress") or 0.0)))
    eta_sec = None

    if status == "done":
        eta_sec = 0
        if job.get("seconds") is not None:
            elapsed = float(job["seconds"])
    elif status == "running" and p >= 0.01 and elapsed >= 0.35 and p < 0.999:
        prev_p = job.get("_eta_p")
        prev_t = job.get("_eta_t")
        rate = job.get("_eta_rate")
        if prev_p is None or p < prev_p:
            job["_eta_p"] = p
            job["_eta_t"] = now
            job["_eta_rate"] = p / elapsed
        else:
            dp = p - prev_p
            dt = now - (prev_t or now)
            overall = p / elapsed
            if dp >= 0.004 and dt >= 0.2:
                blended = 0.65 * overall + 0.35 * (dp / dt)
                rate = blended if rate is None else (0.5 * rate + 0.5 * blended)
                job["_eta_rate"] = rate
                job["_eta_p"] = p
                job["_eta_t"] = now
            elif rate is None:
                rate = overall
                job["_eta_rate"] = rate
        use_rate = job.get("_eta_rate") or (p / elapsed)
        if use_rate > 1e-6:
            since_tick = max(0.0, now - (job.get("_eta_t") or now))
            rem = max(0.0, ((1.0 - p) / use_rate) - since_tick * 0.85)
            eta_sec = max(1, int(round(rem)))

    out = {k: v for k, v in job.items() if not k.startswith("_")}
    out["elapsed_seconds"] = round(elapsed, 1)
    out["eta_seconds"] = eta_sec
    return out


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


def _run_speak_job(job, script, character, voice, speed, max_chars):
    started = time.time()
    job.update(status="running", message="Waiting to synthesize audio", started=started)
    ch = _character(character)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex + ".wav"
    path = os.path.join(UPLOAD_DIR, audio_id)
    try:
        with SPEAK_LOCK:
            started = time.time()
            job.update(started=started, progress=0.01, message="Loading voice...")
            chunks, timing, notes, dur = speak(
                script, character, voice, speed, path, max_chars,
                progress=lambda f, m="": job.update(progress=float(f), message=m),
            )
        job.update(
            status="done", progress=1.0, message="Audio ready",
            seconds=round(time.time() - started, 1),
            result=_captions_reply(ch, audio_id, chunks, timing, notes, dur),
        )
    except Exception as e:
        if os.path.exists(path):
            os.remove(path)
        job.update(status="error", message=str(e))


@app.post("/api/speak/job")
def do_speak_job(script: str = Form(""), character: str = Form(...), voice: str = Form(...),
                 speed: str = Form("normal"), max_chars: int = Form(46)):
    _character(character)
    job_id = uuid.uuid4().hex
    job = {
        "id": job_id, "kind": "audio", "status": "queued", "progress": 0.0,
        "message": "Queued audio synthesis", "title": "audio", "created": time.time(),
    }
    JOBS[job_id] = job
    threading.Thread(
        target=_run_speak_job,
        args=(job, script, character, voice, speed, max(24, min(70, max_chars))),
        daemon=True,
    ).start()
    return _job_view(job)


class CastMember(BaseModel):
    char: str
    voice: str
    speed: str = "normal"


class DialogueSpeakRequest(BaseModel):
    cast: list[CastMember]
    script: str = ""
    max_chars: int = 46


@app.post("/api/dialogue/speak")
def do_dialogue_speak(req: DialogueSpeakRequest):
    if len(req.cast) < 2 or len(req.cast) > 4:
        raise HTTPException(400, "Pick between 2 and 4 characters.")
    cast = []
    for c in req.cast:
        ch = _character(c.char)
        cast.append({"char": c.char, "name": ch.name, "voice": c.voice, "speed": c.speed, "expressions": ch.names()})
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex + ".wav"
    path = os.path.join(UPLOAD_DIR, audio_id)
    try:
        with SPEAK_LOCK:
            chunks, timing, notes, dur = speak_dialogue(req.script, cast, path, max(24, min(70, req.max_chars)))
    except Exception as e:
        if os.path.exists(path):
            os.remove(path)
        raise HTTPException(400, str(e))
    rows = [{"text": c["text"], "start": round(t[0], 2), "end": round(t[1], 2),
             "speaker": c["speaker"], "expr": c["expr"], "reactions": c.get("reactions", {}),
             "cam": c.get("cam"), "motion": c.get("motion"),
             "scene": c.get("scene"), "bgm": c.get("bgm"),
             "sfx": c.get("sfx"), "transition": c.get("transition"),
             "gesture": c.get("gesture")}
            for c, t in zip(chunks, timing)]
    return {"audio_id": audio_id, "rows": rows, "duration": round(dur, 2), "notes": notes}


def _run_dialogue_speak_job(job, script, cast, max_chars):
    started = time.time()
    job.update(status="running", message="Waiting to synthesize cast", started=started)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    audio_id = uuid.uuid4().hex + ".wav"
    path = os.path.join(UPLOAD_DIR, audio_id)
    try:
        with SPEAK_LOCK:
            started = time.time()
            job.update(started=started, progress=0.01, message="Preparing cast voices...")
            chunks, timing, notes, dur = speak_dialogue(
                script, cast, path, max_chars,
                progress=lambda f, m="": job.update(progress=float(f), message=m),
            )
        rows = [{"text": c["text"], "start": round(t[0], 2), "end": round(t[1], 2),
                 "speaker": c["speaker"], "expr": c["expr"], "reactions": c.get("reactions", {}),
                 "cam": c.get("cam"), "motion": c.get("motion"),
                 "scene": c.get("scene"), "bgm": c.get("bgm"),
                 "sfx": c.get("sfx"), "transition": c.get("transition"),
                 "gesture": c.get("gesture")}
                for c, t in zip(chunks, timing)]
        job.update(
            status="done", progress=1.0, message="Audio ready",
            seconds=round(time.time() - started, 1),
            result={"audio_id": audio_id, "rows": rows, "duration": round(dur, 2), "notes": notes},
        )
    except Exception as e:
        if os.path.exists(path):
            os.remove(path)
        job.update(status="error", message=str(e))


@app.post("/api/dialogue/speak/job")
def do_dialogue_speak_job(req: DialogueSpeakRequest):
    if len(req.cast) < 2 or len(req.cast) > 4:
        raise HTTPException(400, "Pick between 2 and 4 characters.")
    cast = []
    for c in req.cast:
        ch = _character(c.char)
        cast.append({"char": c.char, "name": ch.name, "voice": c.voice, "speed": c.speed, "expressions": ch.names()})
    job_id = uuid.uuid4().hex
    job = {
        "id": job_id, "kind": "audio", "status": "queued", "progress": 0.0,
        "message": "Queued conversation audio", "title": "conversation audio", "created": time.time(),
    }
    JOBS[job_id] = job
    threading.Thread(
        target=_run_dialogue_speak_job,
        args=(job, req.script, cast, max(24, min(70, req.max_chars))),
        daemon=True,
    ).start()
    return _job_view(job)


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
    speaker: str | None = None
    reactions: dict[str, str] | None = None
    cam: str | None = None
    motion: str | None = None
    scene: str | None = None
    bgm: str | None = None
    sfx: list[str] | None = None
    transition: str | None = None
    gesture: str | None = None


class RenderRequest(BaseModel):
    audio_id: str
    audio_name: str = "video"
    character: str
    rows: list[Row]
    cast: list[str] | None = None
    layout: str = "stage"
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
    quality: str = "hd"
    fps: int = 30
    cinema_cam: bool = False
    face_each_other: bool = False
    scene: str = "stage"
    bgm: str = "none"
    bgm_volume: float = 0.22
    sfx_volume: float = 0.45
    subtitle_style: str = "reel"
    bg_style: str = "brick"
    lighting: str = "club"
    audience_type: str = "cheering"
    audience_pos: str = "bottom"
    watermark_on: bool = True
    watermark_name: str = "Mic Down"
    watermark_handle: str = "@micd.own"
    watermark_pos: str = "top-right"
    watermark_opacity: float = 0.78


def _rows_to_inputs(rows, character, offset, cast_ids=None):
    cast_ids = list(dict.fromkeys(cast_ids)) if cast_ids else None
    if cast_ids:
        if len(cast_ids) < 2 or len(cast_ids) > 4:
            raise HTTPException(400, "Pick between 2 and 4 characters.")
        for cid in cast_ids:
            _character(cid)
        valid_by = {cid: set(Character(cid).names()) for cid in cast_ids}
    else:
        valid_by = {character: set(Character(character).names())}

    chunks, timing = [], []
    for n, r in enumerate(rows, 1):
        text = r.text.strip()
        if not text:
            continue
        s, e = r.start + offset, r.end + offset
        if e <= s:
            raise HTTPException(400, f"Caption {n}: End must be after Start.")
        spk = r.speaker if (cast_ids and r.speaker in valid_by) else (cast_ids[0] if cast_ids else character)
        ex = r.expr.strip().lower()
        chunk = {"text": text, "expr": resolve(ex, valid_by[spk])}
        if r.cam:
            chunk["cam"] = r.cam.strip().lower()
        if r.motion:
            chunk["motion"] = r.motion.strip().lower()
        if r.scene:
            chunk["scene"] = r.scene.strip().lower()
        if r.bgm:
            chunk["bgm"] = r.bgm.strip().lower()
        if r.sfx:
            chunk["sfx"] = [s.strip().lower() for s in r.sfx if s and s.strip()]
        if r.transition:
            chunk["transition"] = r.transition.strip().lower()
        if r.gesture:
            chunk["gesture"] = r.gesture.strip().lower()
        if cast_ids:
            chunk["speaker"] = spk
            raw_react = r.reactions or {}
            chunk["reactions"] = {
                cid: resolve((raw_react.get(cid) or "deadpan").strip().lower(), valid_by[cid])
                for cid in cast_ids if cid != spk
            }
        chunks.append(chunk)
        timing.append([max(0.0, s), e])
    if not chunks:
        raise HTTPException(400, "There are no captions. Analyze the audio first.")
    for i in range(1, len(timing)):     # keep captions in order with no gaps
        if timing[i][0] < timing[i - 1][0]:
            raise HTTPException(400, f"Caption {i + 1} starts before caption {i}. Fix the Start times.")
        timing[i - 1][1] = timing[i][0]
    return chunks, timing


def _run_job(job, req, audio_path, chunks, timing, cast_spec=None):
    with RENDER_LOCK:
        started = time.time()
        job.update(status="running", message="Starting", started=started)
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
            layout = req.layout if req.layout in ("stage", "cutaway") else "stage"
            quality = "draft" if req.quality == "draft" else "hd"
            fps = 60 if req.fps == 60 else (24 if req.fps == 24 else 30)
            subtitle_style = "cinema" if req.subtitle_style == "cinema" else "reel"
            render_video(audio_path, chunks, timing, req.character, out, tail=max(0.0, min(5.0, req.tail)),
                         end_text=req.end_text, sign_text=req.sign, spoiler_text=req.spoiler,
                         preview_seconds=(12 if req.preview else None),
                         workers=max(1, min(8, req.workers or _default_workers())),
                         stage_fx=req.stage_fx, auto_laugh=req.auto_laugh,
                         laugh_volume=max(0.0, min(1.0, req.laugh_volume)), aspect=aspect,
                         quality=quality, fps=fps, cinema_cam=req.cinema_cam,
                         face_each_other=req.face_each_other,
                         scene=req.scene, bgm=req.bgm,
                         bgm_volume=max(0.0, min(1.0, req.bgm_volume)),
                         sfx_volume=max(0.0, min(1.0, req.sfx_volume)),
                         subtitle_style=subtitle_style,
                         bg_style=bg_style, lighting=lighting, audience_type=audience_type,
                         audience_pos=audience_pos, watermark_on=req.watermark_on,
                         watermark_name=req.watermark_name[:40], watermark_handle=req.watermark_handle[:40],
                         watermark_pos=wm_pos, watermark_opacity=max(0.2, min(1.0, req.watermark_opacity)),
                         cast=cast_spec, layout=layout,
                         progress=lambda f, m="": job.update(progress=float(f), message=m))
            char_label = " & ".join(Character(c["char"]).name for c in cast_spec) if cast_spec else Character(req.character).name
            meta = {"character": char_label, "preview": req.preview, "title": job["title"]}
            with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False)
            job.update(status="done", progress=1.0, message="Done", seconds=round(time.time() - started))
        except Exception as e:
            job.update(status="error", message=str(e))


@app.post("/api/render")
def do_render(req: RenderRequest):
    _character(req.character)
    audio_path = _audio_path(req.audio_id)
    chunks, timing = _rows_to_inputs(req.rows, req.character, req.offset, req.cast)
    cast_spec = [{"char": cid} for cid in dict.fromkeys(req.cast)] if req.cast else None
    stem = os.path.splitext(os.path.basename(req.audio_name))[0]
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", stem)[:40].strip("._") or "video"
    job_id = uuid.uuid4().hex
    file = f"{safe}{'_preview' if req.preview else ''}_{time.strftime('%Y%m%d-%H%M%S')}_{job_id[:4]}.mp4"
    job = {"id": job_id, "status": "queued", "progress": 0.0, "message": "Waiting for the current render",
           "file": file, "title": stem or "video", "preview": req.preview, "created": time.time()}
    JOBS[job_id] = job
    threading.Thread(target=_run_job, args=(job, req, audio_path, chunks, timing, cast_spec), daemon=True).start()
    return job


@app.get("/api/jobs/active")
def active_job():
    live = [j for j in JOBS.values() if j["status"] in ("queued", "running") and j.get("kind", "render") == "render"]
    return {"job": _job_view(max(live, key=lambda j: j["created"])) if live else None}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "That render is not known. The app may have restarted.")
    return _job_view(JOBS[job_id])


# ------------------------------------------------------------------ multi-scene movies
class MovieSceneModel(BaseModel):
    name: str = ""
    location: str = "living_room"
    transition: str = "crossfade"
    bgm: str = "none"
    bgm_volume: float = 0.22
    sfx_volume: float = 0.45
    layout: str = "stage"
    script: str = ""


class MovieProjectModel(BaseModel):
    id: str = ""
    title: str = "My Comedy Episode"
    cast: list[CastMember]
    scenes: list[MovieSceneModel]
    aspect: str = "16:9"
    quality: str = "hd"
    fps: int = 60
    subtitle_style: str = "cinema"
    cinema_cam: bool = True
    face_each_other: bool = True
    max_chars: int = 52
    workers: int | None = None
    draft: bool = False
    sign: str = "ROAST NIGHT"
    end_text: str = ""
    watermark_on: bool = True
    watermark_name: str = "Mic Down"
    watermark_handle: str = "@micd.own"
    watermark_pos: str = "top-right"
    watermark_opacity: float = 0.78


@app.get("/api/movie/projects")
def movie_projects():
    return {"projects": MV.list_projects()}


@app.get("/api/movie/characters")
def movie_characters():
    chars = []
    for cid in list_movie_characters():
        vs = load_movie_character(cid)
        chars.append({
            "id": cid,
            "name": vs["name"],
            "vector": True,
            "thumb": f"/api/movie/characters/{cid}/thumb",
        })
    return {"characters": chars}


@app.get("/api/movie/characters/{cid}/thumb")
def movie_character_thumb(cid: str):
    if cid not in set(list_movie_characters()):
        raise HTTPException(404, "Movie character not found.")
    import io
    import numpy as np
    from PIL import Image
    vs = load_movie_character(cid)
    pose = pose_at("wave", 0.35, e=0.3, facing=0.25)
    layer = render_vector_actor(vs, 220, 260, 110, 250, 230, pose, expr="smirk", mouth_h=0.0, blink_m=0.0, look_x=0.2)
    rgba = np.zeros((260, 220, 4), dtype=np.uint8)
    al = np.clip(layer[..., 3], 0.0, 1.0)
    nz = al > 0.01
    rgb = np.zeros((260, 220, 3), dtype=np.float32)
    rgb[nz] = layer[nz, 2::-1] / al[nz, None]
    rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(al * 255.0, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


class MovieImportRequest(BaseModel):
    script: str = ""


@app.get("/api/prompts")
def get_screen_prompt(screen: str = "standup", engine: str = "en_kokoro", char_name: str = "Mic Bhai", cast: str = ""):
    sc = (screen or "standup").lower().strip()
    if sc == "cinema":
        return {"prompt": AP.build_cinema_prompt(engine=engine)}
    if sc == "movie":
        return {"prompt": AP.build_movie_prompt(engine=engine)}
    if sc == "conversation":
        names = [x.strip() for x in cast.split(",") if x.strip()] if cast else None
        return {"prompt": AP.build_conversation_prompt(engine=engine, cast_names=names)}
    return {"prompt": AP.build_standup_prompt(engine=engine, char_name=char_name)}


@app.get("/api/movie/prompt")
def movie_ai_prompt(engine: str = "all"):
    if engine and engine != "all":
        return {"prompt": AP.build_movie_prompt(engine=engine)}
    return {"prompt": AI_MOVIE_PROMPT}


@app.post("/api/movie/import")
def movie_import_script(req: MovieImportRequest):
    try:
        return parse_movie_script(req.script)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/movie/projects/{pid}")
def get_movie_project(pid: str):
    try:
        return MV.load_project(pid)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))


@app.post("/api/movie/projects")
def save_movie_project(proj: MovieProjectModel):
    return MV.save_project(proj.model_dump())


def _run_movie_job(job, proj_dict, draft, workers):
    with RENDER_LOCK:
        started = time.time()
        job.update(status="running", message="Preparing movie scenes", started=started)
        out = os.path.join(OUT_DIR, job["file"])
        try:
            with SPEAK_LOCK:
                MV.render_movie(
                    proj_dict,
                    out,
                    draft=draft,
                    workers=workers,
                    progress=lambda f, m="": job.update(progress=float(f), message=m),
                )
            char_label = " & ".join(
                (load_movie_character(c["char"])["name"] if c["char"] in set(list_movie_characters()) else Character(c["char"]).name)
                for c in proj_dict["cast"]
            )
            meta = {"character": char_label, "preview": draft, "title": job["title"]}
            with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False)
            job.update(status="done", progress=1.0, message="Done", seconds=round(time.time() - started))
        except Exception as e:
            job.update(status="error", message=str(e))


@app.post("/api/movie/render")
def render_movie_api(proj: MovieProjectModel):
    if len(proj.cast) < 2 or len(proj.cast) > 4:
        raise HTTPException(400, "Pick between 2 and 4 characters for your movie.")
    vec_ids = set(list_movie_characters())
    for c in proj.cast:
        if c.char not in vec_ids:
            _character(c.char)
    if not any((s.script or "").strip() for s in proj.scenes):
        raise HTTPException(400, "Add dialogue text to at least one scene.")
    proj_dict = MV.save_project(proj.model_dump())
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", proj.title)[:40].strip("._") or "movie"
    job_id = uuid.uuid4().hex
    file = f"{stem}{'_draft' if proj.draft else ''}_{time.strftime('%Y%m%d-%H%M%S')}_{job_id[:4]}.mp4"
    job = {
        "id": job_id,
        "status": "queued",
        "progress": 0.0,
        "message": "Waiting for the current render",
        "file": file,
        "title": proj.title or "movie",
        "preview": proj.draft,
        "created": time.time(),
    }
    JOBS[job_id] = job
    workers = max(1, min(8, proj.workers or _default_workers()))
    threading.Thread(target=_run_movie_job, args=(job, proj_dict, proj.draft, workers), daemon=True).start()
    return job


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
