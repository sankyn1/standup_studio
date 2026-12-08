"""Face marks made in the character screen, and how they become character.json entries.

marks = {"mouth": [[x,y] left, middle, right], "eyes": [[x,y,w,h], [x,y,w,h]], "skin": [r,g,b], "blink": bool}
All positions are pixels on the 768x1376 character image.
"""
from types import SimpleNamespace

import numpy as np
from PIL import Image

from .cutout import CANVAS_W, CANVAS_H
from .render import Renderer

DEFAULT_HEAD = [180, 220, 408, 520]
DEFAULT_MARKS = {"mouth": [[330, 620], [384, 624], [438, 620]], "eyes": [[264, 480, 90, 40], [414, 480, 90, 40]],
                 "skin": [240, 186, 150], "blink": True}
MARGIN = 60             # the renderer draws a little outside the mouth, and opens it downwards


def mouth_curve(points):
    (x0, _), (x1, _), (x2, _) = points
    if not x0 < x1 < x2:
        raise ValueError("Mouth points must go left, middle, right.")
    fit = np.polyfit([p[0] for p in points], [p[1] for p in points], 2)
    xl, xr = int(round(x0)), int(round(x2))
    return {"xl": xl, "xr": xr, "cy": [round(float(v), 2) for v in np.polyval(fit, np.arange(xl, xr + 1))]}


def check_marks(marks, size=(CANVAS_W, CANVAS_H)):
    cw, ch = size
    try:
        mouth = [[float(a), float(b)] for a, b in marks["mouth"]]
        eyes = [[float(v) for v in e] for e in marks["eyes"]]
        skin = [int(v) for v in marks["skin"]]
        bool(marks["blink"])
        assert len(mouth) == 3 and len(eyes) == 2 and all(len(e) == 4 for e in eyes) and len(skin) == 3
    except Exception:
        raise ValueError("The face marks are incomplete.")
    if mouth[2][0] - mouth[0][0] < 20:
        raise ValueError("The mouth is too narrow. Drag its ends further apart.")
    ys = np.array(mouth_curve(mouth)["cy"])
    if (mouth[0][0] < MARGIN or mouth[2][0] > cw - MARGIN
            or ys.min() < MARGIN or ys.max() > ch - 2 * MARGIN):
        raise ValueError("The mouth is outside the picture. Move its points onto the face.")
    for x, y, w, h in eyes:
        if w < 4 or h < 4 or x < 0 or y < 0 or x + w > cw or y + h > ch:
            raise ValueError("Keep both eye ovals inside the picture.")
    if any(not 0 <= v <= 255 for v in skin):
        raise ValueError("The skin colour is not valid.")


def check_head(head, size=(CANVAS_W, CANVAS_H)):
    cw, ch = size
    x, y, w, h = (float(v) for v in head)
    if w < 100 or h < 100 or x < 0 or y < 0 or x + w > cw or y + h > ch - 20:
        raise ValueError("Keep the head box inside the picture, around the whole head.")


def head_config(head):
    x, y, w, h = (int(round(v)) for v in head)
    return [int(x + w / 2 + 0.5), y + h + 7], {"y_max": y + h, "x_min": x, "x_max": x + w}


def sample_skin(canvas, eyes):
    """Skin colour just above the eyes, which is what the blink paints over them with."""
    found = []
    for x, y, w, h in eyes:
        cx, top = int(x + w / 2), int(y)
        patch = canvas[max(0, top - 22):max(1, top - 8), max(0, cx - 8):cx + 8]
        found += patch[patch[..., 3] > 200][:, :3].tolist()
    # skip dark outlines and eyebrows
    light = [c for c in found if sum(c) > 150]
    return [int(v) for v in np.median(light, axis=0)] if light else list(DEFAULT_MARKS["skin"])


def from_config(expr_cfg):
    """Marks for editing an expression that already exists in a character.json."""
    m = expr_cfg["mouth"]
    cy = m["cy"]
    mid = len(cy) // 2
    return {"mouth": [[m["xl"], cy[0]], [m["xl"] + mid, cy[mid]], [m["xl"] + len(cy) - 1, cy[-1]]],
            "eyes": [list(e) for e in expr_cfg["eyes"]], "skin": list(expr_cfg["skin"]),
            "blink": bool(expr_cfg.get("blink", True))}


def to_config(marks):
    return {"mouth": mouth_curve(marks["mouth"]), "eyes": [[int(round(v)) for v in e] for e in marks["eyes"]],
            "skin": [int(v) for v in marks["skin"]], "blink": bool(marks["blink"])}


def preview(canvas, marks, head, mouth_open):
    """Mouth closed, mouth open and mid-blink side by side, drawn by the video renderer."""
    ch, cw = canvas.shape[:2]
    check_marks(marks, size=(cw, ch))
    fake = SimpleNamespace(S=1.0, x_off=0, y_off=0, cfg={"expressions": {"x": to_config(marks)}, "mouth_open_max": mouth_open})
    a = canvas[..., 3:4].astype(np.float32) / 255.0
    flat = (canvas[..., :3] * a + np.array([92, 66, 78], np.float32) * (1 - a)).astype(np.uint8)
    x, y, w, h = (int(v) for v in head)
    crop = (max(0, x - 10), max(0, y - 10), min(cw, x + w + 10), min(ch, y + h + 20))
    panels = []
    for opened, blink in ((0.0, 0.0), (0.85, 0.0), (0.0, 1.0)):
        rgb = np.ascontiguousarray(flat.copy())
        # blink=1 also on non-blinking faces draws nothing, which is what the video does
        Renderer.draw_face(fake, rgb, "x", opened, blink)
        panels.append(rgb[crop[1]:crop[3], crop[0]:crop[2]])
    return Image.fromarray(np.concatenate(panels, axis=1))
