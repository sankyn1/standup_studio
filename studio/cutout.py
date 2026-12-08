"""Turn an AI generated picture into a character layer: remove the background, size it, line it up."""
import cv2
import numpy as np

CANVAS_W, CANVAS_H = 768, 1376
HEAD_TOP = 230          # where the top of the head sits, as in the Mic Bhai images
WEAK_MATCH = 0.6
BAD_BACKGROUND = ("The background is not one plain colour, so it cannot be removed. Ask your AI tool for a "
                  "\"plain solid pure green background, no shadow\" and upload the new image.")


def _is_chroma(rgb):
    r, g, b = (float(v) for v in rgb)
    return (g > 150 and g - max(r, b) > 80) or (min(r, b) > 150 and min(r, b) - g > 80)


def remove_background(rgba):
    """RGBA in, RGBA out with the background transparent."""
    alpha = rgba[..., 3]
    if (alpha < 10).mean() > 0.01:
        return rgba.copy()
    rgb = rgba[..., :3].astype(np.float32)
    h, w = alpha.shape
    edge = max(2, min(h, w) // 100)
    # the figure runs off the bottom, so only the top and upper sides are sure to be background
    border = np.concatenate([rgb[:edge].reshape(-1, 3), rgb[:h * 2 // 3, :edge].reshape(-1, 3),
                             rgb[:h * 2 // 3, -edge:].reshape(-1, 3)])
    key = np.median(border, axis=0)
    if (np.linalg.norm(border - key, axis=1) < 60).mean() < 0.85:
        raise ValueError(BAD_BACKGROUND)
    dist = np.linalg.norm(rgb - key, axis=2)
    out = rgba.copy()
    if _is_chroma(key):
        soft = np.clip((dist - 60) / 90.0, 0, 1)          # anywhere, so gaps between arm and body go too
        out[..., 3] = (soft * 255).astype(np.uint8)
        out[..., :3] = _despill(out[..., :3], key, soft)
    else:
        near = (dist < 40).astype(np.uint8)
        _, labels = cv2.connectedComponents(near, connectivity=4)
        touching = np.unique(np.concatenate([labels[0], labels[:h * 2 // 3, 0], labels[:h * 2 // 3, -1]]))
        bg = np.isin(labels, touching[touching != 0]) & (near == 1)
        mask = np.where(bg, 0, 255).astype(np.uint8)
        out[..., 3] = cv2.GaussianBlur(cv2.erode(mask, np.ones((3, 3), np.uint8)), (0, 0), 0.7)
    if (out[..., 3] > 128).mean() < 0.02:
        raise ValueError("Nothing was left after removing the background. Upload the character image itself.")
    return out


def _despill(rgb, key, soft):
    """Take the coloured fringe off the outline."""
    out = rgb.astype(np.int16)
    solid = (soft > 0.999).astype(np.uint8)
    fringe = cv2.erode(solid, np.ones((7, 7), np.uint8)) == 0
    r, g, b = out[..., 0], out[..., 1], out[..., 2]
    if key[1] > key[0]:     # green screen
        g[fringe] = np.minimum(g, np.maximum(r, b))[fringe]
    else:                   # magenta screen
        spill = np.maximum(np.minimum(r, b) - g, 0)
        r[fringe] -= spill[fringe]
        b[fringe] -= spill[fringe]
    return np.clip(out, 0, 255).astype(np.uint8)


def _warp(cut, scale, tx, ty, canvas_size=(CANVAS_W, CANVAS_H)):
    """Place `cut` on the character canvas: canvas = scale * source + (tx, ty)."""
    cw, ch = canvas_size
    a = cut[..., 3:4].astype(np.float32) / 255.0
    pre = np.concatenate([cut[..., :3].astype(np.float32) * a, a * 255.0], axis=2)
    if scale < 1:           # blur first so shrinking does not alias the outlines
        pre = cv2.GaussianBlur(pre, (0, 0), max(0.01, 0.45 * (1 / scale - 1)))
    m = np.float32([[scale, 0, tx], [0, scale, ty]])
    out = cv2.warpAffine(pre, m, (cw, ch), flags=cv2.INTER_LINEAR, borderValue=0)
    alpha = out[..., 3:4]
    rgb = np.where(alpha > 0.5, out[..., :3] * 255.0 / np.maximum(alpha, 0.5), 0)
    return np.clip(np.concatenate([rgb, alpha], axis=2) + 0.5, 0, 255).astype(np.uint8)


def place_base(cut, canvas_size=(CANVAS_W, CANVAS_H), head_top=None):
    """Centre the figure, bottom aligned, head near `head_top`. Returns (canvas, scale)."""
    cw, ch = canvas_size
    if head_top is None:
        head_top = HEAD_TOP if ch >= cw else int(round(ch * 0.14))
    ys, xs = np.nonzero(cut[..., 3] > 128)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    scale = min((ch - head_top) / (y1 - y0), cw / (x1 - x0))
    return _warp(cut, scale, cw / 2 - scale * (x0 + x1) / 2, ch - scale * y1 + 1.0, canvas_size), float(scale)   # +1: no faded bottom row


def _grey(rgba):
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    flat = rgba[..., :3].astype(np.float32) * a + 128.0 * (1 - a)
    return cv2.cvtColor(flat.astype(np.uint8), cv2.COLOR_RGB2GRAY)


def align(base_canvas, head, cut, initial_scale):
    """Find the base's head in `cut` and place `cut` so the two heads coincide. Returns (canvas, score)."""
    x, y, w, h = (int(v) for v in head)
    half = 0.5
    template = cv2.resize(_grey(base_canvas)[y:y + h, x:x + w], None, fx=half, fy=half, interpolation=cv2.INTER_AREA)
    grey = _grey(cut)
    pad = max(template.shape)
    best = None

    def search(factors):
        nonlocal best
        for f in factors:
            k = initial_scale * f * half
            size = (max(1, round(grey.shape[1] * k)), max(1, round(grey.shape[0] * k)))
            small = cv2.resize(grey, size, interpolation=cv2.INTER_AREA)
            small = cv2.copyMakeBorder(small, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=128)
            if small.shape[0] < template.shape[0] or small.shape[1] < template.shape[1]:
                continue
            _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(small, template, cv2.TM_CCOEFF_NORMED))
            if best is None or score > best[0]:
                best = (score, f, (loc[0] - pad) / half, (loc[1] - pad) / half)

    search(np.arange(0.88, 1.1201, 0.02))
    search(best[1] + np.arange(-0.015, 0.0151, 0.005))
    score, factor, found_x, found_y = best
    canvas_size = (base_canvas.shape[1], base_canvas.shape[0])
    # found_x/y: where the head box sits in the scaled source, in canvas pixels
    return _warp(cut, initial_scale * factor, x - found_x, y - found_y, canvas_size), float(score)
