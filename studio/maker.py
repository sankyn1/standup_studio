"""Character drafts on disk, and saving them as a character folder.

drafts/<id>/draft.json, source/<expression>.png (cut out), images/<expression>.png (768x1376, lined up)
"""
import functools, io, json, os, re, shutil, threading, time, uuid

import numpy as np
from PIL import Image

from . import cutout, expressions as E, marks as M
from .config import CHAR_DIR, DRAFT_DIR

BASE = "deadpan"
_LOCK = threading.RLock()


def _locked(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _LOCK:
            return fn(*args, **kwargs)
    return wrapper


# ------------------------------------------------------------------ storage
def folder(draft_id):
    if not re.fullmatch(r"[0-9a-f]{32}", draft_id or ""):
        raise KeyError(draft_id)
    return os.path.join(DRAFT_DIR, draft_id)


def load(draft_id):
    try:
        with open(os.path.join(folder(draft_id), "draft.json"), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise KeyError(draft_id)


def _store(draft):
    path = os.path.join(folder(draft["id"]), "draft.json")
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(draft, f, ensure_ascii=False)
    os.replace(path + ".part", path)
    return draft


def image_path(draft_id, expr, kind="images"):
    return os.path.join(folder(draft_id), kind, expr + ".png")


def _read(path):
    return np.array(Image.open(path).convert("RGBA"))


def _write(path, rgba):
    Image.fromarray(rgba, "RGBA").save(path)


@_locked
def create(name=""):
    draft = {"id": uuid.uuid4().hex, "name": name.strip()[:60], "description": "", "key": "green",
             "source_character": None, "head": list(M.DEFAULT_HEAD), "head_touched": False, "mouth_open": None,
             "base_scale": 1.0, "base_width": cutout.CANVAS_W, "changed": False, "created": time.time(), "images": {}}
    for sub in ("images", "source"):
        os.makedirs(os.path.join(folder(draft["id"]), sub))
    return _store(draft)


def list_drafts():
    found = []
    if os.path.isdir(DRAFT_DIR):
        for name in os.listdir(DRAFT_DIR):
            try:
                found.append(load(name))
            except (KeyError, ValueError):
                pass
    return sorted(found, key=lambda d: d["created"], reverse=True)


@_locked
def delete(draft_id):
    load(draft_id)
    shutil.rmtree(folder(draft_id))


def _character_config(char_id):
    if os.path.basename(char_id) != char_id or not os.path.isfile(os.path.join(CHAR_DIR, char_id, "character.json")):
        raise KeyError(char_id)
    with open(os.path.join(CHAR_DIR, char_id, "character.json"), encoding="utf-8") as f:
        return json.load(f)


@_locked
def open_character(char_id):
    """A draft for editing a saved character. An already open one is reused."""
    for d in list_drafts():
        if d["source_character"] == char_id:
            return d
    cfg = _character_config(char_id)
    if BASE not in cfg["expressions"]:
        raise ValueError("This character has no deadpan image, so it cannot be edited here.")
    draft = create(cfg.get("name", char_id))
    mask = cfg["head_mask"]
    top = min(M.DEFAULT_HEAD[1], mask["y_max"] - 100)
    draft.update(source_character=char_id, mouth_open=cfg.get("mouth_open_max"),
                 head=[mask["x_min"], top, mask["x_max"] - mask["x_min"], mask["y_max"] - top])
    for expr, entry in cfg["expressions"].items():
        source = os.path.join(CHAR_DIR, char_id, entry["file"])
        for kind in ("images", "source"):
            shutil.copyfile(source, image_path(draft["id"], expr, kind))
        marks = M.from_config(entry)
        draft["images"][expr] = {"adjusted": True, "flag": False, "kept": True, "orig": entry, "curve": entry["mouth"],
                                 "marks": marks, "skin": marks["skin"]}
    return _store(draft)


# ------------------------------------------------------------------ images and marks
def _decode(data):
    try:
        im = Image.open(io.BytesIO(data))
        if im.format not in ("PNG", "JPEG", "WEBP"):
            raise ValueError
        if im.width * im.height > 40_000_000 or min(im.size) < 200:
            raise ValueError
        return np.array(im.convert("RGBA"))
    except Exception:
        raise ValueError("Upload a PNG, JPG or WEBP picture, at least 200 pixels on each side.")


def _skin(draft, expr):
    eyes = draft["images"][BASE]["marks"]["eyes"]
    return M.sample_skin(_read(image_path(draft["id"], expr)), eyes)


def _align(draft, expr, cut):
    initial = draft["base_scale"] * draft["base_width"] / cut.shape[1]
    canvas, score = cutout.align(_read(image_path(draft["id"], BASE)), draft["head"], cut, initial)
    _write(image_path(draft["id"], expr), canvas)
    return score < cutout.WEAK_MATCH


@_locked
def add_image(draft_id, expr, data):
    draft = load(draft_id)
    if expr not in E.NAMES:
        raise ValueError("Unknown expression.")
    if expr != BASE and BASE not in draft["images"]:
        raise ValueError("Upload the base (deadpan) image first.")
    cut = cutout.remove_background(_decode(data))       # raises before anything is written
    draft["changed"] = True
    old = draft["images"].get(expr)
    _write(image_path(draft_id, expr, "source"), cut)
    if expr == BASE:
        canvas, scale = cutout.place_base(cut)
        _write(image_path(draft_id, expr), canvas)
        draft.update(base_scale=scale, base_width=int(cut.shape[1]))
        marks = old["marks"] if old else dict(M.DEFAULT_MARKS, skin=M.sample_skin(canvas, M.DEFAULT_MARKS["eyes"]))
        draft["images"][expr] = {"adjusted": True, "flag": False, "kept": False, "marks": marks, "skin": marks["skin"]}
        for other, entry in draft["images"].items():
            if other != BASE:
                _align(draft, other, _read(image_path(draft_id, other, "source")))
                entry.update(flag=True, kept=False, skin=_skin(draft, other))
                entry.pop("orig", None)
    else:
        weak = _align(draft, expr, cut)
        draft["images"][expr] = {"adjusted": False, "flag": weak, "kept": False, "marks": None}
        draft["images"][expr]["skin"] = _skin(draft, expr)
    return _store(draft)


def effective_marks(draft, expr):
    entry = draft["images"][expr]
    if entry["adjusted"]:
        return entry["marks"]
    base = draft["images"][BASE]["marks"]
    return {"mouth": base["mouth"], "eyes": base["eyes"], "skin": entry["skin"],
            "blink": False if expr in E.BLINKS_OFF else base["blink"]}


@_locked
def set_marks(draft_id, expr, marks):
    draft = load(draft_id)
    entry = draft["images"].get(expr)
    if entry is None:
        raise ValueError("Upload that expression's image first.")
    if marks is None:
        if expr == BASE:
            raise ValueError("The base marks cannot be reset.")
        entry.update(adjusted=False, marks=None, flag=False)
        entry["skin"] = _skin(draft, expr)
    else:
        M.check_marks(marks)
        marks = {k: marks[k] for k in ("mouth", "eyes", "skin", "blink")}
        entry.update(adjusted=True, marks=marks, flag=False, skin=marks["skin"])
    entry.pop("orig", None)
    draft["changed"] = True
    if expr == BASE:
        for other, e in draft["images"].items():
            if other != BASE and not e["adjusted"]:
                e["skin"] = _skin(draft, other)
    return _store(draft)


@_locked
def update(draft_id, patch):
    draft = load(draft_id)
    if any(patch.get(k) is not None for k in ("name", "description", "key", "head", "mouth_open")):
        draft["changed"] = True
    if "name" in patch:
        draft["name"] = str(patch["name"]).strip()[:60]
    if "description" in patch:
        draft["description"] = str(patch["description"])[:500]
    if patch.get("key") in ("green", "magenta"):
        draft["key"] = patch["key"]
    if patch.get("mouth_open") is not None:
        draft["mouth_open"] = max(8, min(60, int(patch["mouth_open"])))
    if patch.get("checked") in draft["images"]:
        draft["images"][patch["checked"]]["flag"] = False
    head = patch.get("head")
    if head is not None:
        M.check_head(head)
        draft.update(head=[int(round(float(v))) for v in head], head_touched=True)
        if BASE in draft["images"]:     # the head box is what the other images are matched with
            for expr, entry in draft["images"].items():
                if expr != BASE and not entry["kept"]:
                    entry["flag"] = _align(draft, expr, _read(image_path(draft_id, expr, "source")))
                    entry["skin"] = _skin(draft, expr)
    return _store(draft)


# ------------------------------------------------------------------ saving
def mouth_open(draft):
    if draft["mouth_open"]:
        return draft["mouth_open"]
    mouth = draft["images"][BASE]["marks"]["mouth"]
    return max(8, min(60, int(round(0.22 * (mouth[2][0] - mouth[0][0])))))


def build(draft, target, name=None):
    """Write character.json and the images into `target`."""
    if BASE not in draft["images"]:
        raise ValueError("Upload the base (deadpan) image first.")
    source = draft["source_character"]
    cfg = _character_config(source) if source else {"mouth_line_px": 4.4}
    cfg["name"] = name or draft["name"] or "New character"
    cfg["size"] = [cutout.CANVAS_W, cutout.CANVAS_H]
    if not source or draft["head_touched"]:
        cfg["head_pivot"], cfg["head_mask"] = M.head_config(draft["head"])
    if not source or draft["mouth_open"] != cfg.get("mouth_open_max"):
        cfg["mouth_open_max"] = mouth_open(draft)
    kept_order = list(cfg.get("expressions", {}))
    order = kept_order + [e for e in E.NAMES if e in draft["images"] and e not in kept_order]
    os.makedirs(target, exist_ok=True)
    result = {}
    for expr in order:
        entry = draft["images"][expr]
        if entry.get("orig"):
            result[expr] = entry["orig"]
        else:
            marks = effective_marks(draft, expr)
            M.check_marks(marks)
            result[expr] = {"file": expr + ".png", **M.to_config(marks)}
            curve = entry.get("curve")
            if curve and M.from_config({"mouth": curve, "eyes": [], "skin": []})["mouth"] == marks["mouth"]:
                result[expr]["mouth"] = curve       # the mouth was not moved: keep its exact shape
        shutil.copyfile(image_path(draft["id"], expr), os.path.join(target, result[expr]["file"]))
    cfg["expressions"] = result
    with open(os.path.join(target, "character.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)


def _taken_names():
    names = set()
    for char_id in os.listdir(CHAR_DIR):
        try:
            names.add(_character_config(char_id).get("name", char_id).lower())
        except (KeyError, ValueError):
            pass
    return names


@_locked
def save(draft_id):
    draft = load(draft_id)
    if BASE not in draft["images"]:
        raise ValueError("Upload the base (deadpan) image first.")
    if not draft["name"]:
        raise ValueError("Give the character a name (step 1).")
    os.makedirs(CHAR_DIR, exist_ok=True)
    char_id = draft["source_character"]
    if char_id:
        target = os.path.join(CHAR_DIR, char_id)
        temp = os.path.join(folder(draft_id), "build")
        shutil.rmtree(temp, ignore_errors=True)
        build(draft, temp, draft["name"])
        shutil.copyfile(os.path.join(target, "character.json"), os.path.join(target, "character.json.bak"))
        for name in sorted(os.listdir(temp), key=lambda n: n == "character.json"):   # json last
            shutil.copyfile(os.path.join(temp, name), os.path.join(target, name))
    else:
        slug = re.sub(r"[^a-z0-9]+", "_", draft["name"].lower()).strip("_")[:30] or "character"
        taken, n = _taken_names(), 1
        while True:
            char_id = slug if n == 1 else f"{slug}_{n}"
            name = draft["name"] if n == 1 else f"{draft['name']} {n}"
            if not os.path.exists(os.path.join(CHAR_DIR, char_id)) and name.lower() not in taken:
                break
            n += 1
        temp = os.path.join(folder(draft_id), "build")
        shutil.rmtree(temp, ignore_errors=True)
        build(draft, temp, name)
        shutil.move(temp, os.path.join(CHAR_DIR, char_id))
    delete(draft_id)
    return char_id
