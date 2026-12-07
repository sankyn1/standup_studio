"""Web endpoints for the Characters screen."""
import io, os, shutil

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from . import character, expressions as E, maker
from . import marks as M
from .config import ROOT
from .render import render_video

MAX_BYTES = 20 * 1024 * 1024
EXAMPLE_AUDIO = os.path.join(ROOT, "examples", "panchayat_notice_period.mp3")
SECONDS_EACH = 1.2


class NewDraft(BaseModel):
    name: str = ""
    source: str | None = None


class Patch(BaseModel):
    name: str | None = None
    description: str | None = None
    key: str | None = None
    head: list[float] | None = None
    mouth_open: int | None = None
    checked: str | None = None


class Marks(BaseModel):
    marks: dict | None = None


def _public(draft):
    out = {k: v for k, v in draft.items() if k != "images"}
    out["images"] = {e: {"flag": v["flag"], "adjusted": v["adjusted"]} for e, v in draft["images"].items()}
    out["effective"] = {e: maker.effective_marks(draft, e) for e in draft["images"]}
    if maker.BASE in draft["images"]:
        out["mouth_open"] = maker.mouth_open(draft)
    return out


def _guard(fn, *args):
    try:
        return fn(*args)
    except KeyError:
        raise HTTPException(404, "That character draft no longer exists.")
    except ValueError as e:
        raise HTTPException(400, str(e))


def _image(draft_id, expr):
    draft = _guard(maker.load, draft_id)
    if expr not in draft["images"]:
        raise HTTPException(404, "No image for that expression yet.")
    return draft, maker.image_path(draft_id, expr)


def make_router(render_lock):
    router = APIRouter(prefix="/api/maker")

    @router.get("/info")
    def info():
        return {"expressions": [{"name": n, "change": E.CHANGES[n], "fallback": E.FALLBACK.get(n)} for n in E.NAMES],
                "drafts": [{"id": d["id"], "name": d["name"], "source": d["source_character"],
                            "count": len(d["images"])} for d in maker.list_drafts()]}

    @router.post("/drafts")
    def new_draft(body: NewDraft):
        if body.source:
            return _public(_guard(maker.open_character, body.source))
        for d in maker.list_drafts():       # reuse a blank one rather than piling them up
            if not (d["source_character"] or d["changed"] or d["images"]):
                return _public(d)
        return _public(maker.create(body.name))

    @router.get("/drafts/{draft_id}")
    def get_draft(draft_id: str):
        return _public(_guard(maker.load, draft_id))

    @router.patch("/drafts/{draft_id}")
    def patch_draft(draft_id: str, body: Patch):
        return _public(_guard(maker.update, draft_id, body.model_dump(exclude_none=True)))

    @router.delete("/drafts/{draft_id}")
    def delete_draft(draft_id: str):
        _guard(maker.delete, draft_id)
        return {}

    @router.put("/drafts/{draft_id}/images/{expr}")
    def put_image(draft_id: str, expr: str, image: UploadFile = File(...)):
        data = image.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(400, "That picture is over 20 MB. Export a smaller one.")
        return _public(_guard(maker.add_image, draft_id, expr, data))

    @router.get("/drafts/{draft_id}/images/{expr}")
    def get_image(draft_id: str, expr: str):
        return FileResponse(_image(draft_id, expr)[1], media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.put("/drafts/{draft_id}/marks/{expr}")
    def put_marks(draft_id: str, expr: str, body: Marks):
        return _public(_guard(maker.set_marks, draft_id, expr, body.marks))

    @router.get("/drafts/{draft_id}/preview/{expr}")
    def preview(draft_id: str, expr: str):
        draft, path = _image(draft_id, expr)
        picture = _guard(M.preview, maker._read(path), maker.effective_marks(draft, expr), draft["head"],
                         maker.mouth_open(draft))
        buf = io.BytesIO()
        picture.save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    @router.post("/drafts/{draft_id}/test")
    def test_video(draft_id: str):
        draft = _guard(maker.load, draft_id)
        if not os.path.exists(EXAMPLE_AUDIO):
            raise HTTPException(400, "The example audio is missing, so a test video cannot be made.")
        build = os.path.join(maker.folder(draft_id), "test_character")
        shutil.rmtree(build, ignore_errors=True)
        _guard(maker.build, draft, build)
        names = [e for e in E.NAMES if e in draft["images"]]
        if len(names) == 1:
            names = names * 3
        chunks = [{"text": n, "expr": n} for n in names]
        timing = [[i * SECONDS_EACH, (i + 1) * SECONDS_EACH] for i in range(len(names))]
        out = os.path.join(maker.folder(draft_id), "test.mp4")
        with render_lock:
            try:
                render_video(EXAMPLE_AUDIO, chunks, timing, os.path.relpath(build, character.CHAR_DIR), out,
                             preview_seconds=len(names) * SECONDS_EACH, sign_text="TEST", end_text="")
            except Exception as e:
                raise HTTPException(400, str(e))
        return {}

    @router.get("/drafts/{draft_id}/test.mp4")
    def get_test(draft_id: str):
        _guard(maker.load, draft_id)
        path = os.path.join(maker.folder(draft_id), "test.mp4")
        if not os.path.exists(path):
            raise HTTPException(404, "No test video yet.")
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "no-store"})

    @router.post("/drafts/{draft_id}/save")
    def save(draft_id: str):
        return {"id": _guard(maker.save, draft_id)}

    return router
