"""FastAPI router for Cinema V2 (backgrounds, AI prompts, voice recordings, projects & rendering)."""
import io
import json
import os
import re
import time
import threading
import uuid

import cv2
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from . import cinema as CIN
from . import cinema_audit as CA
from . import cinema_rig as CR
from . import cinema_scenes as CS
from .character import Character, list_characters
from .cinema_parse import get_ai_cinema_prompt, parse_cinema_dialogue, parse_cinema_script
from .config import OUT_DIR, load_tag_map
from .expressions import NAMES as EXPR_NAMES
from .vector_char import list_movie_characters, load_movie_character


class CinemaCastMember(BaseModel):
    char: str
    voice: str = "kokoro:am_adam"
    speed: str = "normal"
    vector: bool = True
    voice_mode: str = "auto"
    color: str = ""


class CinemaSceneModel(BaseModel):
    name: str = "Scene 1"
    location: str = "city_street"
    motion: str = "static"
    vehicle: str = "none"
    weather: str = "clear"
    fx: str = "auto"
    bg_speed: float = 1.0
    bg_prompt: str = ""
    transition: str = "crossfade"
    bgm: str = "quirky"
    layout: str = "stage"
    bgm_volume: float = 0.22
    sfx_volume: float = 0.45
    voice_overrides: dict = {}
    script: str = ""


class CinemaProjectModel(BaseModel):
    id: str = ""
    title: str = "Cinema V2 Episode"
    cast: list[CinemaCastMember]
    scenes: list[CinemaSceneModel]
    aspect: str = "16:9"
    quality: str = "hd"
    fps: int = 30
    subtitle_style: str = "cinema"
    cinema_cam: bool = True
    face_each_other: bool = True
    auto_sfx: bool = True
    max_chars: int = 52
    workers: int | None = None
    draft: bool = False
    end_text: str = ""
    watermark_on: bool = True
    watermark_name: str = "Mic Down"
    watermark_handle: str = "@micd.own"
    watermark_pos: str = "top-right"
    watermark_opacity: float = 0.78


class CinemaImportReq(BaseModel):
    script: str = ""


class BgPromptReq(BaseModel):
    description: str = ""
    mood: str = "daylight"
    indoor_outdoor: str = "outdoor"
    seamless: bool = False
    aspect: str = "16:9"


class ParseLinesReq(BaseModel):
    script: str = ""
    cast: list[CinemaCastMember] = []


class AbHookReq(BaseModel):
    proj: CinemaProjectModel
    hook_b: str = ""


