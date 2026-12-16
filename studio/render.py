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
from . import depth25d as D25
from . import rig as RIG
from . import scenes as SC
from . import sfx
from . import vector_rig as VR
from .vector_char import list_movie_characters, load_movie_character

SEG_FRAMES = 90
_R = None   # per-process renderer


# --------------------------------------------------------------------------- renderer
def rot_about(cx, cy, deg, tx=0.0, ty=0.0, sc=1.0):
    r = math.radians(deg)
    c, s = math.cos(r) * sc, math.sin(r) * sc
    return np.array([[c, -s, cx - c * cx + s * cy + tx], [s, c, cy - s * cx - c * cy + ty], [0, 0, 1]], np.float64)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _smoothstep(u):
    u = _clamp(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


class Renderer:
    def __init__(self, spec):
        cv2.setNumThreads(1)
        self.spec = spec
        self.W = int(spec.get("width", W))
        self.H = int(spec.get("height", H))
        self.fps = max(12, min(60, int(spec.get("fps", FPS))))
        self.res_scale = self.W / (1920.0 if self.W > self.H else 1080.0)
        self.dur, self.total = spec["dur"], spec["total"]
        self.cast_spec = spec.get("cast")
        self.layout = spec.get("layout", "stage")
        self.speakers = spec.get("speakers")
        self.reactions = spec.get("reactions")
        self.cams = spec.get("cams")
        self.motions = spec.get("motions")
        self.gestures = spec.get("gestures")
        self.actions = spec.get("actions") or self.gestures
        self.facings = spec.get("facings")
        self.cinema_cam = bool(spec.get("cinema_cam", False))
        self.face_each_other = bool(spec.get("face_each_other", False))
        if self.cast_spec:
            self._init_cast()
        else:
            ch = Character(spec["char"])
            self.cfg = ch.cfg
            self.src_w = ch.src_w
            self.flip_x = False
            self.S, self.y_off, self.RGB, self.ALP = ch.load_layers(self.W, self.H)
            self.x_off = getattr(ch, "x_off", 0)
            self.HM = self._build_hm(ch, self.S, self.x_off, self.y_off)
            self.head_pivot = (self.cfg["head_pivot"][0] * self.S + self.x_off,
                               self.cfg["head_pivot"][1] * self.S - self.y_off)
            self.rig = RIG.PuppetRig(ch, self.S, self.W, self.H, self.x_off, self.y_off, flip_x=False) if ch.cfg.get("rig") else None
        self.stage_fx = bool(spec.get("stage_fx", True))
        self.bg_style = spec.get("bg_style", "brick")
        self.lighting = spec.get("lighting", "club" if self.stage_fx else "none")
        self.audience_type = spec.get("audience_type", "cheering" if self.stage_fx else "none")
        self.audience_pos = spec.get("audience_pos", "bottom")
        self.laugh_windows = spec.get("laugh_windows") or []
        self._build_background()
        self._build_stage_fx()
        self._init_scenes()
        d = np.load(spec["env_path"])
        self.env, self.hopen, self.envs = d["env"], d["hopen"], d["envs"]
        cd = spec["caps_dir"]
        self.caps = [self._scale_overlay(np.array(Image.open(os.path.join(cd, f"c{i}.png")).convert("RGBA")))
                     for i in range(spec["n_chunks"])]
        self.endc = self._scale_overlay(self._opt(cd, "end"))
        self.sign = self._opt(cd, "sign")
        if self.sign is not None:
            sc = (0.62 if self.H >= self.W else 0.44) * self.res_scale
            self.sign = cv2.resize(self.sign, (max(1, int(1080 * sc)), max(1, int(400 * sc))), interpolation=cv2.INTER_AREA)
        self.spoil = self._scale_overlay(self._opt(cd, "spoiler"))
        self.wm = self._opt(cd, "watermark")
        if self.wm is not None:
            sc_w = (0.78 if self.H >= self.W else 0.88) * self.res_scale
            self.wm = cv2.resize(self.wm, (max(1, int(self.wm.shape[1] * sc_w)), max(1, int(self.wm.shape[0] * sc_w))), interpolation=cv2.INTER_AREA)
        self.wm_pos = spec.get("watermark_pos", "top-right")
        self.wm_op = float(spec.get("watermark_opacity", 0.78))
        self.times = spec["timing"]
        chunk_texts = spec.get("chunk_texts") or []
        self.word_caps = [
            C.load_word_variants(cd, i, chunk_texts[i], float(self.times[i][0]), float(self.times[i][1]), scale_fn=self._scale_overlay)
            if i < len(chunk_texts) else []
            for i in range(spec["n_chunks"])
        ]
        self.exprs = spec["exprs"]
        rs = np.random.RandomState(9)
        self.blinks, tt = [], 1.5
        while tt < self.total:
            self.blinks.append(tt)
            tt += 2.2 + rs.rand() * 3.0
        self.cuts = [self.times[0][0]] + [
            self.times[i][0] for i in range(1, len(self.times))
            if self.exprs[i] != self.exprs[i - 1]
            or (self.speakers and self.speakers[i] != self.speakers[i - 1])
        ]
        g0 = int(self.H * 0.854)
        self.grad = (1 - 0.62 * np.clip((np.arange(self.H) - g0) / max(1.0, self.H - g0), 0, 1) ** 1.3).astype(np.float32)[:, None, None]

    def _scale_overlay(self, im):
        if im is None or abs(self.res_scale - 1.0) < 0.02:
            return im
        nw = max(1, int(round(im.shape[1] * self.res_scale)))
        nh = max(1, int(round(im.shape[0] * self.res_scale)))
        return cv2.resize(im, (nw, nh), interpolation=cv2.INTER_AREA)

    def _init_scenes(self):
        default_sc = self.spec.get("scene") or "stage"
        raw = self.spec.get("scenes") or []
        sticky = []
        cur = default_sc
        for i in range(max(1, len(self.spec.get("timing", [])))):
            cand = raw[i] if i < len(raw) and raw[i] else None
            if cand:
                cur = cand
            sticky.append(cur)
        self.scenes_list = sticky
        self.transitions = self.spec.get("transitions") or []
        self._scene_layers = {}
        for sc_name in set(sticky):
            if sc_name != "stage":
                self._scene_layers[sc_name] = SC.build_scene(sc_name, self.W, self.H)

    def _scene_bg(self, sc_name, t, e, crowd, flick):
        if sc_name == "stage":
            f = self.base + self.light * flick
            if self.lighting in ("club", "neon"):
                f = f + self._moving_lights(t, e, crowd)
                self._draw_motes(f, t)
            elif self.lighting == "warm":
                f = f + self._moving_lights(t, e, crowd) * 0.55
                self._draw_motes(f, t)
            return f, None, None
        base, light, mid, fg = self._scene_layers[sc_name]
        return base + light * flick, mid, fg

    def _render_vector_actor_frame(self, a, idx, prev_idx, is_spk, cur_e, t, cs, h, dh, bk_a, crowd, walk_dx, walk_dy, cur_sc, cx_override=None, th_override=None, dim=1.0):
        # Determine facing yaw (motion travel direction -> explicit [facing:] -> default stage angle)
        yaw = a.default_yaw
        if abs(walk_dx) > 2.0:
            mot = self.motions[idx] if (self.motions and idx < len(self.motions)) else ""
            if mot == "enter_left" or mot == "exit_right":
                yaw = 0.82
            elif mot == "enter_right" or mot == "exit_left":
                yaw = -0.82
        elif is_spk and self.facings and idx < len(self.facings) and self.facings[idx]:
            f_tag = self.facings[idx]
            yaw = -0.62 if f_tag == "left" else (0.62 if f_tag == "right" else 0.0)

        def _act_for(c_i, spk_flag):
            explicit = self.actions[c_i] if (self.actions and c_i < len(self.actions)) else None
            if spk_flag:
                if abs(walk_dx) > 2.0:
                    return "run" if explicit == "run" else "walk"
                if explicit:
                    return explicit
                return "sit" if cur_sc == "cafe" else "talk"
            if abs(walk_dx) > 2.0:
                return "walk"
            if crowd > 0.35 or (self.reactions and c_i < len(self.reactions) and self.reactions[c_i].get(a.cid) == "laughing"):
                return "laugh_hard" if (a.phase % 2.0) < 1.0 else "clap"
            return "sit" if cur_sc == "cafe" else "idle"

        cur_act = _act_for(idx, is_spk)
        prev_is_spk = bool(self.speakers and self.speakers[prev_idx] == a.cid)
        prev_act = _act_for(prev_idx, prev_is_spk)
        pose = VR.pose_at(cur_act, t, e=float(self.envs[min(len(self.envs) - 1, int(round(t * self.fps)))]) if is_spk else 0.0, facing=yaw, phase=a.phase)
        if prev_act != cur_act and 0.0 <= (t - cs) < 0.25:
            p0 = VR.pose_at(prev_act, t, e=0.0, facing=yaw, phase=a.phase)
            pose = VR.blend_pose(p0, pose, _smoothstep((t - cs) / 0.25))

        # Look toward active speaker or opposite listeners
        look_x = 0.0
        if self.cast_spec and self.speakers and not is_spk:
            spk_actor = self.actors.get(self.speakers[idx])
            if spk_actor:
                look_x = _clamp((spk_actor.cx - a.cx) / max(1.0, self.W * 0.25), -1.0, 1.0)
        elif abs(yaw) > 0.1:
            look_x = 0.35 if yaw > 0 else -0.35

        cx_draw = (cx_override if cx_override is not None else a.cx) + walk_dx
        th_draw = th_override if th_override is not None else a.target_h
        ground_y = a.bottom_y + walk_dy
        layer = VR.render_vector_actor(
            a.vector, self.W, self.H, cx_draw, ground_y, th_draw, pose,
            expr=cur_e, mouth_h=(h if is_spk else 0.0), mouth_dh=(dh if is_spk else 0.0),
            blink_m=bk_a, look_x=look_x, dim=dim,
        )
        return layer

    def _draw_bgra_layer(self, dst, layer):
        if layer is None:
            return dst
        al = layer[..., 3:4]
        return dst * (1.0 - al) + layer[..., :3]

    def _build_hm(self, ch, S, x_off, y_off, flip_x=False):
        hm_cfg = ch.cfg["head_mask"]
        hm = np.zeros((ch.cfg["size"][1], ch.cfg["size"][0]), np.float32)
        hm[:hm_cfg["y_max"], hm_cfg["x_min"]:hm_cfg["x_max"]] = 1
        if flip_x:
            hm = hm[:, ::-1]
        hm = cv2.GaussianBlur(hm, (0, 0), 14)
        full_w = int(round(ch.cfg["size"][0] * S))
        full_h = int(round(ch.cfg["size"][1] * S))
        return Character.place_on_canvas(
            cv2.resize(hm, (full_w, full_h), interpolation=cv2.INTER_LINEAR),
            self.W, self.H, x_off, y_off,
        )[..., None]

    def _stage_slots(self, n):
        rw, rh = self.W, self.H
        if rw > rh:
            s = rh / 1080.0
            if n == 2:
                return [(0.31 * rw, rh, 890 * s, False), (0.69 * rw, rh, 890 * s, False)]
            if n == 3:
                return [(0.21 * rw, rh, 830 * s, False), (0.50 * rw, rh, 850 * s, False), (0.79 * rw, rh, 830 * s, False)]
            return [(0.15 * rw, rh, 770 * s, False), (0.38 * rw, rh, 790 * s, False), (0.62 * rw, rh, 790 * s, False), (0.85 * rw, rh, 770 * s, False)]
        s = rh / 1920.0
        if n == 2:
            return [(0.28 * rw, rh, 1240 * s, False), (0.72 * rw, rh, 1240 * s, False)]
        if n == 3:
            return [(0.25 * rw, 1180 * s, 880 * s, True), (0.75 * rw, 1180 * s, 880 * s, True), (0.50 * rw, rh, 1120 * s, False)]
        return [(0.25 * rw, 1080 * s, 820 * s, True), (0.75 * rw, 1080 * s, 820 * s, True), (0.27 * rw, rh, 1040 * s, False), (0.73 * rw, rh, 1040 * s, False)]

    def _init_cast(self):
        from types import SimpleNamespace
        self.actors = {}
        self.actor_order = []
        slots = self._stage_slots(len(self.cast_spec))
        fade_px = max(20, int(round(80 * self.res_scale)))
        vec_ids = set(list_movie_characters())
        for idx, c in enumerate(self.cast_spec):
            cid = c["char"] if isinstance(c, dict) else c
            facing = c.get("facing") if isinstance(c, dict) else None
            is_vec = (c.get("vector") if isinstance(c, dict) else False) or (cid in vec_ids)
            if is_vec:
                vs = load_movie_character(cid)
                if self.layout == "cutaway":
                    cx, bottom_y, target_h, back_tier = self.W * 0.5, self.H, self.H * 0.92, False
                    def_yaw = 0.0
                else:
                    cx, bottom_y, target_h, back_tier = slots[idx]
                    target_h = target_h * 0.94
                    def_yaw = 0.44 if (self.face_each_other and cx < self.W * 0.45) else (-0.44 if (self.face_each_other and cx > self.W * 0.55) else 0.0)
                if facing == "left":
                    def_yaw = -0.58
                elif facing == "right":
                    def_yaw = 0.58
                elif facing == "front":
                    def_yaw = 0.0
                rs = np.random.RandomState(17 + idx * 31)
                blinks, tt = [], 0.9 + idx * 0.6
                while tt < self.total:
                    blinks.append(tt)
                    tt += 2.2 + rs.rand() * 3.0
                hp = (float(cx), float(bottom_y - target_h * 0.80))
                self.actors[cid] = SimpleNamespace(
                    cid=cid, vector=vs, target_h=float(target_h), default_yaw=def_yaw,
                    head_pivot=hp, cx=float(cx), bottom_y=float(bottom_y),
                    back_tier=back_tier, blinks=blinks, phase=idx * 1.7,
                )
                self.actor_order.append(cid)
                continue
            ch = Character(cid)
            if self.layout == "cutaway":
                S, y_off, rgb, alp = ch.load_layers(self.W, self.H)
                x_off = getattr(ch, "x_off", 0)
                cx, bottom_y, back_tier = self.W * 0.5, self.H, False
                flip_x = facing == "left"
                if flip_x:
                    rgb = {k: v[:, ::-1] for k, v in rgb.items()}
                    alp = {k: v[:, ::-1] for k, v in alp.items()}
            else:
                cx, bottom_y, target_h, back_tier = slots[idx]
                flip_x = (facing == "left") if facing else (self.face_each_other and cx > self.W * 0.54)
                vis_h = ch.src_h - (180 if ch.src_h > ch.src_w else 60)
                S = target_h / max(1, vis_h)
                full_w, full_h = int(round(ch.src_w * S)), int(round(ch.src_h * S))
                x_off = int(round(cx - full_w * 0.5))
                y_off = int(round(full_h - bottom_y))
                rgb, alp = {}, {}
                for n, e in ch.expressions.items():
                    im = np.array(Image.open(os.path.join(ch.dir, e["file"])).convert("RGBA"))
                    if flip_x:
                        im = im[:, ::-1]
                    c_im = Character.place_on_canvas(cv2.resize(im[..., :3], (full_w, full_h), interpolation=cv2.INTER_LANCZOS4),
                                                     self.W, self.H, x_off, y_off)
                    a_im = Character.place_on_canvas(cv2.resize(im[..., 3], (full_w, full_h), interpolation=cv2.INTER_LINEAR),
                                                     self.W, self.H, x_off, y_off).astype(np.float32) / 255.0
                    if back_tier:
                        bi = int(bottom_y)
                        y_fade0 = max(0, bi - fade_px)
                        if bi > y_fade0:
                            ramp = np.linspace(1.0, 0.0, bi - y_fade0, dtype=np.float32)[:, None]
                            a_im[y_fade0:bi] *= ramp
                        a_im[bi:] = 0.0
                    rgb[n], alp[n] = c_im, a_im
            hm = self._build_hm(ch, S, x_off, y_off, flip_x=flip_x)
            hp_x = (ch.src_w - 1 - ch.cfg["head_pivot"][0]) if flip_x else ch.cfg["head_pivot"][0]
            hp = (hp_x * S + x_off, ch.cfg["head_pivot"][1] * S - y_off)
            rig_obj = RIG.PuppetRig(ch, S, self.W, self.H, x_off, y_off, flip_x=flip_x) if ch.cfg.get("rig") else None
            rs = np.random.RandomState(17 + idx * 31)
            blinks, tt = [], 0.9 + idx * 0.6
            while tt < self.total:
                blinks.append(tt)
                tt += 2.2 + rs.rand() * 3.0
            actor = SimpleNamespace(
                cid=cid, cfg=ch.cfg, src_w=ch.src_w, flip_x=flip_x, S=S, x_off=x_off, y_off=y_off,
                RGB=rgb, ALP=alp, HM=hm, head_pivot=hp, rig=rig_obj, cx=float(cx), bottom_y=float(bottom_y),
                back_tier=back_tier, blinks=blinks, phase=idx * 1.7,
            )
            self.actors[cid] = actor
            self.actor_order.append(cid)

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

        bg_u8 = np.clip(bg, 0, 255).astype(np.uint8)
        y_stage = int(rh * 0.80)
        D25.add_perspective_floor(
            bg_u8, y_stage,
            (48, 38, 62) if style == "neon_brick" else (44, 64, 94),
            (22, 18, 32) if style == "neon_brick" else (24, 34, 52),
            n_planks=12, sheen_cx=0.5, sheen_r=0.38,
        )
        self.base = bg_u8.astype(np.float32) * 0.62 * vig[..., None]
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

        s = self.res_scale
        low_shift = int(round((42 if self.audience_pos == "low" else 0) * s))
        if rw > rh:
            seats = [
                (int(round(80 * s)),   int(round(965 * s)) + low_shift, 0.85 * s, 0.2, 2),
                (int(round(210 * s)),  int(round(980 * s)) + low_shift, 0.80 * s, 1.4, 2),
                (int(round(340 * s)),  int(round(995 * s)) + low_shift, 0.76 * s, 2.7, 1),
                (int(round(475 * s)),  int(round(1015 * s)) + low_shift, 0.72 * s, 0.8, 1),
                (int(round(635 * s)),  int(round(1035 * s)) + low_shift, 0.68 * s, 3.3, 0),
                (int(round(1285 * s)), int(round(1035 * s)) + low_shift, 0.68 * s, 4.1, 0),
                (int(round(1445 * s)), int(round(1015 * s)) + low_shift, 0.72 * s, 1.9, 1),
                (int(round(1580 * s)), int(round(995 * s)) + low_shift, 0.76 * s, 4.6, 1),
                (int(round(1710 * s)), int(round(980 * s)) + low_shift, 0.80 * s, 2.3, 2),
                (int(round(1840 * s)), int(round(965 * s)) + low_shift, 0.85 * s, 5.4, 2),
            ]
            if self.audience_pos == "sides":
                seats = [st for st in seats if st[0] < 500 * s or st[0] > 1420 * s]
        else:
            seats = [
                (int(round(72 * s)),   int(round(1765 * s)) + low_shift, 1.05 * s, 0.2, 2),
                (int(round(182 * s)),  int(round(1790 * s)) + low_shift, 0.96 * s, 1.5, 1),
                (int(round(292 * s)),  int(round(1825 * s)) + low_shift, 0.90 * s, 2.7, 1),
                (int(round(430 * s)),  int(round(1855 * s)) + low_shift, 0.84 * s, 0.9, 0),
                (int(round(650 * s)),  int(round(1855 * s)) + low_shift, 0.84 * s, 3.6, 0),
                (int(round(788 * s)),  int(round(1825 * s)) + low_shift, 0.90 * s, 4.4, 1),
                (int(round(898 * s)),  int(round(1790 * s)) + low_shift, 0.96 * s, 2.1, 1),
                (int(round(1008 * s)), int(round(1765 * s)) + low_shift, 1.05 * s, 5.2, 2),
            ]
            if self.audience_pos == "sides":
                seats = [st for st in seats if st[0] < 320 * s or st[0] > 760 * s]
        self._crowd = seats
        base_cans = (140, 400, 640, 1280, 1520, 1780) if rw > rh else (120, 270, 810, 960)
        self._can_xs = tuple(int(round(cx * s)) for cx in base_cans)
        if abs(s - 1.0) >= 0.02:
            th = max(24, int(round(72 * s)))
            self._truss = cv2.resize(truss, (rw, th), interpolation=cv2.INTER_AREA)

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

        s = self.res_scale
        if self.W > self.H:
            specs = [
                (140.0 * s, 26.0 * s, 0.56 + 0.28 * math.sin(t * 0.72), 0.25, c1),
                (1780.0 * s, 26.0 * s, -0.56 + 0.28 * math.sin(t * 0.61 + 1.8), 0.25, c2),
                (400.0 * s, 26.0 * s, 0.36 + 0.22 * math.sin(t * 0.95 + 0.9), 0.19, c3),
                (1520.0 * s, 26.0 * s, -0.36 + 0.22 * math.sin(t * 0.85 + 3.1), 0.19, c1),
            ]
        else:
            specs = [
                (120.0 * s, 26.0 * s, 0.42 + 0.28 * math.sin(t * 0.72), 0.24, c1),
                (960.0 * s, 26.0 * s, -0.42 + 0.28 * math.sin(t * 0.61 + 1.8), 0.24, c2),
                (270.0 * s, 26.0 * s, 0.22 + 0.20 * math.sin(t * 0.95 + 0.9), 0.17, c3),
                (810.0 * s, 26.0 * s, -0.22 + 0.20 * math.sin(t * 0.85 + 3.1), 0.17, c1),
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
        y_base = rh - int(round((320 if rw > rh else 400) * self.res_scale))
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
    @staticmethod
    def _blink_at(t, blinks):
        m = 0.0
        for b0 in blinks:
            d = t - b0
            if -0.06 < d < 0.13:
                m = max(m, 1 - abs(d - 0.035) / 0.095)
        return float(np.clip(m, 0, 1))

    def blink(self, t):
        return self._blink_at(t, self.blinks)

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
    def draw_face(self, rgb, name, h, bk, actor=None, dh=0.0):
        a = actor or self
        S, x_off, y_off = a.S, getattr(a, "x_off", 0), a.y_off
        flip_x = getattr(a, "flip_x", False)
        src_w = getattr(a, "src_w", None) or a.cfg.get("size", [rgb.shape[1]])[0]
        e = a.cfg["expressions"][name]
        if bk > 0.05 and h < 0.5 and e.get("blink", True) and len(e["eyes"]) == 2:
            sk = tuple(int(v) for v in e["skin"])
            for (ex, ey, ew, eh) in e["eyes"]:
                ex_m = (src_w - ex - ew) if flip_x else ex
                cx, cy = int((ex_m + ew / 2) * S + x_off), int((ey + eh / 2) * S - y_off)
                ax, ay = int((ew / 2 + 9) * S), int((eh / 2 + 9) * S)
                if bk > 0.6:
                    cv2.ellipse(rgb, (cx, cy), (ax, ay), 0, 0, 360, sk, -1, cv2.LINE_AA)
                    cv2.ellipse(rgb, (cx, cy + int(eh * S * 0.12)), (int(ew / 2 * S), int(eh * 0.22 * S)), 0, 15, 165,
                                (40, 28, 26), max(4, int(3.4 * S)), cv2.LINE_AA)
                else:
                    cv2.ellipse(rgb, (cx, cy - int(eh * S * 0.2)), (ax, int(ay * 0.62)), 0, 0, 360, sk, -1, cv2.LINE_AA)
        m = e["mouth"]
        xl, xr, cy_src = m["xl"], m["xr"], np.array(m["cy"])
        if flip_x:
            xl = src_w - m["xl"] - len(cy_src)
            xr = src_w - m["xl"]
            cy_src = cy_src[::-1]
        xs = np.arange(xl, xl + len(cy_src)) * S + x_off
        ys = cy_src * S - y_off
        n = len(xs)
        u = np.linspace(0, 1, n)
        th = max(3, int(a.cfg.get("mouth_line_px", 4.4) * S))
        ink = (34, 22, 20)
        top = np.stack([xs, ys], 1)
        if h < 0.07:
            cv2.polylines(rgb, [top.astype(np.int32)], False, ink, th, cv2.LINE_AA)
            return
        # 4-shape articulation: narrow rounded "O" vs wide open "A/E" vs soft "smile"
        is_oh = (0.14 <= h < 0.42) and (dh < 0.05)
        if is_oh:
            cx_m = xs.mean()
            xs = cx_m + (xs - cx_m) * 0.62
            top = np.stack([xs, ys], 1)
            prof = np.sin(np.pi * u) ** 1.15
            hp = h * a.cfg.get("mouth_open_max", 27) * S * 1.05
        else:
            prof = np.sin(np.pi * u) ** 0.75
            hp = h * a.cfg.get("mouth_open_max", 27) * S * (0.78 if h < 0.14 else 1.0)
        low = ys + hp * prof
        x0, x1 = max(0, int(xs.min()) - 24), min(rgb.shape[1], int(xs.max()) + 24)
        y0, y1 = max(0, int(ys.min()) - 26), min(rgb.shape[0], int(low.max()) + 26)
        patch = rgb[y0:y1, x0:x1].astype(np.float32)
        off = np.array([x0, y0])
        poly = np.concatenate([top, np.stack([xs[::-1], low[::-1]], 1)]) - off
        mk = np.zeros(patch.shape[:2], np.uint8)
        cv2.fillPoly(mk, [poly.astype(np.int32)], 255, cv2.LINE_AA)
        al_m = (mk.astype(np.float32) / 255.0)[..., None]
        patch = patch * (1 - al_m) + np.array([72, 18, 28], np.float32) * al_m
        if hp > 14 * S and not is_oh:   # tongue
            tm = np.zeros(mk.shape, np.uint8)
            cv2.ellipse(tm, (int(xs.mean() - x0), int(low[n // 2] - 0.30 * hp - y0)),
                        (int((xr - xl) * S * 0.24), int(hp * 0.26)), 0, 0, 360, 255, -1, cv2.LINE_AA)
            ta = (tm.astype(np.float32) / 255.0)[..., None] * al_m
            patch = patch * (1 - ta) + np.array([222, 96, 108], np.float32) * ta
        if hp > 9 * S and not is_oh:    # teeth
            tth = min(0.34 * hp, 12 * S)
            i0, i1 = int(n * 0.07), int(n * 0.93)
            tp = np.concatenate([np.stack([xs[i0:i1], ys[i0:i1]], 1),
                                 np.stack([xs[i0:i1][::-1], (ys[i0:i1] + tth * prof[i0:i1] ** 0.6)[::-1]], 1)]) - off
            tm = np.zeros(mk.shape, np.uint8)
            cv2.fillPoly(tm, [tp.astype(np.int32)], 255, cv2.LINE_AA)
            ta = (tm.astype(np.float32) / 255.0)[..., None] * al_m
            patch = patch * (1 - ta) + np.array([250, 248, 244], np.float32) * ta
        patch = np.clip(patch, 0, 255).astype(np.uint8).copy()
        cv2.polylines(patch, [(top - off).astype(np.int32)], False, ink, th, cv2.LINE_AA)
        cv2.polylines(patch, [(np.stack([xs, low], 1) - off).astype(np.int32)], False, ink, th, cv2.LINE_AA)
        rgb[y0:y1, x0:x1] = patch

    def make_chara(self, name, h, bk, actor=None, dh=0.0):
        a = actor or self
        rgb = a.RGB[name].copy()
        self.draw_face(rgb, name, h, bk, actor=a, dh=dh)
        rim_bgr = (255, 190, 235) if self.lighting == "neon" else ((185, 225, 255) if self.lighting == "warm" else (245, 215, 200))
        al = a.ALP[name]
        pre = np.dstack([rgb.astype(np.float32)[..., ::-1] * al[..., None], al])
        return D25.apply_rim_light_and_ao(pre, key_dir=(-1.0 if getattr(a, "flip_x", False) else 1.0), rim_bgr=rim_bgr, strength=0.28)

    def _actor_motion(self, cid, t):
        """Return (visible, walk_dx, walk_dy) for actor `cid` at time `t`."""
        if not self.motions or not self.speakers:
            return True, 0.0, 0.0
        # Find chunks belonging to this actor that carry an enter/exit directive
        evts = []
        for k, mot in enumerate(self.motions):
            if mot and self.speakers[k] == cid:
                evts.append((k, mot, self.times[k][0], self.times[k][1]))
        if not evts:
            return True, 0.0, 0.0
        # Before first entrance event if it is an `enter_*`, actor waits offstage
        k0, m0, s0, e0 = evts[0]
        if m0.startswith("enter_") and t < s0:
            return False, 0.0, 0.0
        visible = True
        dx, dy = 0.0, 0.0
        span = 0.55 * self.W
        for k, mot, sk, ek in evts:
            walk_d = min(0.85, max(0.32, (ek - sk) * 0.55))
            if mot.startswith("enter_"):
                side = -1.0 if mot.endswith("_left") else 1.0
                if sk <= t <= sk + walk_d:
                    u = (t - sk) / walk_d
                    dx = side * span * (1.0 - _smoothstep(u))
                    dy = -abs(math.sin(u * math.pi * 5.0)) * 12.0 * self.res_scale
                visible = t >= sk
            elif mot.startswith("exit_"):
                side = -1.0 if mot.endswith("_left") else 1.0
                ex_start = max(sk, ek - walk_d)
                if ex_start <= t <= ek:
                    u = (t - ex_start) / max(0.1, ek - ex_start)
                    dx = side * span * _smoothstep(u)
                    dy = -abs(math.sin(u * math.pi * 5.0)) * 12.0 * self.res_scale
                elif t > ek:
                    visible = False
        return visible, dx, dy

    def _shot_target(self, idx, t):
        """Return (zoom, focus_x, focus_y, cam_kind) for chunk `idx`."""
        kind = self.cams[idx] if (self.cams and idx < len(self.cams) and self.cams[idx]) else None
        spk_id = self.speakers[idx] if self.speakers else None
        a = self.actors.get(spk_id) if (self.cast_spec and spk_id) else None
        cx = a.cx if a else self.W * 0.5
        hy = a.head_pivot[1] if a else self.H * 0.36
        ts, te = self.times[idx]
        if not kind:
            # Automatic cinema camera variety from expression & turn order
            expr = self.exprs[idx] if idx < len(self.exprs) else "deadpan"
            if idx == 0 and (t - ts) < 1.2:
                kind = "wide"
            elif expr in ("shocked", "angry", "point", "laughing"):
                kind = "closeup"
            elif self.cast_spec and len(self.actor_order) >= 2:
                kind = "twoshot"
            else:
                kind = "wide"
        if kind == "wide":
            return 1.0, self.W * 0.5, self.H * 0.45, kind
        if kind == "closeup":
            return 1.32, cx, max(self.H * 0.25, min(self.H * 0.60, hy * 1.06)), kind
        if kind == "cut":
            return 1.24, cx, max(self.H * 0.26, min(self.H * 0.58, hy * 1.06)), kind
        if kind == "twoshot":
            if self.cast_spec and len(self.actor_order) >= 2 and a:
                others = [self.actors[c] for c in self.actor_order if c != spk_id]
                other = min(others, key=lambda o: abs(o.cx - cx))
                return 1.15, 0.5 * (cx + other.cx), self.H * 0.44, kind
            return 1.12, cx, self.H * 0.44, kind
        if kind in ("pan_left", "pan_right"):
            u = _smoothstep((t - ts) / max(0.25, te - ts))
            p0, p1 = (0.64 * self.W, 0.36 * self.W) if kind == "pan_left" else (0.36 * self.W, 0.64 * self.W)
            return 1.18, p0 + (p1 - p0) * u, self.H * 0.44, kind
        if kind == "shake":
            return 1.12, cx, self.H * 0.44, kind
        return 1.0, self.W * 0.5, self.H * 0.45, "wide"

    def _cinema_shot_params(self, t, idx, prev_idx, cs):
        """Return interpolated `(zoom, fx, fy, kind)` for multi-plane 2.5D camera parallax."""
        z1, fx1, fy1, kind = self._shot_target(idx, t)
        if kind == "cut" or idx == prev_idx:
            z, fx, fy = z1, fx1, fy1
        else:
            z0, fx0, fy0, _ = self._shot_target(prev_idx, t)
            blend = _smoothstep((t - cs) / 0.45)
            z = z0 + (z1 - z0) * blend
            fx = fx0 + (fx1 - fx0) * blend
            fy = fy0 + (fy1 - fy0) * blend
        if kind == "shake":
            d = max(0.0, t - cs)
            if d < 0.55:
                amp = math.exp(-d * 6.5) * 16.0 * self.res_scale
                fx -= math.sin(d * 48.0) * amp
                fy -= math.cos(d * 39.0) * amp * 0.6
        return z, fx, fy, kind

    def _cinema_world_matrix(self, t, idx, prev_idx, cs):
        """Return (Cam_world_3x3, zoom, focus_kind) interpolating smoothly across cuts."""
        z, fx, fy, kind = self._cinema_shot_params(t, idx, prev_idx, cs)
        max_dx = max(0.0, self.W * (z - 1.0) * 0.5)
        max_dy_lo = max(0.0, self.H * (z - 1.0) * 0.55)
        max_dy_hi = max(0.0, self.H * (z - 1.0) * 0.45)
        dx = _clamp((self.W * 0.5 - fx) * z, -max_dx, max_dx)
        dy = _clamp((self.H * 0.44 - fy) * z, -max_dy_lo, max_dy_hi)
        return rot_about(self.W * 0.5, self.H * 0.5, 0.0, dx, dy, z), z, kind

    # ---- one frame (returns BGR uint8)
    def frame(self, fi):
        sp = self.spec
        t = fi / self.fps
        e = float(self.envs[fi])
        h = float(self.hopen[fi]) if t < self.dur + 0.2 else 0.0
        dh = h - (float(self.hopen[max(0, fi - 2)]) if t < self.dur + 0.2 else 0.0)
        bk = self.blink(t)
        ci = self.chunk_at(t)
        cur = self.exprs[ci] if ci is not None else self.exprs[-1]
        cs = self.times[ci][0] if ci is not None else self.times[-1][0]
        prev = self.exprs[ci - 1] if (ci is not None and ci > 0) else cur
        flick = 0.96 + 0.04 * math.sin(t * 3.1) + 0.02 * math.sin(t * 11.7)
        crowd = self._crowd_energy(t) if self.audience_type != "none" else 0.0
        pulse = 0.0
        if sp.get("punch", True):
            for c in self.cuts:
                d = t - c
                if 0 <= d < 0.5:
                    pulse += 0.034 * math.exp(-d / 0.16)
        idx = ci if ci is not None else len(self.times) - 1
        prev_idx = max(0, idx - 1)
        cur_sc = self.scenes_list[idx] if idx < len(self.scenes_list) else "stage"
        prev_sc = self.scenes_list[prev_idx] if prev_idx < len(self.scenes_list) else cur_sc
        tr_kind = self.transitions[idx] if (self.transitions and idx < len(self.transitions) and self.transitions[idx]) else "crossfade"
        tr_dur = 0.55
        tr_d = t - cs
        in_trans = (cur_sc != prev_sc) and (tr_kind != "cut") and (0.0 <= tr_d < tr_dur)

        frame, mid_layer, fg_layer = self._scene_bg(cur_sc, t, e, crowd, flick)
        black_fade = 1.0
        if in_trans:
            u = _smoothstep(tr_d / tr_dur)
            prev_f, prev_mid, prev_fg = self._scene_bg(prev_sc, t, e, crowd, flick)
            if tr_kind == "fade_black":
                if u < 0.5:
                    frame, mid_layer, fg_layer = prev_f, prev_mid, prev_fg
                    black_fade = 1.0 - _smoothstep(u * 2.0)
                else:
                    black_fade = _smoothstep((u - 0.5) * 2.0)
            elif tr_kind == "whip_pan":
                shift = int(round((1.0 - u) * self.W * 0.45))
                cur_s = np.roll(frame, -shift, axis=1)
                prv_s = np.roll(prev_f, self.W - shift, axis=1)
                frame = cv2.blur(prv_s * (1.0 - u) + cur_s * u, (max(3, int(28 * self.res_scale)), 1))
            else:
                frame = prev_f * (1.0 - u) + frame * u
                if u < 0.5 and prev_mid is not None:
                    mid_layer = prev_mid
        has_cam_cue = bool(self.cams and any(self.cams))
        use_world_cam = self.cinema_cam or has_cam_cue
        Cam_world = None
        world_zoom = 1.0
        cz = 1.0
        cfx, cfy = self.W * 0.5, self.H * 0.45
        if use_world_cam:
            cz, cfx, cfy, _ck = self._cinema_shot_params(t, idx, prev_idx, cs)
            Cam_world, world_zoom, _ = self._cinema_world_matrix(t, idx, prev_idx, cs)
            Cam = np.eye(3, dtype=np.float64)
            # 2.5D multi-plane depth separation on background & midground!
            if abs(cz - 1.0) > 0.005:
                M_bg, _ = D25.perspective_plane_matrix(self.W, self.H, cfx, cfy, cz, depth=0.45)
                frame = cv2.warpAffine(frame, M_bg, (self.W, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
                if cz >= 1.22:
                    frame = cv2.GaussianBlur(frame, (0, 0), max(0.8, (cz - 1.18) * 12.0))
                if mid_layer is not None:
                    M_mid, _ = D25.perspective_plane_matrix(self.W, self.H, cfx, cfy, cz, depth=0.72)
                    mid_w = cv2.warpAffine(mid_layer, M_mid, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
                    frame = self._draw_bgra_layer(frame, mid_w)
            else:
                frame = self._draw_bgra_layer(frame, mid_layer)
        else:
            frame = self._draw_bgra_layer(frame, mid_layer)
            zoom = 1.0 + 0.05 * (t / self.total) + 0.010 * min(e, 1) + pulse
            Cam = rot_about(self.W * 0.5, self.H * 0.40, 0, 0, 0, zoom)

        # Render cast into an isolated buffer so ground shadows + 1.0x camera depth stay sharp!
        orig_frame_ref = frame
        cast_buf = np.zeros((self.H, self.W, 4), dtype=np.float32)

        def _comp_cast(layer_f, mult=1.0):
            nonlocal cast_buf
            al = layer_f[..., 3:4]
            cast_buf[..., :3] = cast_buf[..., :3] * (1.0 - al) + layer_f[..., :3] * mult
            cast_buf[..., 3:4] = np.clip(cast_buf[..., 3:4] + al * (1.0 - cast_buf[..., 3:4]), 0.0, 1.0)

        if self.cast_spec:
            active_spk = self.speakers[idx]
            fcr = (t - cs) / 0.14
            if self.layout == "cutaway":
                a = self.actors[active_spk]
                visible, walk_dx, walk_dy = self._actor_motion(active_spk, t)
                if visible:
                    cur_e = self.exprs[idx]
                    prev_e = self.exprs[prev_idx] if self.speakers[prev_idx] == active_spk else cur_e
                    bk_a = self._blink_at(t, a.blinks)
                    if getattr(a, "vector", None) is not None:
                        wl = self._render_vector_actor_frame(
                            a, idx, prev_idx, True, cur_e, t, cs, h, dh, bk_a, crowd, walk_dx, walk_dy,
                            cur_sc, cx_override=self.W * 0.5, th_override=self.H * 0.92, dim=1.0,
                        )
                        _comp_cast(wl)
                    else:
                        chara = self.make_chara(cur_e, h, bk_a, actor=a, dh=dh)
                        if prev_e != cur_e and 0 <= fcr < 1:
                            f = fcr * fcr * (3 - 2 * fcr)
                            chara = self.make_chara(prev_e, h, bk_a, actor=a, dh=dh) * (1 - f) + chara * f
                        chara = D25.warp_25d_card(chara, self.W * 0.5, self.H * 0.5, yaw_deg=4.5 * math.sin(t * 1.4), pitch_deg=2.5 * e, head_shift_px=2.2 * math.sin(t * 1.8), head_mask=a.HM)
                        head, body = chara * a.HM, chara * (1 - a.HM)
                        cur_g = self.gestures[idx] if (self.gestures and idx < len(self.gestures)) else "talk"
                        Bm = rot_about(self.W * 0.5, self.H * 0.91, 0.5 * math.sin(t * 1.1),
                                       2 * math.sin(t * 0.8) + walk_dx, 4 * e + walk_dy)
                        if getattr(a, "rig", None) is not None:
                            pose = RIG.gesture_pose(cur_g, t, e=e, walking=(abs(walk_dx) > 1.0), phase=a.phase)
                            for wl, dim_l in a.rig.compose(head, Cam, Bm, pose, dim=1.0):
                                _comp_cast(wl, dim_l)
                        else:
                            hr = 1.1 * math.sin(t * 1.9) + 2.0 * e * math.sin(t * 7.4)
                            Hm = rot_about(a.head_pivot[0], a.head_pivot[1], hr, 3 * math.sin(t * 1.3), -6 * e)
                            Mb, Mh = Cam @ Bm, Cam @ Bm @ Hm
                            _comp_cast(cv2.warpAffine(body, Mb[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0))
                            _comp_cast(cv2.warpAffine(head, Mh[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0))
            else:
                draw_list = sorted(self.actor_order, key=lambda cid: (not self.actors[cid].back_tier, cid == active_spk))
                cur_g = self.gestures[idx] if (self.gestures and idx < len(self.gestures)) else "talk"
                sh_buf = np.zeros((self.H, self.W, 3), dtype=np.float32) + 1.0
                for cid in draw_list:
                    a = self.actors[cid]
                    visible, walk_dx, walk_dy = self._actor_motion(cid, t)
                    if not visible:
                        continue
                    is_spk = cid == active_spk and t < self.dur + 0.2
                    cur_e = self.exprs[idx] if cid == active_spk else self.reactions[idx].get(cid, "deadpan")
                    prev_e = (self.exprs[prev_idx] if cid == self.speakers[prev_idx]
                              else self.reactions[prev_idx].get(cid, "deadpan"))
                    bk_a = self._blink_at(t, a.blinks)
                    # Ground contact shadow in actor plane (respecting stage jump lift)
                    if not a.back_tier:
                        sh_rx = (a.target_h * 0.16) if hasattr(a, "target_h") else (140 * self.res_scale)
                        D25.draw_ground_shadow(sh_buf, a.cx + walk_dx, a.bottom_y - 10 * self.res_scale, sh_rx, max(8.0, sh_rx * 0.20), intensity=0.44, lift_px=max(0.0, -walk_dy))
                    if getattr(a, "vector", None) is not None:
                        wl = self._render_vector_actor_frame(
                            a, idx, prev_idx, is_spk, cur_e, t, cs, h, dh, bk_a, crowd, walk_dx, walk_dy,
                            cur_sc, dim=(1.0 if is_spk else 0.90),
                        )
                        _comp_cast(wl)
                        continue
                    if cur_e not in a.RGB:
                        cur_e = next(iter(a.RGB))
                    if prev_e not in a.RGB:
                        prev_e = cur_e
                    chara = self.make_chara(cur_e, h if is_spk else 0.0, bk_a, actor=a, dh=dh if is_spk else 0.0)
                    if prev_e != cur_e and 0 <= fcr < 1:
                        f = fcr * fcr * (3 - 2 * fcr)
                        chara = self.make_chara(prev_e, h if is_spk else 0.0, bk_a, actor=a, dh=dh if is_spk else 0.0) * (1 - f) + chara * f
                    yaw_t = (5.0 if a.cx < self.W * 0.48 else -5.0) + (3.2 * math.sin(t * 1.8 + a.phase) if is_spk else 0.0)
                    chara = D25.warp_25d_card(chara, a.cx, a.bottom_y * 0.65, yaw_deg=yaw_t, pitch_deg=(2.2 * e if is_spk else 0.0),
                                              head_shift_px=(2.0 * math.sin(t * 1.6 + a.phase) if is_spk else 0.0), head_mask=a.HM)
                    head, body = chara * a.HM, chara * (1 - a.HM)
                    piv_y = a.bottom_y - 60 * self.res_scale
                    if is_spk:
                        sc_a = 1.035
                        g_rot = 2.0 * math.sin(t * 7.0) if cur_g == "point" else (0.0 if cur_g != "wave" else 3.2 * math.sin(t * 8.0))
                        g_ty = (-7.0 * abs(math.sin(t * 4.2))) if cur_g == "shrug" else 0.0
                        Bm = rot_about(a.cx, piv_y, 0.45 * math.sin(t * 1.2) + g_rot,
                                       1.5 * math.sin(t * 0.9) + walk_dx, 3.5 * e + walk_dy + g_ty, sc_a)
                        hr = 1.1 * math.sin(t * 1.9 + a.phase) + 1.8 * e * math.sin(t * 7.4) + (6.0 if cur_g == "facepalm" else 0.0)
                        Hm = rot_about(a.head_pivot[0], a.head_pivot[1], hr, 2.5 * math.sin(t * 1.3), -5 * e)
                        dim = 1.0
                    else:
                        groove = -3.0 * crowd * abs(math.sin(t * 4.5 + a.phase))
                        Bm = rot_about(a.cx, piv_y, 0.35 * math.sin(t * 1.0 + a.phase),
                                       walk_dx, groove + walk_dy, 0.985)
                        nod = 1.6 * math.sin(t * 3.1 + a.phase) + 2.2 * crowd * math.sin(t * 6.8 + a.phase)
                        Hm = rot_about(a.head_pivot[0], a.head_pivot[1], nod, 0.0, -2.5 * crowd * abs(math.sin(t * 4.8 + a.phase)))
                        dim = 0.88
                    if getattr(a, "rig", None) is not None:
                        pose = RIG.gesture_pose(cur_g if is_spk else "idle", t, e=(e if is_spk else 0.0),
                                                walking=(abs(walk_dx) > 1.0), phase=a.phase)
                        for wl, dim_l in a.rig.compose(head, Cam, Bm, pose, dim=dim):
                            _comp_cast(wl, dim_l)
                    else:
                        Mb, Mh = Cam @ Bm, Cam @ Bm @ Hm
                        _comp_cast(cv2.warpAffine(body, Mb[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0), dim)
                        _comp_cast(cv2.warpAffine(head, Mh[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0), dim)
                if Cam_world is not None:
                    sh_buf = cv2.warpAffine(sh_buf, Cam_world[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=(1.0, 1.0, 1.0))
                frame = frame * sh_buf
        else:
            # Solo Create screen: grounded shadow + 2.5D subtle perspective tilt & head parallax!
            D25.draw_ground_shadow(frame, self.W * 0.5, self.H * 0.90, 180 * self.res_scale, 28 * self.res_scale, intensity=0.45)
            chara = self.make_chara(cur, h, bk, dh=dh)
            fcr = (t - cs) / 0.14
            if prev != cur and 0 <= fcr < 1:
                f = fcr * fcr * (3 - 2 * fcr)
                chara = self.make_chara(prev, h, bk, dh=dh) * (1 - f) + chara * f
            chara = D25.warp_25d_card(chara, self.W * 0.5, self.H * 0.55, yaw_deg=4.0 * math.sin(t * 1.15), pitch_deg=2.2 * e,
                                      head_shift_px=2.0 * math.sin(t * 1.65), head_mask=self.HM)
            head, body = chara * self.HM, chara * (1 - self.HM)
            Bm = rot_about(self.W * 0.5, self.H * 0.91, 0.5 * math.sin(t * 1.1), 2 * math.sin(t * 0.8), 4 * e)
            if getattr(self, "rig", None) is not None:
                cur_g = self.gestures[idx] if (self.gestures and idx < len(self.gestures)) else "talk"
                pose = RIG.gesture_pose(cur_g, t, e=e, walking=False, phase=0.0)
                for wl, dim_l in self.rig.compose(head, Cam, Bm, pose, dim=1.0):
                    _comp_cast(wl, dim_l)
            else:
                hr = 1.1 * math.sin(t * 1.9) + 2.0 * e * math.sin(t * 7.4)
                Hm = rot_about(self.head_pivot[0], self.head_pivot[1], hr, 3 * math.sin(t * 1.3), -6 * e)
                Mb, Mh = Cam @ Bm, Cam @ Bm @ Hm
                _comp_cast(cv2.warpAffine(body, Mb[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0))
                _comp_cast(cv2.warpAffine(head, Mh[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0))

        # Warp cast layer at exact 1.0x camera space & foreground props at 1.28x 2.5D depth!
        if Cam_world is not None:
            cast_buf = cv2.warpAffine(cast_buf, Cam_world[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
        frame = frame * (1.0 - cast_buf[..., 3:4]) + cast_buf[..., :3]
        if fg_layer is not None:
            if use_world_cam and abs(cz - 1.0) > 0.005:
                M_fg, _ = D25.perspective_plane_matrix(self.W, self.H, cfx, cfy, cz, depth=1.28)
                fg_w = cv2.warpAffine(fg_layer, M_fg, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
                frame = self._draw_bgra_layer(frame, fg_w)
            else:
                frame = self._draw_bgra_layer(frame, fg_layer)
        if black_fade < 1.0:
            frame = frame * black_fade
        frame = frame * self.grad
        s = self.res_scale
        if cur_sc == "stage":
            if self.audience_type != "none":
                self._draw_audience(frame, t, e, crowd)
            if self.lighting in ("club", "neon"):
                self.overlay(frame, self._truss, 0, 0, 1.0)
                cy_can = int(round(38 * s))
                rad_can = max(4, int(round(10 * s)))
                for cx in self._can_xs:
                    cv2.circle(frame, (cx, cy_can), rad_can, (180, 215, 255), -1, cv2.LINE_AA)
        if self.sign is not None:
            sf = 0.92 + 0.08 * math.sin(t * 5.3) * (1 if int(t * 2) % 9 else 0.4)
            sign_y = int(round((-18 if self.H >= self.W else -34) * s))
            self.overlay(frame, self.sign, (self.W - self.sign.shape[1]) // 2, sign_y, sf)
        if self.wm is not None:
            wh_px, ww_px = self.wm.shape[:2]
            pad = int(round(28 * s))
            top_y = int(round((58 if self.lighting in ("club", "neon") else 28) * s))
            if self.H >= self.W and self.sign is not None and ww_px > 320 * s and self.wm_pos in ("top-left", "top-right"):
                top_y = int(round(152 * s))
            bot_y = self.H - wh_px - pad
            pos_map = {
                "top-left": (pad, top_y),
                "top-right": (self.W - ww_px - pad, top_y),
                "bottom-left": (pad, bot_y),
                "bottom-right": (self.W - ww_px - pad, bot_y),
                "center-top": ((self.W - ww_px) // 2, (int(round(192 * s)) if self.sign is not None else top_y) if self.H >= self.W else (int(round(122 * s)) if self.sign is not None else top_y)),
            }
            wx, wy = pos_map.get(self.wm_pos, (self.W - ww_px - pad, top_y))
            self.overlay(frame, self.wm, wx, wy, self.wm_op)
        ss = sp.get("spoiler_secs", 4.2)
        if self.spoil is not None and t < ss:
            sp_x = (self.W - self.spoil.shape[1]) // 2
            self.overlay(frame, self.spoil, sp_x, int(round(-30 * s)), min(1, t / 0.3) * min(1, (ss - t) / 0.5) * (0.85 + 0.15 * math.sin(t * 9)))
        cap_y = int(round(sp.get("caption_y", 1380 if self.H >= self.W else self.H - 360)))
        if t > self.dur + 0.15:
            if self.endc is not None:
                self.overlay(frame, self.endc, (self.W - self.endc.shape[1]) // 2, cap_y, min(1, (t - self.dur - 0.15) / 0.4))
        elif ci is not None:
            cap_im = self.caps[ci]
            if ci < len(self.word_caps) and self.word_caps[ci]:
                for we, w_arr in self.word_caps[ci]:
                    cap_im = w_arr
                    if t <= we:
                        break
            self.overlay(frame, cap_im, (self.W - cap_im.shape[1]) // 2, cap_y, min(1, (t - cs) / 0.09 + 0.25))
        return np.clip(frame, 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------- worker side
def _init(spec):
    global _R
    _R = Renderer(spec)


def _encode_segment(job):
    idx, f0, f1, out, ffmpeg = job
    fps = getattr(_R, "fps", FPS)
    cmd = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{_R.W}x{_R.H}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-g", str(fps), out + ".part.mp4"]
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
RESOLUTION_SIZES = {
    ("9:16", "hd"): (1080, 1920),
    ("9:16", "draft"): (720, 1280),
    ("16:9", "hd"): (1920, 1080),
    ("16:9", "draft"): (1280, 720),
}


# --------------------------------------------------------------------------- public API
def render_video(audio_path, chunks, timing, char_name, out_path, *, tail=2.4, end_text="", sign_text="ROAST NIGHT",
                 spoiler_text="", preview_seconds=None, workers=None, caption_y=None, punch=True,
                 stage_fx=True, auto_laugh=True, laugh_volume=0.42, aspect="9:16",
                 quality="hd", fps=FPS, cinema_cam=False, face_each_other=False,
                 scene="stage", bgm="none", bgm_volume=0.22, sfx_volume=0.45, subtitle_style="reel",
                 bg_style="brick", lighting=None, audience_type=None, audience_pos="bottom",
                 watermark_on=True, watermark_name="Mic Down", watermark_handle="@micd.own",
                 watermark_pos="top-right", watermark_opacity=0.78,
                 cast=None, layout="stage", auto_sfx=True, progress=None):
    """chunks: list of {'text','expr'}; timing: [[start,end],...] in seconds."""
    q_key = "draft" if quality == "draft" else "hd"
    rw, rh = RESOLUTION_SIZES.get((aspect, q_key), ASPECT_SIZES.get(aspect, (W, H)))
    fps = max(12, min(60, int(fps or FPS)))
    res_s = rw / (1920.0 if rw > rh else 1080.0)
    if caption_y is None:
        base_cy = (1240 if subtitle_style == "cinema" else 1200) if rh >= rw else (790 if subtitle_style == "cinema" else 720)
        caption_y = int(round(base_cy * res_s))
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
        n_frames_total = int(round(total * fps))
        env = A.envelope(x, fps, n_frames_total + 6, dur)
        hopen = np.clip((env - 0.05) / 0.75, 0, 1) ** 0.85
        hopen = np.convolve(hopen, [0.25, 0.5, 0.25], mode="same")
        envs = np.convolve(env, np.ones(7) / 7, mode="same")
        env_path = os.path.join(tmp, "env.npz")
        np.savez(env_path, env=env, hopen=hopen, envs=envs)
        laugh_windows = []
        reactions = []
        has_stage = (scene == "stage") or any(c.get("scene") == "stage" for c in chunks)
        if has_stage and (auto_laugh or audience_type != "none" or lighting != "none"):
            reactions, laugh_windows = sfx.plan_reactions(x, chunks, timing, dur, tail=tail)
        sfx_cues = []
        bgm_segs = []
        cur_bgm = bgm or "none"
        for i, ch in enumerate(chunks):
            t0, t1 = timing[i]
            for sname in ch.get("sfx") or []:
                sfx_cues.append((float(t0), sname))
            if ch.get("bgm"):
                cur_bgm = ch["bgm"]
            if cur_bgm and cur_bgm != "none":
                if bgm_segs and bgm_segs[-1][2] == cur_bgm:
                    bgm_segs[-1][1] = float(t1)
                else:
                    bgm_segs.append([float(t0), float(t1), cur_bgm])
        if auto_sfx and sfx_volume > 0 and not has_stage:
            sfx_cues.extend(sfx.plan_retention_sfx(chunks, timing, dur, is_first_scene=True))
        if bgm_segs and tail > 0:
            bgm_segs[-1][1] = float(total)
        join_audio = audio_path
        use_reactions = reactions if (auto_laugh and laugh_volume > 0) else []
        if use_reactions or sfx_cues or (bgm_segs and bgm_volume > 0):
            prog(0.02, "Mixing soundtrack & SFX")
            mixed = os.path.join(tmp, "mixed.wav")
            eff_sfx_vol = max(sfx_volume, laugh_volume if use_reactions else 0.0)
            sfx.mix_movie_audio(audio_path, mixed, use_reactions, sfx_cues, bgm_segs, total,
                                sfx_volume=eff_sfx_vol, bgm_volume=bgm_volume)
            join_audio = mixed
        prog(0.03, "Drawing captions")
        caps_dir = os.path.join(tmp, "caps")
        chunk_speakers = None
        if cast:
            from .dialogue import CAST_COLORS
            vec_ids = set(list_movie_characters())
            name_by_id = {}
            for c in cast:
                cid = c["char"]
                if c.get("name"):
                    name_by_id[cid] = c["name"]
                elif c.get("vector") or cid in vec_ids:
                    name_by_id[cid] = load_movie_character(cid)["name"]
                else:
                    name_by_id[cid] = Character(cid).name
            col_by_id = {c["char"]: c.get("color") or CAST_COLORS[i % len(CAST_COLORS)] for i, c in enumerate(cast)}
            chunk_speakers = [(name_by_id.get(c["speaker"], c["speaker"]), col_by_id.get(c["speaker"], "#ff4fa3")) for c in chunks]
        C.render_images(
            caps_dir, [c["text"] for c in chunks], end_text, sign_text, spoiler_text,
            watermark_name=(watermark_name if watermark_on else ""),
            watermark_handle=(watermark_handle if watermark_on else ""),
            chunk_speakers=chunk_speakers, subtitle_style=subtitle_style,
        )
        spec = {"char": char_name, "caps_dir": caps_dir, "timing": timing, "exprs": [c["expr"] for c in chunks],
                "chunk_texts": [c["text"] for c in chunks],
                "n_chunks": len(chunks), "dur": dur, "total": total, "env_path": env_path, "caption_y": caption_y,
                "punch": punch, "spoiler_secs": 4.2, "stage_fx": stage_fx, "laugh_windows": laugh_windows,
                "width": rw, "height": rh, "fps": fps, "cinema_cam": cinema_cam,
                "face_each_other": face_each_other,
                "scene": scene or "stage",
                "scenes": [c.get("scene") for c in chunks],
                "transitions": [c.get("transition") for c in chunks],
                "bg_style": bg_style, "lighting": lighting,
                "audience_type": audience_type, "audience_pos": audience_pos,
                "watermark_pos": watermark_pos, "watermark_opacity": watermark_opacity,
                "cast": cast, "layout": layout,
                "speakers": [c.get("speaker", char_name) for c in chunks] if cast else None,
                "reactions": [c.get("reactions", {}) for c in chunks] if cast else None,
                "cams": [c.get("cam") for c in chunks],
                "motions": [c.get("motion") for c in chunks],
                "gestures": [c.get("gesture") for c in chunks],
                "actions": [c.get("action") or c.get("gesture") for c in chunks],
                "facings": [c.get("facing") for c in chunks]}
        last = n_frames_total if preview_seconds is None else min(n_frames_total, int(preview_seconds * fps))
        seg_len = max(60, fps * 3)
        ff = A.ffmpeg_exe()
        jobs = []
        for k, f0 in enumerate(range(0, last, seg_len)):
            jobs.append((k, f0, min(last, f0 + seg_len), os.path.join(tmp, f"seg_{k:04d}.mp4"), ff))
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
        vid_len = last / fps
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        part = out_path + ".part.mp4"
        cmd = [ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", join_audio, "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-c:a", "aac", "-ac", "2", "-ar", "44100", "-b:a", "192k", "-af", "apad", "-t", f"{vid_len:.3f}", "-movflags", "+faststart", part]
        if subprocess.run(cmd).returncode != 0:
            raise RuntimeError("ffmpeg failed while joining the video")
        os.replace(part, out_path)
        prog(1.0, "Done")
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
