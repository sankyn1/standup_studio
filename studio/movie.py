"""Multi-scene movie projects, persistence, and incremental scene-cached FFmpeg stitching."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

from . import audio as A
from .character import Character
from .config import OUT_DIR, ROOT, load_tag_map
from .dialogue import parse_dialogue
from .expressions import NAMES as EXPR_NAMES
from .render import render_video
from . import tts
from .vector_char import list_movie_characters, load_movie_character

PROJECT_DIR = os.path.join(ROOT, "projects")
SCENE_CACHE_DIR = os.path.join(ROOT, "drafts", "scene_cache")


def _slug(name):
    return re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_-") or "movie"


def list_projects():
    if not os.path.isdir(PROJECT_DIR):
        return []
    out = []
    for fn in sorted(os.listdir(PROJECT_DIR)):
        if not fn.endswith(".json"):
            continue
        pid = fn[:-5]
        try:
            with open(os.path.join(PROJECT_DIR, fn), encoding="utf-8") as f:
                data = json.load(f)
            out.append({
                "id": pid,
                "title": data.get("title", pid),
                "scenes": len(data.get("scenes", [])),
                "mtime": os.path.getmtime(os.path.join(PROJECT_DIR, fn)),
            })
        except Exception:
            continue
    return sorted(out, key=lambda x: -x["mtime"])


def save_project(proj):
    os.makedirs(PROJECT_DIR, exist_ok=True)
    pid = _slug(proj.get("id") or proj.get("title") or "untitled_movie")
    payload = dict(proj)
    payload["id"] = pid
    with open(os.path.join(PROJECT_DIR, pid + ".json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return payload


def load_project(pid):
    path = os.path.join(PROJECT_DIR, _slug(pid) + ".json")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Project '{pid}' not found.")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _scene_hash(scene_dict, chunks, timing, movie_opts):
    blob = json.dumps(
        {
            "scene": scene_dict,
            "chunks": chunks,
            "timing": timing,
            "opts": movie_opts,
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:20]


def render_movie(project, out_path, *, draft=False, workers=None, progress=None, cache_dir=SCENE_CACHE_DIR):
    """Synthesize and render a multi-scene movie project using scene-level caching."""
    prog = progress or (lambda frac, msg="": None)
    scenes = [s for s in project.get("scenes", []) if (s.get("script") or "").strip()]
    if not scenes:
        raise ValueError("Add at least one scene with dialogue script before rendering.")
    cast_cfg = project.get("cast", [])
    if len(cast_cfg) < 2 or len(cast_cfg) > 4:
        raise ValueError("Select between 2 and 4 characters in your movie cast.")

    tag_map = load_tag_map()
    vec_ids = set(list_movie_characters())
    speakers_by_char = {}
    cast_enriched = []
    for c in cast_cfg:
        cid = c["char"]
        is_vec = bool(c.get("vector")) or cid in vec_ids
        speakers_by_char[cid] = tts.speaker(c["voice"], c.get("speed", "normal"))
        if is_vec:
            vs = load_movie_character(cid)
            cast_enriched.append({"char": cid, "name": vs["name"], "expressions": list(EXPR_NAMES), "vector": True})
        else:
            ch = Character(cid)
            cast_enriched.append({"char": cid, "name": ch.name, "expressions": ch.names(), "vector": False})

    aspect = project.get("aspect", "16:9")
    quality = "draft" if draft else ("draft" if project.get("quality") == "draft" else "hd")
    fps = 24 if draft else int(project.get("fps", 60))
    subtitle_style = project.get("subtitle_style", "cinema")
    cinema_cam = bool(project.get("cinema_cam", True))
    face_each_other = bool(project.get("face_each_other", True))
    wm_on = bool(project.get("watermark_on", True))
    wm_name = project.get("watermark_name", "Mic Down")
    wm_handle = project.get("watermark_handle", "@micd.own")
    wm_pos = project.get("watermark_pos", "top-right")
    wm_op = float(project.get("watermark_opacity", 0.78))

    movie_opts = {
        "cast": [{"char": c["char"], "voice": c["voice"], "speed": c.get("speed", "normal")} for c in cast_cfg],
        "aspect": aspect,
        "quality": quality,
        "fps": fps,
        "subtitle_style": subtitle_style,
        "cinema_cam": cinema_cam,
        "face_each_other": face_each_other,
        "wm": (wm_on, wm_name, wm_handle, wm_pos, wm_op),
    }

    os.makedirs(cache_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="movie_")
    scene_mp4s = []
    try:
        n_scenes = len(scenes)
        for idx, sc in enumerate(scenes):
            label = sc.get("name") or f"Scene {idx + 1}"
            base_f = idx / n_scenes
            span_f = 0.90 / n_scenes
            prog(base_f + 0.01, f"{label}: Generating voices ({idx + 1}/{n_scenes})")

            chunks = parse_dialogue(sc["script"], cast_enriched, tag_map, max_chars=int(project.get("max_chars", 52)))
            location = sc.get("location") or "living_room"
            transition = sc.get("transition") or "crossfade"
            bgm = sc.get("bgm") or "none"
            for ci, ch in enumerate(chunks):
                ch.setdefault("scene", location)
                if ci == 0 and transition:
                    ch.setdefault("transition", transition)
                if bgm and bgm != "none":
                    ch.setdefault("bgm", bgm)

            def _mv_audio_prog(done, total_c, msg=""):
                prog(base_f + (0.01 + 0.14 * (done / max(total_c, 1))) * span_f, f"{label}: {msg}")

            wav_path = os.path.join(tmp, f"scene_{idx:03d}.wav")
            import inspect
            if "progress" in inspect.signature(tts.synthesize_dialogue).parameters:
                timing, _dur = tts.synthesize_dialogue(chunks, speakers_by_char, wav_path, progress=_mv_audio_prog)
            else:
                timing, _dur = tts.synthesize_dialogue(chunks, speakers_by_char, wav_path)

            key = _scene_hash(
                {
                    "location": location,
                    "transition": transition,
                    "bgm": bgm,
                    "layout": sc.get("layout", "stage"),
                    "bgm_volume": sc.get("bgm_volume", 0.22),
                    "sfx_volume": sc.get("sfx_volume", 0.45),
                },
                chunks,
                [[round(s, 3), round(e, 3)] for s, e in timing],
                movie_opts,
            )
            cached_mp4 = os.path.join(cache_dir, f"{key}.mp4")
            if os.path.isfile(cached_mp4) and os.path.getsize(cached_mp4) > 10_000:
                prog(base_f + span_f, f"{label}: Loaded from scene cache")
                scene_mp4s.append(cached_mp4)
                continue

            tail = 1.6 if idx == n_scenes - 1 else 0.45
            end_text = (project.get("end_text") or "") if idx == n_scenes - 1 else ""
            sign_text = (project.get("sign") or "ROAST NIGHT") if location == "stage" else ""

            def _sc_prog(frac, msg=""):
                prog(base_f + frac * span_f, f"{label}: {msg}")

            render_video(
                wav_path,
                chunks,
                timing,
                cast_cfg[0]["char"],
                cached_mp4,
                tail=tail,
                end_text=end_text,
                sign_text=sign_text,
                workers=workers,
                aspect=aspect,
                quality=quality,
                fps=fps,
                cinema_cam=cinema_cam,
                face_each_other=face_each_other,
                scene=location,
                bgm=bgm,
                bgm_volume=float(sc.get("bgm_volume", 0.22)),
                sfx_volume=float(sc.get("sfx_volume", 0.45)),
                subtitle_style=subtitle_style,
                auto_laugh=(location == "stage"),
                stage_fx=(location == "stage"),
                watermark_on=wm_on,
                watermark_name=wm_name,
                watermark_handle=wm_handle,
                watermark_pos=wm_pos,
                watermark_opacity=wm_op,
                cast=[{"char": c["char"], "vector": bool(c.get("vector") or c["char"] in vec_ids)} for c in cast_cfg],
                layout=sc.get("layout") or "stage",
                progress=_sc_prog,
            )
            scene_mp4s.append(cached_mp4)

        prog(0.94, "Stitching movie scenes")
        ff = A.ffmpeg_exe()
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        if len(scene_mp4s) == 1:
            shutil.copyfile(scene_mp4s[0], out_path)
        else:
            lst = os.path.join(tmp, "concat.txt")
            with open(lst, "w", encoding="utf-8") as f:
                for p in scene_mp4s:
                    f.write("file '" + p.replace("\\", "/") + "'\n")
            part = out_path + ".part.mp4"
            cmd = [
                ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", part,
            ]
            if subprocess.run(cmd).returncode != 0:
                raise RuntimeError("ffmpeg failed while stitching movie scenes.")
            os.replace(part, out_path)
        prog(1.0, "Done")
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