def make_cinema_router(jobs, render_lock, speak_lock, default_workers_fn):
    router = APIRouter()

    @router.get("/api/cinema/characters")
    def cinema_characters():
        chars = []
        for cid in list_movie_characters():
            vs = load_movie_character(cid)
            chars.append({"id": cid, "name": vs["name"], "role": vs.get("role", ""), "vector": True, "thumb": f"/api/cinema/characters/{cid}/thumb"})
        return {"characters": chars}

    @router.get("/api/cinema/characters/{cid}/thumb")
    def cinema_character_thumb(cid: str):
        if cid not in set(list_movie_characters()):
            raise HTTPException(404, "Cinema vector character not found.")
        import numpy as np
        from PIL import Image
        vs = load_movie_character(cid)
        pose = CR.pose_at("wave", 0.35, e=0.3, facing=0.35, angle="three_quarter_right")
        layer = CR.render_cinema_actor(vs, 240, 280, 120, 266, 246, pose, expr="smirk", mouth_h=0.0, blink_m=0.0, look_x=0.2, t=0.35)
        rgba = np.zeros((280, 240, 4), dtype=np.uint8)
        al = np.clip(layer[..., 3], 0.0, 1.0)
        nz = al > 0.01
        rgb = np.zeros((280, 240, 3), dtype=np.float32)
        rgb[nz] = layer[nz, 2::-1] / al[nz, None]
        rgba[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
        rgba[..., 3] = np.clip(al * 255.0, 0, 255).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(rgba, "RGBA").save(buf, format="PNG")
        return Response(content=buf.getvalue(), media_type="image/png")

    @router.get("/api/cinema/backgrounds")
    def cinema_backgrounds():
        return {"backgrounds": CS.list_cinema_backgrounds()}

    @router.post("/api/cinema/backgrounds/prompt")
    def cinema_bg_prompt(req: BgPromptReq):
        return {"prompt": CS.build_bg_prompt(req.description, mood=req.mood, indoor_outdoor=req.indoor_outdoor, seamless=req.seamless, aspect=req.aspect)}

    @router.post("/api/cinema/backgrounds/upload")
    async def cinema_upload_bg(
        file: UploadFile = File(...),
        name: str = Form("Custom Background"),
        seamless: bool = Form(False),
        prompt: str = Form(""),
        default_motion: str = Form("static"),
    ):
        raw = await file.read()
        if not raw:
            raise HTTPException(400, "Empty image upload.")
        try:
            return CS.save_custom_background(name, raw, seamless=seamless, prompt=prompt, default_motion=default_motion)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @router.get("/api/cinema/backgrounds/{bg_id}/preview")
    def cinema_bg_preview(bg_id: str, vehicle: str = "none", weather: str = "clear", fx: str = "auto"):
        w = CS.ParallaxWorld(bg_id, 384, 216)
        frame, info = w.compose(0.4, motion="static", vehicle=vehicle, weather=weather, fx=fx)
        frame = CS.draw_vehicle_layer(frame, 384, 216, vehicle, info, layer="front")
        frame = w.draw_foreground_fx(frame, 0.4, info)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 86])
        if not ok:
            raise HTTPException(500, "Failed to encode preview.")
        return Response(content=buf.tobytes(), media_type="image/jpeg")

    @router.get("/api/cinema/prompt")
    def cinema_prompt(engine: str = "all", cast: str = "", aspect: str = "16:9"):
        cast_ids = [c.strip() for c in cast.split(",") if c.strip()] if cast else None
        return {"prompt": get_ai_cinema_prompt(engine=engine, cast_ids=cast_ids, aspect=aspect)}

    @router.post("/api/cinema/audit")
    def cinema_audit(proj: CinemaProjectModel):
        return CA.audit_cinema_project(proj.model_dump())

    @router.post("/api/cinema/import")
    def cinema_import(req: CinemaImportReq):
        try:
            return parse_cinema_script(req.script)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @router.post("/api/cinema/parse-lines")
    def cinema_parse_lines(req: ParseLinesReq):
        if len(req.cast) < 2:
            return {"lines": []}
        tag_map = load_tag_map()
        vec_ids = set(list_movie_characters())
        cast_en = []
        for c in req.cast:
            if c.vector or c.char in vec_ids:
                vs = load_movie_character(c.char)
                cast_en.append({"char": c.char, "name": vs["name"], "expressions": list(EXPR_NAMES), "vector": True})
            else:
                ch = Character(c.char)
                cast_en.append({"char": c.char, "name": ch.name, "expressions": ch.names(), "vector": False})
        try:
            chunks, turns = parse_cinema_dialogue(req.script, cast_en, tag_map)
        except ValueError:
            return {"lines": []}
        by_turn = {}
        for ch in chunks:
            ti = ch.get("turn_idx", 0)
            by_turn.setdefault(ti, []).append(ch["text"])
        lines_out = []
        name_map = {c["char"]: c["name"] for c in cast_en}
        for ti, (spk, raw_body) in enumerate(turns):
            spoken = " ".join(by_turn.get(ti, [])).strip() or raw_body
            lines_out.append({
                "turn_idx": ti,
                "speaker": spk,
                "speaker_name": name_map.get(spk, spk),
                "spoken_text": spoken,
                "raw_body": raw_body,
            })
        return {"lines": lines_out}

    @router.get("/api/cinema/projects")
    def cinema_projects():
        return {"projects": CIN.list_cinema_projects()}

    @router.get("/api/cinema/projects/{pid}")
    def get_cinema_project(pid: str):
        try:
            return CIN.load_cinema_project(pid)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e))

    @router.post("/api/cinema/projects")
    def save_cinema_project(proj: CinemaProjectModel):
        return CIN.save_cinema_project(proj.model_dump())

    @router.get("/api/cinema/projects/{pid}/recordings")
    def get_cinema_recordings(pid: str):
        return {"recordings": CIN.list_recordings(pid)}

    @router.post("/api/cinema/projects/{pid}/recordings/{scene_idx}/{turn_idx}")
    async def upload_cinema_recording(pid: str, scene_idx: int, turn_idx: int, file: UploadFile = File(...)):
        raw = await file.read()
        if not raw:
            raise HTTPException(400, "Empty microphone recording.")
        try:
            info = CIN.save_recording(pid, scene_idx, turn_idx, raw)
            info["url"] = f"/api/cinema/projects/{pid}/recordings/{scene_idx}/{turn_idx}?t={int(time.time() * 1000)}"
            return info
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))

    @router.get("/api/cinema/projects/{pid}/recordings/{scene_idx}/{turn_idx}")
    def stream_cinema_recording(pid: str, scene_idx: int, turn_idx: int):
        p = CIN.recording_path(pid, scene_idx, turn_idx)
        if not os.path.isfile(p):
            raise HTTPException(404, "Recording not found.")
        return FileResponse(p, media_type="audio/wav")

    @router.delete("/api/cinema/projects/{pid}/recordings/{scene_idx}/{turn_idx}")
    def remove_cinema_recording(pid: str, scene_idx: int, turn_idx: int):
        return {"deleted": CIN.delete_recording(pid, scene_idx, turn_idx)}

    def _run_cinema_job(job, proj_dict, draft, workers):
        with render_lock:
            started = time.time()
            job.update(status="running", message="Preparing Cinema V2 scenes", started=started)
            out = os.path.join(OUT_DIR, job["file"])
            try:
                with speak_lock:
                    CIN.render_cinema_movie(
                        proj_dict, out, draft=draft, workers=workers,
                        progress=lambda f, m="": job.update(progress=float(f), message=m),
                    )
                cover_name = ""
                try:
                    cover_out = os.path.splitext(out)[0] + "_cover.jpg"
                    first_script = (proj_dict.get("scenes") or [{}])[0].get("script", "")
                    first_spoken = next(
                        (ln.strip() for ln in first_script.splitlines() if ln.strip() and not ln.strip().upper().startswith(("LOCATION:", "MOTION:", "VEHICLE:", "WEATHER:", "BG_SPEED:", "BG_PROMPT:", "TRANSITION:", "BGM:", "LAYOUT:", "==="))),
                        "",
                    )
                    CIN.generate_cover_thumbnail(out, proj_dict.get("title") or job["title"], cover_out, hook_line=first_spoken)
                    cover_name = os.path.basename(cover_out)
                except Exception:
                    cover_name = ""
                vec_ids = set(list_movie_characters())
                char_label = " & ".join(
                    (load_movie_character(c["char"])["name"] if c["char"] in vec_ids else Character(c["char"]).name)
                    for c in proj_dict["cast"]
                )
                with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as f:
                    json.dump({"character": char_label, "preview": draft, "title": job["title"], "cover": cover_name}, f, ensure_ascii=False)
                job.update(status="done", progress=1.0, message="Done", cover_file=cover_name, seconds=round(time.time() - started))
            except Exception as e:
                job.update(status="error", message=str(e))

    def _enqueue_cinema_render(proj: CinemaProjectModel, tag_suffix=""):
        if len(proj.cast) < 2 or len(proj.cast) > 4:
            raise HTTPException(400, "Pick between 2 and 4 characters.")
        vec_ids = set(list_movie_characters())
        known_chars = set(list_characters())
        for c in proj.cast:
            if c.char not in vec_ids and c.char not in known_chars:
                raise HTTPException(400, f"Unknown character '{c.char}'.")
        if not any((s.script or "").strip() for s in proj.scenes):
            raise HTTPException(400, "Add dialogue text to at least one scene.")
        report = CA.audit_cinema_project(proj.model_dump())
        crits = [it["message"] for it in report["issues"] if it["severity"] == "critical"]
        if crits:
            raise HTTPException(400, f"Director Audit found critical issue(s): {'; '.join(crits[:2])}")
        proj_dict = CIN.save_cinema_project(proj.model_dump())
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", proj.title)[:40].strip("._") or "cinema"
        job_id = uuid.uuid4().hex
        file = f"{stem}{tag_suffix}{'_draft' if proj.draft else ''}_{time.strftime('%Y%m%d-%H%M%S')}_{job_id[:4]}.mp4"
        job = {
            "id": job_id, "status": "queued", "progress": 0.0,
            "message": "Waiting for current render", "file": file,
            "cover_file": "",
            "title": proj.title or "cinema", "preview": proj.draft, "created": time.time(),
        }
        jobs[job_id] = job
        workers = max(1, min(8, proj.workers or default_workers_fn()))
        threading.Thread(target=_run_cinema_job, args=(job, proj_dict, proj.draft, workers), daemon=True).start()
        return job

    @router.post("/api/cinema/render")
    def render_cinema_api(proj: CinemaProjectModel):
        return _enqueue_cinema_render(proj)

    @router.post("/api/cinema/ab-hook")
    def render_cinema_ab_hook(req: AbHookReq):
        proj_data = req.proj.model_dump()
        if not proj_data.get("scenes"):
            raise HTTPException(400, "Add Scene 1 before rendering a Hook B variant.")
        try:
            proj_data["scenes"][0]["script"] = CIN.replace_opening_hook(proj_data["scenes"][0].get("script", ""), req.hook_b)
        except ValueError as e:
            raise HTTPException(400, str(e))
        base_id = (proj_data.get("id") or CIN._slug(proj_data.get("title") or "cinema")).removesuffix("_hook_b")
        proj_data["id"] = f"{base_id}_hook_b"
        base_title = (proj_data.get("title") or "Cinema V2 Episode").replace(" (Hook B)", "")
        proj_data["title"] = f"{base_title} (Hook B)"
        return _enqueue_cinema_render(CinemaProjectModel(**proj_data), tag_suffix="_hookB")

    @router.get("/covers/{name}")
    def cover_file(name: str, download: bool = False):
        if os.path.basename(name) != name or not name.lower().endswith(".jpg"):
            raise HTTPException(404, "Cover image not found.")
        path = os.path.join(OUT_DIR, name)
        if not os.path.isfile(path):
            raise HTTPException(404, "Cover image not found.")
        return FileResponse(path, media_type="image/jpeg", filename=name if download else None)

    return router
