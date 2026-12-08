"""Frame renderer: drawn lip-sync mouth, expression switching, club background, captions."""
import os, json, math, shutil, subprocess, tempfile, multiprocessing
import concurrent.futures as cf
import numpy as np
import cv2
from PIL import Image
from .config import W, H, FPS
from .character import Character
from . import audio as A
from . import captions as C
from . import sfx

SEG_FRAMES = 90
_R = None   # per-process renderer


# --------------------------------------------------------------------------- renderer
def rot_about(cx, cy, deg, tx=0.0, ty=0.0, sc=1.0):
    r = math.radians(deg)
    c, s = math.cos(r) * sc, math.sin(r) * sc
    return np.array([[c, -s, cx - c * cx + s * cy + tx], [s, c, cy - s * cx - c * cy + ty], [0, 0, 1]], np.float64)


class Renderer:
    def __init__(self, spec):
        cv2.setNumThreads(1)
        self.spec = spec
        self.W = int(spec.get("width", W))
        self.H = int(spec.get("height", H))
        ch = Character(spec["char"])
        self.cfg = ch.cfg
        self.S, self.y_off, self.RGB, self.ALP = ch.load_layers(self.W, self.H)
        self.x_off = getattr(ch, "x_off", 0)
        S, x_off, y_off = self.S, self.x_off, self.y_off
        hm_cfg = self.cfg["head_mask"]
        hm = np.zeros((self.cfg["size"][1], self.cfg["size"][0]), np.float32)
        hm[:hm_cfg["y_max"], hm_cfg["x_min"]:hm_cfg["x_max"]] = 1
        hm = cv2.GaussianBlur(hm, (0, 0), 14)
        full_w = int(round(self.cfg["size"][0] * S))
        full_h = int(round(self.cfg["size"][1] * S))
        self.HM = Character.place_on_canvas(
            cv2.resize(hm, (full_w, full_h), interpolation=cv2.INTER_LINEAR),
            self.W, self.H, x_off, y_off,
        )[..., None]
        self.head_pivot = (self.cfg["head_pivot"][0] * S + x_off, self.cfg["head_pivot"][1] * S - y_off)
        self.stage_fx = bool(spec.get("stage_fx", True))
        self.bg_style = spec.get("bg_style", "brick")
        self.lighting = spec.get("lighting", "club" if self.stage_fx else "none")
        self.audience_type = spec.get("audience_type", "cheering" if self.stage_fx else "none")
        self.audience_pos = spec.get("audience_pos", "bottom")
        self.laugh_windows = spec.get("laugh_windows") or []
        self._build_background()
        self._build_stage_fx()
        d = np.load(spec["env_path"])
        self.env, self.hopen, self.envs = d["env"], d["hopen"], d["envs"]
        cd = spec["caps_dir"]
        self.caps = [np.array(Image.open(os.path.join(cd, f"c{i}.png")).convert("RGBA")) for i in range(spec["n_chunks"])]
        self.endc = self._opt(cd, "end")
        self.sign = self._opt(cd, "sign")
        if self.sign is not None:
            sc = 0.62 if self.H >= self.W else 0.44
            self.sign = cv2.resize(self.sign, (int(1080 * sc), int(400 * sc)), interpolation=cv2.INTER_AREA)
        self.spoil = self._opt(cd, "spoiler")
        self.wm = self._opt(cd, "watermark")
        if self.wm is not None:
            sc_w = 0.78 if self.H >= self.W else 0.88
            self.wm = cv2.resize(self.wm, (int(self.wm.shape[1] * sc_w), int(self.wm.shape[0] * sc_w)), interpolation=cv2.INTER_AREA)
        self.wm_pos = spec.get("watermark_pos", "top-right")
        self.wm_op = float(spec.get("watermark_opacity", 0.78))
        self.times = spec["timing"]
        self.exprs = spec["exprs"]
        self.dur, self.total = spec["dur"], spec["total"]
        rs = np.random.RandomState(9)
        self.blinks, tt = [], 1.5
        while tt < self.total:
            self.blinks.append(tt)
            tt += 2.2 + rs.rand() * 3.0
        self.cuts = [self.times[0][0]] + [self.times[i][0] for i in range(1, len(self.times)) if self.exprs[i] != self.exprs[i - 1]]
        g0 = int(self.H * 0.854)
        self.grad = (1 - 0.62 * np.clip((np.arange(self.H) - g0) / max(1.0, self.H - g0), 0, 1) ** 1.3).astype(np.float32)[:, None, None]

    @staticmethod
    def _opt(cd, name):
        p = os.path.join(cd, name + ".png")
        return np.array(Image.open(p).convert("RGBA")) if os.path.exists(p) else None

    def _build_background(self):
        rw, rh = self.W, self.H
        rng = np.random.RandomState(4)
        yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
        cx = rw * 0.5
        vig = 1 - 0.62 * np.clip(((xx - cx) / max(760.0, rw * 0.70)) ** 2 + ((yy - rh * 0.40) / max(760.0, rh * 0.73)) ** 2, 0, 1.4)
        style = self.bg_style

        if style == "curtain":
            # Vertical pleated velvet theatre curtain with subtle fabric sheen
            pleat = 0.5 + 0.5 * np.sin(xx / 34.0 + 0.4 * np.sin(xx / 110.0))
            fold = 0.55 + 0.45 * (pleat ** 1.35)
            # Crimson velvet in BGR
            bg = np.zeros((rh, rw, 3), np.float32)
            bg[..., 0] = 28.0 * fold
            bg[..., 1] = 18.0 * fold
            bg[..., 2] = 108.0 * fold
            bg += rng.normal(0, 3.5, (rh, rw, 1)).astype(np.float32)
            # Subtle dark valence shadow at top
            bg *= np.clip(0.55 + yy / 180.0, 0.55, 1.0)[..., None]
        elif style == "minimal":
            bg = np.full((rh, rw, 3), np.array([34.0, 24.0, 30.0], np.float32), np.float32)
            bg += rng.normal(0, 2.5, (rh, rw, 1)).astype(np.float32)
        else:
            # Classic brick ("brick") or dark club slate brick ("neon_brick")
            bg = np.zeros((rh, rw, 3), np.float32)
            bh, bw = 64, 150
            base_rgb = np.array([46, 48, 72]) if style == "neon_brick" else np.array([104, 50, 40])
            mortar = np.array([22, 20, 30], np.float32) if style == "neon_brick" else np.array([40, 26, 24], np.float32)
            for r in range(0, rh // bh + 2):
                off = (bw // 2) * (r % 2)
                for c in range(-1, rw // bw + 2):
                    x, y = c * bw - off, r * bh
                    tone = rng.uniform(0.78, 1.12)
                    col = base_rgb * tone + rng.uniform(-6, 6, 3)
                    cv2.rectangle(bg, (x + 3, y + 3), (x + bw - 3, y + bh - 3), tuple(float(v) for v in col[::-1]), -1)
            bg = np.where(bg.sum(2, keepdims=True) == 0, mortar, bg)
            bg = np.clip(bg + rng.normal(0, 5, (rh, rw, 1)).astype(np.float32), 0, 255)

        self.base = np.clip(bg, 0, 255) * 0.55 * vig[..., None]
        spot = np.exp(-(((xx - cx) / max(430.0, rw * 0.36)) ** 2 + ((yy - rh * 0.27) / max(360.0, rh * 0.32)) ** 2))[..., None]
        beam = np.clip(1 - np.abs(xx - cx) / (rw * 0.11 + yy * 0.42), 0, 1)[..., None] * np.clip(1 - yy / (rh * 0.85), 0, 1)[..., None]
        warm = np.array([0.80, 0.72, 1.0], np.float32) if style == "neon_brick" else np.array([0.60, 0.86, 1.0], np.float32)
        self.light = (spot * warm * 70 + beam * warm * 34).astype(np.float32)

    def _build_stage_fx(self):
        rw, rh = self.W, self.H
        qw, qh = rw // 4, rh // 4
        qyy, qxx = np.mgrid[0:qh, 0:qw].astype(np.float32)
        self._qxx, self._qyy = qxx * 4.0, qyy * 4.0
        self._qsize = (rw, rh)

        truss = np.zeros((72, rw, 4), np.uint8)
        cv2.rectangle(truss, (0, 0), (rw, 18), (16, 12, 14, 235), -1)
        cv2.line(truss, (0, 18), (rw, 18), (42, 34, 38, 240), 2)
        for bx in range(0, rw, 64):
            cv2.line(truss, (bx, 2), (bx + 32, 16), (34, 28, 32, 220), 2)
            cv2.line(truss, (bx + 32, 16), (bx + 64, 2), (34, 28, 32, 220), 2)
        self._can_xs = (140, 400, 640, 1280, 1520, 1780) if rw > rh else (120, 270, 810, 960)
        for cx in self._can_xs:
            cv2.rectangle(truss, (cx - 18, 16), (cx + 18, 38), (24, 20, 24, 250), -1, cv2.LINE_AA)
            cv2.ellipse(truss, (cx, 38), (18, 8), 0, 0, 360, (55, 50, 56, 255), -1, cv2.LINE_AA)
        self._truss = truss

        rng = np.random.RandomState(17)
        m_max_y = int(rh * 0.65)
        self._motes = [
            (float(rng.uniform(140, rw - 140)), float(rng.uniform(90, m_max_y)),
             int(rng.choice([3, 4, 5, 7])), float(rng.uniform(14, 34)), float(rng.uniform(0, 6.28)), i % 2)
            for i in range(24 if rw > rh else 18)
        ]

        low_shift = 42 if self.audience_pos == "low" else 0
        if rw > rh:
            seats = [
                (80,   965 + low_shift, 0.85, 0.2, 2),
                (210,  980 + low_shift, 0.80, 1.4, 2),
                (340,  995 + low_shift, 0.76, 2.7, 1),
                (475, 1015 + low_shift, 0.72, 0.8, 1),
                (635, 1035 + low_shift, 0.68, 3.3, 0),
                (1285, 1035 + low_shift, 0.68, 4.1, 0),
                (1445, 1015 + low_shift, 0.72, 1.9, 1),
                (1580, 995 + low_shift, 0.76, 4.6, 1),
                (1710, 980 + low_shift, 0.80, 2.3, 2),
                (1840, 965 + low_shift, 0.85, 5.4, 2),
            ]
            if self.audience_pos == "sides":
                seats = [s for s in seats if s[0] < 500 or s[0] > 1420]
        else:
            seats = [
                (72,  1765 + low_shift, 1.05, 0.2, 2),
                (182, 1790 + low_shift, 0.96, 1.5, 1),
                (292, 1825 + low_shift, 0.90, 2.7, 1),
                (430, 1855 + low_shift, 0.84, 0.9, 0),
                (650, 1855 + low_shift, 0.84, 3.6, 0),
                (788, 1825 + low_shift, 0.90, 4.4, 1),
                (898, 1790 + low_shift, 0.96, 2.1, 1),
                (1008, 1765 + low_shift, 1.05, 5.2, 2),
            ]
            if self.audience_pos == "sides":
                seats = [s for s in seats if s[0] < 320 or s[0] > 760]
        self._crowd = seats

    def _crowd_energy(self, t):
        energy = 0.0
        for w0, w1, kind in self.laugh_windows:
            if w0 - 0.15 <= t <= w1 + 0.55:
                up = np.clip((t - (w0 - 0.15)) / 0.28, 0.0, 1.0)
                dn = np.clip((w1 + 0.55 - t) / 0.65, 0.0, 1.0)
                amp = 1.0 if kind in ("laugh", "applause") else 0.72
                energy = max(energy, float(up * dn * amp))
        return energy

    def _moving_lights(self, t, e, crowd):
        """Sweeping club spotlight beams at 1/4 res (BGR float32 additive)."""
        boost = 1.0 + 0.22 * min(e, 1.0) + 0.35 * crowd
        if self.lighting == "neon":
            c1 = np.array([255.0, 55.0, 240.0], np.float32)
            c2 = np.array([255.0, 215.0, 40.0], np.float32)
            c3 = np.array([240.0, 90.0, 140.0], np.float32)
            boost *= 1.25
        elif self.lighting == "warm":
            c1 = np.array([75.0, 175.0, 255.0], np.float32)
            c2 = np.array([95.0, 200.0, 255.0], np.float32)
            c3 = np.array([75.0, 155.0, 245.0], np.float32)
            boost *= 0.72
        else:
            c1 = np.array([150.0, 62.0, 235.0], np.float32)
            c2 = np.array([75.0, 178.0, 255.0], np.float32)
            c3 = np.array([235.0, 165.0, 65.0], np.float32)

        if self.W > self.H:
            specs = [
                (140.0, 26.0, 0.56 + 0.28 * math.sin(t * 0.72), 0.25, c1),
                (1780.0, 26.0, -0.56 + 0.28 * math.sin(t * 0.61 + 1.8), 0.25, c2),
                (400.0, 26.0, 0.36 + 0.22 * math.sin(t * 0.95 + 0.9), 0.19, c3),
                (1520.0, 26.0, -0.36 + 0.22 * math.sin(t * 0.85 + 3.1), 0.19, c1),
            ]
        else:
            specs = [
                (120.0, 26.0, 0.42 + 0.28 * math.sin(t * 0.72), 0.24, c1),
                (960.0, 26.0, -0.42 + 0.28 * math.sin(t * 0.61 + 1.8), 0.24, c2),
                (270.0, 26.0, 0.22 + 0.20 * math.sin(t * 0.95 + 0.9), 0.17, c3),
                (810.0, 26.0, -0.22 + 0.20 * math.sin(t * 0.85 + 3.1), 0.17, c1),
            ]
        qh, qw = self._qxx.shape
        acc = np.zeros((qh, qw, 3), np.float32)
        for sx, sy, ang, spread, col in specs:
            dx = self._qxx - sx
            dy = np.maximum(1.0, self._qyy - sy)
            theta = np.arctan2(dx, dy)
            cone = np.clip(1.0 - np.abs(theta - ang) / spread, 0.0, 1.0) ** 1.8
            falloff = np.exp(-dy / max(850.0, self.H * 0.72)) * np.clip(dy / 70.0, 0.0, 1.0)
            acc += (cone * falloff)[..., None] * (col * (0.28 * boost))
        return cv2.resize(acc, self._qsize, interpolation=cv2.INTER_LINEAR)

    def _draw_motes(self, frame, t):
        rw, rh = self.W, self.H
        span = max(300, int(rh * 0.60))
        for x0, y0, r, spd, ph, cidx in self._motes:
            y = int((y0 - t * spd) % span + 70)
            x = int(x0 + 18.0 * math.sin(t * 0.8 + ph))
            if not (r + 2 < x < rw - r - 2 and r + 2 < y < rh - r - 2):
                continue
            al = 0.14 + 0.12 * math.sin(t * 2.1 + ph)
            col = np.array([155, 215, 255] if cidx == 0 else [190, 130, 255], np.float32)
            p = frame[y - r:y + r + 1, x - r:x + r + 1]
            frame[y - r:y + r + 1, x - r:x + r + 1] = p * (1.0 - al) + col * al

    def _draw_audience(self, frame, t, e, crowd):
        """Draw dark foreground comedy-club audience silhouettes with cheering/raised hands."""
        rw, rh = self.W, self.H
        y_base = rh - (320 if rw > rh else 400)
        layer = np.zeros((rh - y_base, rw, 3), np.uint8)
        mask = np.zeros((rh - y_base, rw), np.uint8)
        rim = np.zeros((rh - y_base, rw), np.uint8)
        sil_col = (18, 12, 16)
        rim_col = (68, 78, 102)
        idle_wave = 0.14 * max(0.0, math.sin(t * 1.4)) * min(1.0, e * 1.4)
        cheer = max(crowd, idle_wave)

        def paint(fn, *args):
            fn(mask, *args, 255, -1, cv2.LINE_AA)
            fn(rim, *args, 255, 3, cv2.LINE_AA)

        for cx, by, sc, ph, lv in self._crowd:
            bob = int(round((2.5 + 11.0 * crowd) * abs(math.sin(t * (2.2 + 4.8 * crowd) + ph))))
            hy = int(by - y_base - bob)
            paint(cv2.ellipse, (cx, hy + int(128 * sc)), (int(68 * sc), int(96 * sc)), 0, 0, 360)
            paint(cv2.circle, (cx, hy), int(34 * sc))

            if self.audience_type == "cheering" and lv > 0 and cheer > 0.04:
                lift = cheer
                sides = (-1, 1) if lv == 2 else ((-1,) if cx < rw // 2 else (1,))
                for side in sides:
                    sx = int(cx + side * 42 * sc)
                    sy = int(hy + 48 * sc)
                    wave = math.sin(t * 9.5 + ph + side)
                    hx = int(cx + side * (50 + 18 * wave) * sc)
                    hy_hand = int(hy + (36 - 128 * lift - 16 * abs(wave)) * sc)
                    ex = int((sx + hx) * 0.5 + side * 14 * sc)
                    ey = int((sy + hy_hand) * 0.5 + 14 * sc)
                    pts = np.array([[sx, sy], [ex, ey], [hx, hy_hand]], np.int32)
                    cv2.polylines(mask, [pts], False, 255, max(10, int(17 * sc)), cv2.LINE_AA)
                    cv2.polylines(rim, [pts], False, 255, max(13, int(20 * sc)), cv2.LINE_AA)
                    paint(cv2.ellipse, (hx, hy_hand), (max(9, int(13 * sc)), max(11, int(16 * sc))), int(-15 * side * wave), 0, 360)
                    for f_ang in (-0.42, 0.0, 0.42):
                        fx = int(hx + math.sin(f_ang + 0.25 * wave) * 16 * sc)
                        fy = int(hy_hand - math.cos(f_ang) * 18 * sc)
                        cv2.line(mask, (hx, hy_hand), (fx, fy), 255, max(4, int(6 * sc)), cv2.LINE_AA)
                        cv2.line(rim, (hx, hy_hand), (fx, fy), 255, max(6, int(8 * sc)), cv2.LINE_AA)

        rim_only = np.clip(rim.astype(np.int16) - mask.astype(np.int16), 0, 255).astype(np.uint8)
        layer[rim_only > 0] = rim_col
        layer[mask > 0] = sil_col
        comb = np.maximum(mask, rim_only)
        al = cv2.GaussianBlur(comb.astype(np.float32) / 255.0, (0, 0), 0.7)[..., None]
        roi = frame[y_base:rh]
        frame[y_base:rh] = roi * (1.0 - al) + layer.astype(np.float32) * al

    # ---- helpers
    def blink(self, t):
        m = 0.0
        for b0 in self.blinks:
            d = t - b0
            if -0.06 < d < 0.13:
                m = max(m, 1 - abs(d - 0.035) / 0.095)
        return float(np.clip(m, 0, 1))

    def chunk_at(self, t):
        for i, (s, e) in enumerate(self.times):
            if s <= t < e:
                return i
        return len(self.times) - 1 if t < self.dur + 0.05 else None

    def overlay(self, dst, src, x, y, op=1.0):
        h, w = src.shape[:2]
        y0, y1, x0, x1 = max(0, y), min(self.H, y + h), max(0, x), min(self.W, x + w)
        if y1 <= y0 or x1 <= x0:
            return
        s = src[y0 - y:y1 - y, x0 - x:x1 - x]
        al = (s[..., 3:4].astype(np.float32) / 255.0) * op
        dst[y0:y1, x0:x1] = dst[y0:y1, x0:x1] * (1 - al) + s[..., 2::-1] * al

    # ---- face
    def draw_face(self, rgb, name, h, bk):
        S, x_off, y_off = self.S, getattr(self, "x_off", 0), self.y_off
        e = self.cfg["expressions"][name]
        if bk > 0.05 and h < 0.5 and e.get("blink", True) and len(e["eyes"]) == 2:
            sk = tuple(int(v) for v in e["skin"])
            for (ex, ey, ew, eh) in e["eyes"]:
                cx, cy = int((ex + ew / 2) * S + x_off), int((ey + eh / 2) * S - y_off)
                ax, ay = int((ew / 2 + 9) * S), int((eh / 2 + 9) * S)
                if bk > 0.6:
                    cv2.ellipse(rgb, (cx, cy), (ax, ay), 0, 0, 360, sk, -1, cv2.LINE_AA)
                    cv2.ellipse(rgb, (cx, cy + int(eh * S * 0.12)), (int(ew / 2 * S), int(eh * 0.22 * S)), 0, 15, 165,
                                (40, 28, 26), max(4, int(3.4 * S)), cv2.LINE_AA)
                else:
                    cv2.ellipse(rgb, (cx, cy - int(eh * S * 0.2)), (ax, int(ay * 0.62)), 0, 0, 360, sk, -1, cv2.LINE_AA)
        m = e["mouth"]
        xl, xr, cy_src = m["xl"], m["xr"], np.array(m["cy"])
        xs = np.arange(xl, xl + len(cy_src)) * S + x_off
        ys = cy_src * S - y_off
        n = len(xs)
        u = np.linspace(0, 1, n)
        prof = np.sin(np.pi * u) ** 0.75
        th = max(4, int(self.cfg.get("mouth_line_px", 4.4) * S))
        ink = (34, 22, 20)
        top = np.stack([xs, ys], 1)
        if h < 0.07:
            cv2.polylines(rgb, [top.astype(np.int32)], False, ink, th, cv2.LINE_AA)
            return
        hp = h * self.cfg.get("mouth_open_max", 27) * S
        low = ys + hp * prof
        x0, x1 = int(xs.min()) - 24, int(xs.max()) + 24
        y0, y1 = int(ys.min()) - 26, int(low.max()) + 26
        patch = rgb[y0:y1, x0:x1].astype(np.float32)
        off = np.array([x0, y0])
        poly = np.concatenate([top, np.stack([xs[::-1], low[::-1]], 1)]) - off
        mk = np.zeros(patch.shape[:2], np.uint8)
        cv2.fillPoly(mk, [poly.astype(np.int32)], 255, cv2.LINE_AA)
        a = (mk.astype(np.float32) / 255.0)[..., None]
        patch = patch * (1 - a) + np.array([72, 18, 28], np.float32) * a
        if hp > 14 * S:   # tongue
            tm = np.zeros(mk.shape, np.uint8)
            cv2.ellipse(tm, (int(xs.mean() - x0), int(low[n // 2] - 0.30 * hp - y0)),
                        (int((xr - xl) * S * 0.24), int(hp * 0.26)), 0, 0, 360, 255, -1, cv2.LINE_AA)
            ta = (tm.astype(np.float32) / 255.0)[..., None] * a
            patch = patch * (1 - ta) + np.array([222, 96, 108], np.float32) * ta
        if hp > 9 * S:    # teeth
            tth = min(0.34 * hp, 12 * S)
            i0, i1 = int(n * 0.07), int(n * 0.93)
            tp = np.concatenate([np.stack([xs[i0:i1], ys[i0:i1]], 1),
                                 np.stack([xs[i0:i1][::-1], (ys[i0:i1] + tth * prof[i0:i1] ** 0.6)[::-1]], 1)]) - off
            tm = np.zeros(mk.shape, np.uint8)
            cv2.fillPoly(tm, [tp.astype(np.int32)], 255, cv2.LINE_AA)
            ta = (tm.astype(np.float32) / 255.0)[..., None] * a
            patch = patch * (1 - ta) + np.array([250, 248, 244], np.float32) * ta
        patch = np.clip(patch, 0, 255).astype(np.uint8).copy()
        cv2.polylines(patch, [(top - off).astype(np.int32)], False, ink, th, cv2.LINE_AA)
        cv2.polylines(patch, [(np.stack([xs, low], 1) - off).astype(np.int32)], False, ink, th, cv2.LINE_AA)
        rgb[y0:y1, x0:x1] = patch

    def make_chara(self, name, h, bk):
        rgb = self.RGB[name].copy()
        self.draw_face(rgb, name, h, bk)
        al = self.ALP[name]
        return np.dstack([rgb.astype(np.float32)[..., ::-1] * al[..., None], al])   # premultiplied BGR + alpha

    # ---- one frame (returns BGR uint8)
    def frame(self, fi):
        sp = self.spec
        t = fi / FPS
        e = float(self.envs[fi])
        h = float(self.hopen[fi]) if t < self.dur + 0.2 else 0.0
        bk = self.blink(t)
        ci = self.chunk_at(t)
        cur = self.exprs[ci] if ci is not None else self.exprs[-1]
        cs = self.times[ci][0] if ci is not None else self.times[-1][0]
        prev = self.exprs[ci - 1] if (ci is not None and ci > 0) else cur
        flick = 0.96 + 0.04 * math.sin(t * 3.1) + 0.02 * math.sin(t * 11.7)
        crowd = self._crowd_energy(t) if self.audience_type != "none" else 0.0
        frame = self.base + self.light * flick
        if self.lighting in ("club", "neon"):
            frame = frame + self._moving_lights(t, e, crowd)
            self._draw_motes(frame, t)
        elif self.lighting == "warm":
            frame = frame + self._moving_lights(t, e, crowd) * 0.55
            self._draw_motes(frame, t)
        chara = self.make_chara(cur, h, bk)
        fcr = (t - cs) / 0.14
        if prev != cur and 0 <= fcr < 1:
            f = fcr * fcr * (3 - 2 * fcr)
            chara = self.make_chara(prev, h, bk) * (1 - f) + chara * f
        head, body = chara * self.HM, chara * (1 - self.HM)
        pulse = 0.0
        if sp.get("punch", True):
            for c in self.cuts:
                d = t - c
                if 0 <= d < 0.5:
                    pulse += 0.034 * math.exp(-d / 0.16)
        zoom = 1.0 + 0.05 * (t / self.total) + 0.010 * min(e, 1) + pulse
        Cam = rot_about(self.W * 0.5, self.H * 0.40, 0, 0, 0, zoom)
        Bm = rot_about(self.W * 0.5, self.H * 0.91, 0.5 * math.sin(t * 1.1), 2 * math.sin(t * 0.8), 4 * e)
        hr = 1.1 * math.sin(t * 1.9) + 2.0 * e * math.sin(t * 7.4)
        Hm = rot_about(self.head_pivot[0], self.head_pivot[1], hr, 3 * math.sin(t * 1.3), -6 * e)
        Mb, Mh = Cam @ Bm, Cam @ Bm @ Hm
        wb = cv2.warpAffine(body, Mb[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
        wh = cv2.warpAffine(head, Mh[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
        frame = frame * (1 - wb[..., 3:4]) + wb[..., :3]
        frame = frame * (1 - wh[..., 3:4]) + wh[..., :3]
        frame = frame * self.grad
        if self.audience_type != "none":
            self._draw_audience(frame, t, e, crowd)
        if self.lighting in ("club", "neon"):
            self.overlay(frame, self._truss, 0, 0, 1.0)
            for cx in self._can_xs:
                cv2.circle(frame, (cx, 38), 10, (180, 215, 255), -1, cv2.LINE_AA)
        if self.sign is not None:
            sf = 0.92 + 0.08 * math.sin(t * 5.3) * (1 if int(t * 2) % 9 else 0.4)
            sign_y = -18 if self.H >= self.W else -34
            self.overlay(frame, self.sign, (self.W - self.sign.shape[1]) // 2, sign_y, sf)
        if self.wm is not None:
            wh_px, ww_px = self.wm.shape[:2]
            top_y = 58 if self.lighting in ("club", "neon") else 28
            if self.H >= self.W and self.sign is not None and ww_px > 320 and self.wm_pos in ("top-left", "top-right"):
                top_y = 152
            bot_y = self.H - wh_px - 28
            pos_map = {
                "top-left": (28, top_y),
                "top-right": (self.W - ww_px - 28, top_y),
                "bottom-left": (28, bot_y),
                "bottom-right": (self.W - ww_px - 28, bot_y),
                "center-top": ((self.W - ww_px) // 2, (192 if self.sign is not None else top_y) if self.H >= self.W else (122 if self.sign is not None else top_y)),
            }
            wx, wy = pos_map.get(self.wm_pos, (self.W - ww_px - 28, top_y))
            self.overlay(frame, self.wm, wx, wy, self.wm_op)
        ss = sp.get("spoiler_secs", 4.2)
        if self.spoil is not None and t < ss:
            sp_x = (self.W - self.spoil.shape[1]) // 2
            self.overlay(frame, self.spoil, sp_x, -30, min(1, t / 0.3) * min(1, (ss - t) / 0.5) * (0.85 + 0.15 * math.sin(t * 9)))
        cap_y = sp.get("caption_y", 1380 if self.H >= self.W else self.H - 360)
        if t > self.dur + 0.15:
            if self.endc is not None:
                self.overlay(frame, self.endc, (self.W - self.endc.shape[1]) // 2, cap_y, min(1, (t - self.dur - 0.15) / 0.4))
        elif ci is not None:
            cap_im = self.caps[ci]
            self.overlay(frame, cap_im, (self.W - cap_im.shape[1]) // 2, cap_y, min(1, (t - cs) / 0.09 + 0.25))
        return np.clip(frame, 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------- worker side
def _init(spec):
    global _R
    _R = Renderer(spec)


def _encode_segment(job):
    idx, f0, f1, out, ffmpeg = job
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{_R.W}x{_R.H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-g", str(FPS), out + ".part.mp4"]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(f0, f1):
        p.stdin.write(_R.frame(fi).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed while encoding a segment")
    os.replace(out + ".part.mp4", out)
    return idx, f1 - f0


ASPECT_SIZES = {
    "9:16": (1080, 1920),
    "16:9": (1920, 1080),
}


# --------------------------------------------------------------------------- public API
def render_video(audio_path, chunks, timing, char_name, out_path, *, tail=2.4, end_text="", sign_text="ROAST NIGHT",
                 spoiler_text="", preview_seconds=None, workers=None, caption_y=None, punch=True,
                 stage_fx=True, auto_laugh=True, laugh_volume=0.42, aspect="9:16",
                 bg_style="brick", lighting=None, audience_type=None, audience_pos="bottom",
                 watermark_on=True, watermark_name="Mic Down", watermark_handle="@micd.own",
                 watermark_pos="top-right", watermark_opacity=0.78, progress=None):
    """chunks: list of {'text','expr'}; timing: [[start,end],...] in seconds."""
    rw, rh = ASPECT_SIZES.get(aspect, (W, H))
    if caption_y is None:
        caption_y = 1380 if rh >= rw else rh - 360
    if lighting is None:
        lighting = "club" if stage_fx else "none"
    if audience_type is None:
        audience_type = "cheering" if stage_fx else "none"
    prog = progress or (lambda frac, msg="": None)
    tmp = tempfile.mkdtemp(prefix="standup_")
    try:
        prog(0.01, "Reading audio")
        x = A.decode_mono16k(audio_path)
        dur = len(x) / 16000.0
        total = dur + tail
        n_frames_total = int(round(total * FPS))
        env = A.envelope(x, FPS, n_frames_total + 6, dur)
        hopen = np.clip((env - 0.05) / 0.75, 0, 1) ** 0.85
        hopen = np.convolve(hopen, [0.25, 0.5, 0.25], mode="same")
        envs = np.convolve(env, np.ones(7) / 7, mode="same")
        env_path = os.path.join(tmp, "env.npz")
        np.savez(env_path, env=env, hopen=hopen, envs=envs)
        laugh_windows = []
        join_audio = audio_path
        if auto_laugh or audience_type != "none" or lighting != "none":
            reactions, laugh_windows = sfx.plan_reactions(x, chunks, timing, dur, tail=tail)
            if auto_laugh and reactions and laugh_volume > 0:
                prog(0.02, "Mixing crowd laughter")
                mixed = os.path.join(tmp, "mixed.wav")
                sfx.mix_sfx(audio_path, mixed, reactions, total, volume=laugh_volume)
                join_audio = mixed
        prog(0.03, "Drawing captions")
        caps_dir = os.path.join(tmp, "caps")
        C.render_images(
            caps_dir, [c["text"] for c in chunks], end_text, sign_text, spoiler_text,
            watermark_name=(watermark_name if watermark_on else ""),
            watermark_handle=(watermark_handle if watermark_on else ""),
        )
        spec = {"char": char_name, "caps_dir": caps_dir, "timing": timing, "exprs": [c["expr"] for c in chunks],
                "n_chunks": len(chunks), "dur": dur, "total": total, "env_path": env_path, "caption_y": caption_y,
                "punch": punch, "spoiler_secs": 4.2, "stage_fx": stage_fx, "laugh_windows": laugh_windows,
                "width": rw, "height": rh, "bg_style": bg_style, "lighting": lighting,
                "audience_type": audience_type, "audience_pos": audience_pos,
                "watermark_pos": watermark_pos, "watermark_opacity": watermark_opacity}
        last = n_frames_total if preview_seconds is None else min(n_frames_total, int(preview_seconds * FPS))
        ff = A.ffmpeg_exe()
        jobs = []
        for k, f0 in enumerate(range(0, last, SEG_FRAMES)):
            jobs.append((k, f0, min(last, f0 + SEG_FRAMES), os.path.join(tmp, f"seg_{k:04d}.mp4"), ff))
        if workers is None:
            workers = max(1, min(4, (os.cpu_count() or 2) // 2))
        done = 0
        if workers == 1:
            _init(spec)
            for j in jobs:
                _encode_segment(j)
                done += j[2] - j[1]
                prog(0.05 + 0.9 * done / last, f"Rendering frames {done}/{last}")
        else:
            ctx = multiprocessing.get_context("spawn")
            with cf.ProcessPoolExecutor(max_workers=workers, mp_context=ctx, initializer=_init, initargs=(spec,)) as ex:
                for _, n in ex.map(_encode_segment, jobs):
                    done += n
                    prog(0.05 + 0.9 * done / last, f"Rendering frames {done}/{last}")
        prog(0.96, "Joining video and audio")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as f:
            for j in jobs:
                f.write("file '" + j[3].replace("\\", "/") + "'\n")
        vid_len = last / FPS
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        part = out_path + ".part.mp4"
        cmd = [ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", join_audio, "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-af", "apad", "-t", f"{vid_len:.3f}", "-movflags", "+faststart", part]
        if subprocess.run(cmd).returncode != 0:
            raise RuntimeError("ffmpeg failed while joining the video")
        os.replace(part, out_path)
        prog(1.0, "Done")
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
