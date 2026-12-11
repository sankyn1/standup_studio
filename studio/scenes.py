"""Multi-scene comedy environments: layered backdrops, midground props, and foreground props."""
import math
import numpy as np
import cv2
from . import depth25d as D25

SCENE_NAMES = ("stage", "living_room", "office", "cafe", "street", "phone_call")

SCENE_LABELS = {
    "stage": "Standup Club Stage",
    "living_room": "Living Room",
    "office": "Office Desk",
    "cafe": "Cozy Cafe",
    "street": "Street / Park",
    "phone_call": "Split-Screen Call",
}


def _rect(img, x0, y0, x1, y1, color, thick=-1):
    cv2.rectangle(img, (int(x0), int(y0)), (int(x1), int(y1)), color, thick, cv2.LINE_AA if thick > 0 else cv2.LINE_8)


def _round_box(img, x0, y0, x1, y1, r, color):
    x0, y0, x1, y1, r = int(x0), int(y0), int(x1), int(y1), max(1, int(r))
    cv2.rectangle(img, (x0 + r, y0), (x1 - r, y1), color, -1)
    cv2.rectangle(img, (x0, y0 + r), (x1, y1 - r), color, -1)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
        cv2.circle(img, (cx, cy), r, color, -1, cv2.LINE_AA)


def build_scene(scene_name, rw, rh):
    """Build (base_bgr_f32, light_bgr_f32, mid_bgra_f32, fg_bgra_f32) for non-stage movie scenes.

    All layers use BGR color ordering matching Renderer frames; mid/fg layers carry [0..1] alpha.
    """
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    sx, sy = rw / 1920.0, rh / 1080.0
    rng = np.random.RandomState(42)

    mid = np.zeros((rh, rw, 4), np.float32)
    fg = np.zeros((rh, rw, 4), np.float32)

    if scene_name == "living_room":
        # Warm teal-cream living room wall + wainscoting
        wall_t = np.clip(yy / (rh * 0.72), 0.0, 1.0)[..., None]
        top_c = np.array([62.0, 56.0, 44.0], np.float32)
        bot_c = np.array([46.0, 40.0, 34.0], np.float32)
        bg = top_c * (1 - wall_t) + bot_c * wall_t
        bg += rng.normal(0, 2.2, (rh, rw, 1)).astype(np.float32)
        bg_u8 = np.clip(bg, 0, 255).astype(np.uint8)
        # Floor & baseboard with 2.5D receding perspective planks + window sunbeams
        y_trim = int(0.68 * rh)
        D25.add_perspective_floor(bg_u8, y_trim, (52, 68, 94), (30, 40, 58), n_planks=14, sheen_cx=0.72, sheen_r=0.40)
        _rect(bg_u8, 0, y_trim - int(14 * sy), rw, y_trim, (82, 92, 108))
        # Framed wall art
        fx0, fx1 = int(0.16 * rw), int(0.32 * rw)
        fy0, fy1 = int(0.14 * rh), int(0.38 * rh)
        _rect(bg_u8, fx0, fy0, fx1, fy1, (54, 74, 104))
        _rect(bg_u8, fx0 + 10, fy0 + 10, fx1 - 10, fy1 - 10, (125, 165, 200))
        cv2.circle(bg_u8, (int((fx0 + fx1) * 0.5), int((fy0 + fy1) * 0.45)), int(34 * min(sx, sy)), (90, 185, 240), -1, cv2.LINE_AA)
        # Window on right wall
        wx0, wx1 = int(0.66 * rw), int(0.88 * rw)
        wy0, wy1 = int(0.10 * rh), int(0.46 * rh)
        _rect(bg_u8, wx0 - 12, wy0 - 12, wx1 + 12, wy1 + 12, (88, 96, 112))
        _rect(bg_u8, wx0, wy0, wx1, wy1, (195, 165, 130))
        _rect(bg_u8, (wx0 + wx1) // 2 - 4, wy0, (wx0 + wx1) // 2 + 4, wy1, (88, 96, 112))
        _rect(bg_u8, wx0, (wy0 + wy1) // 2 - 4, wx1, (wy0 + wy1) // 2 + 4, (88, 96, 112))

        # Sofa silhouette in midground behind actors
        mid_u8 = np.zeros((rh, rw, 4), np.uint8)
        _round_box(mid_u8, 0.14 * rw, 0.56 * rh, 0.86 * rw, 0.88 * rh, 28 * sx, (48, 54, 98, 255))
        _round_box(mid_u8, 0.11 * rw, 0.64 * rh, 0.19 * rw, 0.90 * rh, 18 * sx, (38, 44, 82, 255))
        _round_box(mid_u8, 0.81 * rw, 0.64 * rh, 0.89 * rw, 0.90 * rh, 18 * sx, (38, 44, 82, 255))
        mid = mid_u8.astype(np.float32)
        mid[..., 3] /= 255.0
        mid[..., :3] *= mid[..., 3:4]

        # Coffee table top in foreground
        fg_u8 = np.zeros((rh, rw, 4), np.uint8)
        _round_box(fg_u8, 0.24 * rw, 0.91 * rh, 0.76 * rw, rh, 14 * sx, (34, 48, 72, 255))
        _round_box(fg_u8, 0.44 * rw, 0.895 * rh, 0.54 * rw, 0.92 * rh, 6 * sx, (220, 224, 232, 255))
        fg = fg_u8.astype(np.float32)
        fg[..., 3] /= 255.0
        fg[..., :3] *= fg[..., 3:4]

        spot = np.exp(-(((xx - rw * 0.75) / max(320, rw * 0.35)) ** 2 + ((yy - rh * 0.30) / max(260, rh * 0.32)) ** 2))[..., None]
        light = spot * np.array([110.0, 150.0, 195.0], np.float32) * 0.45
        bg_u8 = D25.add_sunbeams(bg_u8, [(0.66 * rw, 0.14 * rh, 0.34 * rw, rh, 0.24 * rw)], beam_bgr=(195, 226, 255), intensity=0.14)

    elif scene_name == "office":
        # Crisp bright-slate modern 2.5D comedy office with glass partition, floor & whiteboard
        bg_u8 = np.full((rh, rw, 3), (68, 62, 56), np.uint8)
        D25.add_perspective_floor(bg_u8, int(0.70 * rh), (72, 66, 62), (44, 40, 38), n_planks=12, sheen_cx=0.50, sheen_r=0.42)
        # Glass pane divider backdrop
        _rect(bg_u8, int(0.06 * rw), int(0.08 * rh), int(0.94 * rw), int(0.70 * rh), (84, 78, 70))
        for gx in np.linspace(0.18 * rw, 0.84 * rw, 5):
            cv2.line(bg_u8, (int(gx), int(0.08 * rh)), (int(gx), int(0.70 * rh)), (54, 50, 46), max(2, int(4 * sx)))
        # Office whiteboard left-center
        wb0, wb1, wy0, wy1 = int(0.28 * rw), int(0.72 * rw), int(0.12 * rh), int(0.42 * rh)
        _rect(bg_u8, wb0 - 6, wy0 - 6, wb1 + 6, wy1 + 6, (105, 110, 118))
        _rect(bg_u8, wb0, wy0, wb1, wy1, (226, 230, 234))
        cv2.line(bg_u8, (wb0 + 30, wy0 + int(55 * sy)), (wb0 + int(220 * sx), wy0 + int(55 * sy)), (80, 95, 225), max(2, int(4 * sx)), cv2.LINE_AA)
        cv2.line(bg_u8, (wb0 + 30, wy0 + int(92 * sy)), (wb0 + int(340 * sx), wy0 + int(92 * sy)), (90, 90, 96), max(2, int(3 * sx)), cv2.LINE_AA)
        cv2.line(bg_u8, (wb0 + 30, wy0 + int(125 * sy)), (wb0 + int(280 * sx), wy0 + int(125 * sy)), (90, 90, 96), max(2, int(3 * sx)), cv2.LINE_AA)

        # Foreground office desk & open laptop
        fg_u8 = np.zeros((rh, rw, 4), np.uint8)
        _rect(fg_u8, 0, 0.82 * rh, rw, rh, (52, 68, 92, 255))
        _rect(fg_u8, 0, 0.80 * rh, rw, 0.82 * rh, (72, 92, 122, 255))
        # Laptop left
        lx = int(0.24 * rw)
        ly = int(0.68 * rh)
        _round_box(fg_u8, lx, ly, lx + int(170 * sx), ly + int(130 * sy), 8 * sx, (175, 182, 192, 255))
        cv2.circle(fg_u8, (lx + int(85 * sx), ly + int(62 * sy)), max(4, int(10 * sx)), (225, 230, 238, 255), -1, cv2.LINE_AA)
        # Coffee mug right
        mx = int(0.74 * rw)
        my = int(0.73 * rh)
        _round_box(fg_u8, mx, my, mx + int(46 * sx), my + int(76 * sy), 6 * sx, (215, 220, 230, 255))
        fg = fg_u8.astype(np.float32)
        fg[..., 3] /= 255.0
        fg[..., :3] *= fg[..., 3:4]

        bg_u8 = np.clip(bg_u8.astype(np.float32) + rng.normal(0, 1.8, (rh, rw, 1)), 0, 255).astype(np.uint8)
        spot = np.exp(-(((xx - rw * 0.50) / max(400, rw * 0.42)) ** 2 + ((yy - rh * 0.25) / max(300, rh * 0.35)) ** 2))[..., None]
        light = spot * np.array([155.0, 165.0, 175.0], np.float32) * 0.38

    elif scene_name == "cafe":
        # Warm 2.5D wood-paneled cafe with receding floor planks, pendant lamps & beams
        bg_u8 = np.full((rh, rw, 3), (38, 44, 62), np.uint8)
        D25.add_perspective_floor(bg_u8, int(0.68 * rh), (48, 68, 102), (28, 38, 58), n_planks=12, sheen_cx=0.50, sheen_r=0.42)
        for px in range(0, rw, max(16, int(72 * sx))):
            cv2.line(bg_u8, (px, int(0.55 * rh)), (px, rh), (26, 30, 44), max(2, int(3 * sx)))
        _rect(bg_u8, 0, 0.55 * rh, rw, 0.57 * rh, (64, 80, 108))
        # Menu chalkboard center-back
        _rect(bg_u8, int(0.32 * rw), int(0.10 * rh), int(0.68 * rw), int(0.42 * rh), (72, 92, 126))
        _rect(bg_u8, int(0.33 * rw), int(0.11 * rh), int(0.67 * rw), int(0.41 * rh), (28, 34, 30))
        # Pendant warm lamps
        for px in (int(0.24 * rw), int(0.76 * rw)):
            cv2.line(bg_u8, (px, 0), (px, int(0.16 * rh)), (25, 25, 28), max(2, int(4 * sx)))
            cv2.ellipse(bg_u8, (px, int(0.18 * rh)), (int(44 * sx), int(24 * sy)), 0, 180, 360, (44, 52, 66), -1, cv2.LINE_AA)
            cv2.circle(bg_u8, (px, int(0.185 * rh)), max(6, int(14 * sx)), (140, 215, 255), -1, cv2.LINE_AA)

        fg_u8 = np.zeros((rh, rw, 4), np.uint8)
        _round_box(fg_u8, 0.08 * rw, 0.80 * rh, 0.92 * rw, rh, 18 * sx, (42, 60, 92, 255))
        _rect(fg_u8, 0.08 * rw, 0.80 * rh, 0.92 * rw, 0.82 * rh, (68, 94, 134, 255))
        # Two coffee cups on bistro table
        for cx in (int(0.34 * rw), int(0.64 * rw)):
            _round_box(fg_u8, cx, int(0.73 * rh), cx + int(48 * sx), int(0.81 * rh), 8 * sx, (235, 232, 224, 255))
        fg = fg_u8.astype(np.float32)
        fg[..., 3] /= 255.0
        fg[..., :3] *= fg[..., 3:4]

        bg_u8 = np.clip(bg_u8.astype(np.float32) + rng.normal(0, 2.0, (rh, rw, 1)), 0, 255).astype(np.uint8)
        bg_u8 = D25.add_sunbeams(bg_u8, [(0.21 * rw, 0.19 * rh, 0.10 * rw, rh, 0.24 * rw), (0.73 * rw, 0.19 * rh, 0.62 * rw, rh, 0.24 * rw)], beam_bgr=(165, 222, 255), intensity=0.12)
        s1 = np.exp(-(((xx - rw * 0.24) / max(240, rw * 0.25)) ** 2 + ((yy - rh * 0.28) / max(240, rh * 0.30)) ** 2))
        s2 = np.exp(-(((xx - rw * 0.76) / max(240, rw * 0.25)) ** 2 + ((yy - rh * 0.28) / max(240, rh * 0.30)) ** 2))
        light = np.maximum(s1, s2)[..., None] * np.array([105.0, 175.0, 255.0], np.float32) * 0.50

    elif scene_name == "street":
        # Dusk twilight skyline + streetlamp + sidewalk
        sky_t = np.clip(yy / (rh * 0.74), 0.0, 1.0)[..., None]
        bg = np.array([72.0, 38.0, 42.0], np.float32) * (1 - sky_t) + np.array([128.0, 82.0, 96.0], np.float32) * sky_t
        bg_u8 = np.clip(bg, 0, 255).astype(np.uint8)
        # Distant city blocks
        bx = 0
        b_rng = np.random.RandomState(11)
        while bx < rw:
            bw = int(b_rng.randint(80, 190) * sx)
            bh = int(b_rng.randint(220, 480) * sy)
            y_top = int(0.74 * rh) - bh
            _rect(bg_u8, bx, y_top, bx + bw - 4, int(0.74 * rh), (38, 30, 42))
            bx += bw
        D25.add_perspective_floor(bg_u8, int(0.74 * rh), (68, 66, 76), (42, 40, 48), n_planks=10, sheen_cx=0.22, sheen_r=0.36)
        # Streetlamp post left-center
        lx = int(0.14 * rw)
        cv2.line(bg_u8, (lx, int(0.12 * rh)), (lx, int(0.76 * rh)), (28, 30, 34), max(4, int(10 * sx)))
        cv2.circle(bg_u8, (lx + int(34 * sx), int(0.14 * rh)), max(8, int(20 * sx)), (145, 225, 255), -1, cv2.LINE_AA)

        # Wooden park bench behind front actors
        mid_u8 = np.zeros((rh, rw, 4), np.uint8)
        for row_y in (0.64 * rh, 0.69 * rh, 0.74 * rh):
            _round_box(mid_u8, 0.28 * rw, row_y, 0.72 * rw, row_y + 26 * sy, 5 * sx, (38, 56, 86, 255))
        mid = mid_u8.astype(np.float32)
        mid[..., 3] /= 255.0
        mid[..., :3] *= mid[..., 3:4]

        spot = np.exp(-(((xx - (lx + 34 * sx)) / max(260, rw * 0.28)) ** 2 + ((yy - rh * 0.25) / max(260, rh * 0.34)) ** 2))[..., None]
        light = spot * np.array([115.0, 185.0, 255.0], np.float32) * 0.45

    elif scene_name == "phone_call":
        # Stylized split-screen studio backdrop with clean center glass bar
        bg_u8 = np.zeros((rh, rw, 3), np.uint8)
        _rect(bg_u8, 0, 0, rw // 2, rh, (56, 34, 46))
        _rect(bg_u8, rw // 2, 0, rw, rh, (36, 48, 62))
        fg_u8 = np.zeros((rh, rw, 4), np.uint8)
        cv2.line(fg_u8, (rw // 2, 0), (rw // 2, rh), (235, 225, 240, 220), max(3, int(6 * sx)))
        cv2.circle(fg_u8, (int(0.5 * rw), int(0.09 * rh)), max(10, int(18 * sx)), (92, 220, 120, 240), -1, cv2.LINE_AA)
        fg = fg_u8.astype(np.float32)
        fg[..., 3] /= 255.0
        fg[..., :3] *= fg[..., 3:4]
        light = np.zeros((rh, rw, 3), np.float32)

    else:
        bg_u8 = np.full((rh, rw, 3), (36, 26, 32), np.uint8)
        light = np.zeros((rh, rw, 3), np.float32)

    # Subtle room vignette
    vig = np.clip(1.0 - 0.32 * (((xx - rw * 0.5) / max(1.0, rw * 0.6)) ** 2 + ((yy - rh * 0.48) / max(1.0, rh * 0.6)) ** 2), 0.48, 1.0)[..., None]
    base = np.clip(bg_u8.astype(np.float32), 0, 255) * vig
    return base, light, mid, fg
