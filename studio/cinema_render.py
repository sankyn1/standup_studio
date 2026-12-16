"""Cinema V2 Frame & Video Renderer: parallax worlds, moving vehicles, multi-angle 2D animation."""
import concurrent.futures as cf
import math
import multiprocessing
import os
import shutil
import subprocess
import tempfile
import cv2
import numpy as np
from PIL import Image

from . import audio as A
from . import captions as C
from . import cinema_rig as CR
from . import cinema_scenes as CS
from . import depth25d as D25
from . import sfx
from .character import Character
from .config import FPS
from .dialogue import CAST_COLORS
from .expressions import BLINKS_OFF, CHANGES, resolve
from .render import ASPECT_SIZES, RESOLUTION_SIZES, _clamp, _smoothstep
from .vector_char import list_movie_characters, load_movie_character

_CR = None


class _CinemaActor:
    def __init__(self, cid, is_vector, spec_or_char):
        self.id = cid
        self.is_vector = is_vector
        self.vspec = spec_or_char if is_vector else None
        self.ch = None if is_vector else spec_or_char
        self.cx = 0.0
        self.base_ground_y = 0.0
        self.target_h = 0.0
        self.head_pivot = (0.0, 0.0)
        self.back_tier = False
        self.scale_mult = 1.0
        self.default_facing = 0.0
        self.phase = (sum(ord(x) for x in cid) % 13) * 0.65
        self.rgb_cache = {}
        self.alp_cache = {}


def _overlay_rgba_f32(dst_u8, layer_f32, x0=0, y0=0):
    """Alpha-composite premultiplied float32 BGRA layer onto BGR uint8 frame."""
    lh, lw = layer_f32.shape[:2]
    fh, fw = dst_u8.shape[:2]
    ax0, ay0 = max(0, x0), max(0, y0)
    ax1, ay1 = min(fw, x0 + lw), min(fh, y0 + lh)
    if ax1 <= ax0 or ay1 <= ay0:
        return dst_u8
    roi = dst_u8[ay0:ay1, ax0:ax1].astype(np.float32)
    src = layer_f32[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
    a = src[:, :, 3:4]
    out = roi * (1.0 - a) + src[:, :, :3]
    dst_u8[ay0:ay1, ax0:ax1] = np.clip(out, 0, 255).astype(np.uint8)
    return dst_u8


def _overlay_roi_cam(dst_u8, layer_f32, x0, y0, M_cam=None):
    """Composite premultiplied float32 BGRA ROI onto `dst_u8`, warping only its tight bbox if `M_cam` is set."""
    if layer_f32 is None or layer_f32.size == 0:
        return dst_u8
    if M_cam is None:
        return _overlay_rgba_f32(dst_u8, layer_f32, x0, y0)
    z1 = float(M_cam[0, 0])
    tx = float(M_cam[0, 2])
    ty = float(M_cam[1, 2])
    lh, lw = layer_f32.shape[:2]
    fh, fw = dst_u8.shape[:2]
    dx0 = max(0, int(math.floor(z1 * x0 + tx)) - 2)
    dy0 = max(0, int(math.floor(z1 * y0 + ty)) - 2)
    dx1 = min(fw, int(math.ceil(z1 * (x0 + lw) + tx)) + 2)
    dy1 = min(fh, int(math.ceil(z1 * (y0 + lh) + ty)) + 2)
    dw, dh = dx1 - dx0, dy1 - dy0
    if dw <= 0 or dh <= 0:
        return dst_u8
    M_roi = np.array(
        [[z1, 0.0, z1 * x0 + tx - dx0], [0.0, z1, z1 * y0 + ty - dy0]],
        dtype=np.float32,
    )
    warped = cv2.warpAffine(layer_f32, M_roi, (dw, dh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
    return _overlay_rgba_f32(dst_u8, warped, dx0, dy0)


def _ground_shadow_cam(frame, cx, gy, rx, ry, intensity, lift_px, M_cam=None):
    """Draw a 2.5D ground contact shadow directly onto `frame` (uint8), transformed by `M_cam` if active."""
    if M_cam is not None:
        z1 = float(M_cam[0, 0])
        cx = cx * z1 + float(M_cam[0, 2])
        gy = gy * z1 + float(M_cam[1, 2])
        rx *= z1
        ry *= z1
        lift_px *= z1
    D25.draw_ground_shadow(frame, cx, gy, rx, ry, intensity=intensity, lift_px=lift_px)


_QSV_PROBE = {}


def _cinema_encoder_args(ff, quality="hd"):
    """Select hardware `h264_qsv` when available on this host, else fast `libx264`."""
    if os.environ.get("STANDUP_CPU_ENCODE") == "1":
        use_qsv = False
    elif ff in _QSV_PROBE:
        use_qsv = _QSV_PROBE[ff]
    else:
        try:
            r = subprocess.run(
                [ff, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=128x128:d=0.05",
                 "-c:v", "h264_qsv", "-preset", "faster", "-global_quality", "19", "-pix_fmt", "yuv420p",
                 "-f", "null", "-"],
                capture_output=True, text=True, timeout=6,
            )
            use_qsv = (r.returncode == 0)
        except Exception:
            use_qsv = False
        _QSV_PROBE[ff] = use_qsv
    if use_qsv:
        return [
            "-c:v", "h264_qsv",
            "-preset", "veryfast" if quality == "draft" else "faster",
            "-global_quality", "23" if quality == "draft" else "19",
            "-pix_fmt", "yuv420p",
        ]
    return [
        "-c:v", "libx264",
        "-preset", "veryfast" if quality == "draft" else "faster",
        "-crf", "21" if quality == "draft" else "17",
        "-pix_fmt", "yuv420p",
    ]


def _overlay_u8_rgba(dst_u8, over_rgba, x, y, op=1.0):
    oh, ow = over_rgba.shape[:2]
    fh, fw = dst_u8.shape[:2]
    x0, y0 = max(0, int(x)), max(0, int(y))
    x1, y1 = min(fw, int(x) + ow), min(fh, int(y) + oh)
    if x1 <= x0 or y1 <= y0:
        return
    src = over_rgba[y0 - int(y):y1 - int(y), x0 - int(x):x1 - int(x)]
    a = (src[:, :, 3:4].astype(np.float32) / 255.0) * float(op)
    roi = dst_u8[y0:y1, x0:x1].astype(np.float32)
    rgb = src[:, :, :3][:, :, ::-1].astype(np.float32)
    dst_u8[y0:y1, x0:x1] = np.clip(roi * (1.0 - a) + rgb * a, 0, 255).astype(np.uint8)


class CinemaRenderer:
    def __init__(self, spec):
        cv2.setNumThreads(1)
        self.spec = spec
        self.W = int(spec["width"])
        self.H = int(spec["height"])
        self.fps = max(12, min(60, int(spec.get("fps", FPS))))
        self.res_scale = self.W / (1920.0 if self.W > self.H else 1080.0)
        self.dur = float(spec["dur"])
        self.total = float(spec["total"])
        self.layout = spec.get("layout", "stage")
        self.cinema_cam = bool(spec.get("cinema_cam", True))
        self.face_each_other = bool(spec.get("face_each_other", True))
        self.scene_name = spec.get("scene", "city_street")
        self.world_motion = spec.get("world_motion", "static")
        self.vehicle = spec.get("vehicle", "none")
        self.weather = spec.get("weather", "clear")
        self.fx = spec.get("fx", "auto")
        self.bg_speed = float(spec.get("bg_speed", 1.0))

        self.timing = spec["timing"]
        self.times = np.array(self.timing, dtype=np.float64)
        self.exprs = spec["exprs"]
        self.speakers = spec["speakers"]
        self.reactions = spec["reactions"]
        self.cams = spec["cams"]
        self.actor_motions = spec["actor_motions"]
        self.actions = spec["actions"]
        self.facings = spec["facings"]
        self.angles = spec["angles"]
        self.chunk_world_motions = spec["chunk_world_motions"]
        self.chunk_vehicles = spec["chunk_vehicles"]
        self.chunk_weathers = spec["chunk_weathers"]
        self.chunk_scenes = spec["chunk_scenes"]
        self.chunk_fxs = spec.get("chunk_fxs") or [None] * spec["n_chunks"]

        d = np.load(spec["env_path"])
        self.env, self.hopen, self.envs = d["env"], d["hopen"], d["envs"]
        self.mshape = d["mshape"] if "mshape" in d else np.zeros_like(self.hopen)

        cd = spec["caps_dir"]
        chunk_texts = spec.get("chunk_texts") or []
        self.caps = []
        self.word_caps = []
        def _scale_cap(arr):
            if abs(self.res_scale - 1.0) > 0.02:
                return cv2.resize(arr, (max(1, int(arr.shape[1] * self.res_scale)), max(1, int(arr.shape[0] * self.res_scale))), interpolation=cv2.INTER_AREA)
            return arr
        for i in range(spec["n_chunks"]):
            base_arr = self._load_opt(cd, f"c{i}", self.res_scale)
            if base_arr is None:
                base_arr = np.zeros((1, 1, 4), dtype=np.uint8)
            self.caps.append(base_arr)
            if i < len(chunk_texts):
                self.word_caps.append(C.load_word_variants(cd, i, chunk_texts[i], float(self.times[i][0]), float(self.times[i][1]), scale_fn=_scale_cap))
            else:
                self.word_caps.append([])

        self.endc = self._load_opt(cd, "end", self.res_scale)
        self.wm = self._load_opt(cd, "watermark", (0.78 if self.H >= self.W else 0.88) * self.res_scale)
        self.wm_pos = spec.get("watermark_pos", "top-right")
        self.wm_op = float(spec.get("watermark_opacity", 0.78))

        self._worlds = {}
        self._init_cast(spec["cast"])

    def _load_opt(self, cd, name, scale):
        p = os.path.join(cd, f"{name}.png")
        if not os.path.isfile(p):
            return None
        arr = np.array(Image.open(p).convert("RGBA"))
        if abs(scale - 1.0) > 0.02:
            arr = cv2.resize(arr, (max(1, int(arr.shape[1] * scale)), max(1, int(arr.shape[0] * scale))), interpolation=cv2.INTER_AREA)
        return arr

    def _world(self, scene_name):
        if scene_name not in self._worlds:
            self._worlds[scene_name] = CS.ParallaxWorld(scene_name, self.W, self.H)
        return self._worlds[scene_name]

    def _init_cast(self, cast_cfg):
        vec_ids = set(list_movie_characters())
        self.actors = {}
        self.actor_order = []
        n = len(cast_cfg)
        for idx, c in enumerate(cast_cfg):
            cid = c["char"]
            is_vec = bool(c.get("vector")) or cid in vec_ids
            obj = load_movie_character(cid) if is_vec else Character(cid)
            a = _CinemaActor(cid, is_vec, obj)
            if not is_vec:
                _s, _yo, rgb_d, alp_d = obj.load_layers(self.W, self.H)
                a.rgb_cache = rgb_d
                a.alp_cache = alp_d

            if self.W > self.H:
                xs = {2: (0.31, 0.69), 3: (0.24, 0.50, 0.76), 4: (0.17, 0.39, 0.61, 0.83)}.get(n, (0.31, 0.69))
                a.cx = xs[idx] * self.W
                a.base_ground_y = 0.89 * self.H
                a.target_h = 0.70 * self.H
            else:
                if n == 2:
                    a.cx = (0.28, 0.72)[idx] * self.W
                    a.base_ground_y = 0.82 * self.H
                    a.target_h = 0.44 * self.H
                elif n == 3:
                    a.cx = (0.27, 0.73, 0.50)[idx] * self.W
                    a.back_tier = idx in (0, 1)
                    a.scale_mult = 0.88 if a.back_tier else 0.96
                    a.base_ground_y = (0.74 if a.back_tier else 0.84) * self.H
                    a.target_h = 0.42 * self.H * a.scale_mult
                else:
                    a.cx = (0.27, 0.73, 0.30, 0.70)[idx] * self.W
                    a.back_tier = idx < 2
                    a.scale_mult = 0.84 if a.back_tier else 0.92
                    a.base_ground_y = (0.73 if a.back_tier else 0.84) * self.H
                    a.target_h = 0.40 * self.H * a.scale_mult
            a.default_facing = 0.42 if a.cx < self.W * 0.48 else (-0.42 if a.cx > self.W * 0.52 else 0.0)
            a.head_pivot = (a.cx, a.base_ground_y - a.target_h * 0.82)
            self.actors[cid] = a
            self.actor_order.append(cid)

    def _chunk_at(self, t):
        i = int(np.searchsorted(self.times[:, 0], t, side="right")) - 1
        return _clamp(i, 0, len(self.times) - 1)

    def _actor_walk_offset(self, cid, t):
        evts = [(k, m, self.times[k][0], self.times[k][1]) for k, m in enumerate(self.actor_motions) if m and self.speakers[k] == cid]
        if not evts:
            return True, 0.0, 0.0
        visible = not evts[0][1].startswith("enter_") or t >= evts[0][2]
        dx, dy = 0.0, 0.0
        span = 0.55 * self.W
        for _k, mot, sk, ek in evts:
            wd = min(0.85, max(0.32, (ek - sk) * 0.55))
            if mot.startswith("enter_"):
                side = -1.0 if mot.endswith("_left") else 1.0
                if sk <= t <= sk + wd:
                    u = (t - sk) / wd
                    dx = side * span * (1.0 - _smoothstep(u))
                    dy = -abs(math.sin(u * math.pi * 5.0)) * 12.0 * self.res_scale
                visible = t >= sk
            elif mot.startswith("exit_"):
                side = -1.0 if mot.endswith("_left") else 1.0
                ex0 = max(sk, ek - wd)
                if ex0 <= t <= ek:
                    u = (t - ex0) / max(0.1, ek - ex0)
                    dx = side * span * _smoothstep(u)
                    dy = -abs(math.sin(u * math.pi * 5.0)) * 12.0 * self.res_scale
                elif t > ek:
                    visible = False
        return visible, dx, dy

    def _shot_target(self, idx, t):
        kind = self.cams[idx] if idx < len(self.cams) and self.cams[idx] else None
        spk_id = self.speakers[idx]
        a = self.actors[spk_id]
        ts, te = self.times[idx]
        if not kind:
            expr = self.exprs[idx]
            if idx == 0 and (t - ts) < 1.1:
                kind = "wide"
            elif expr in ("shocked", "angry", "laughing"):
                kind = "closeup"
            elif expr in ("confused", "thinking", "point", "smug"):
                kind = "medium" if (idx % 2 == 0) else "twoshot"
            else:
                kind = "twoshot" if (idx % 3 != 2) else "medium"
        if kind == "wide":
            # Keep Frame 0 already moving smoothly (per virality rule: avoid a frozen opening frame)
            if idx == 0:
                u0 = _smoothstep((t - ts) / max(0.8, min(1.8, te - ts)))
                return 1.0 + 0.055 * u0, self.W * 0.5, self.H * (0.45 - 0.015 * u0), kind
            return 1.0, self.W * 0.5, self.H * 0.45, kind
        if kind == "medium":
            return 1.16, _clamp(a.cx, 0.20 * self.W, 0.80 * self.W), a.base_ground_y - a.target_h * 0.58, kind
        if kind == "reaction":
            reacts = self.reactions[idx] if idx < len(self.reactions) else {}
            r_id = next((c for c in self.actor_order if c != spk_id and reacts.get(c)), None)
            if r_id is None:
                r_id = next((c for c in self.actor_order if c != spk_id), spk_id)
            ra = self.actors[r_id]
            return 1.24, _clamp(ra.cx, 0.16 * self.W, 0.84 * self.W), ra.base_ground_y - ra.target_h * 0.65, kind
        if kind in ("closeup", "cut", "ots_left", "ots_right"):
            z = 1.32 if kind == "closeup" else (1.28 if kind.startswith("ots") else 1.22)
            ox = -0.06 * self.W if kind == "ots_left" else (0.06 * self.W if kind == "ots_right" else 0.0)
            return z, _clamp(a.cx + ox, 0.15 * self.W, 0.85 * self.W), a.base_ground_y - a.target_h * 0.68, kind
        if kind == "tracking":
            return 1.18, a.cx, self.H * 0.46, kind
        if kind == "twoshot":
            others = [self.actors[c] for c in self.actor_order if c != spk_id]
            other = min(others, key=lambda o: abs(o.cx - a.cx)) if others else a
            return 1.14, 0.5 * (a.cx + other.cx), self.H * 0.46, kind
        if kind in ("pan_left", "pan_right"):
            u = _smoothstep((t - ts) / max(0.25, te - ts))
            p0, p1 = (0.64 * self.W, 0.36 * self.W) if kind == "pan_left" else (0.36 * self.W, 0.64 * self.W)
            return 1.18, p0 + (p1 - p0) * u, self.H * 0.45, kind
        if kind == "shake":
            return 1.12, a.cx, self.H * 0.46, kind
        return 1.0, self.W * 0.5, self.H * 0.45, "wide"

    def render_frame(self, fi):
        t = fi / self.fps
        if t < self.dur:
            idx = self._chunk_at(t)
            talking = True
        else:
            idx = len(self.times) - 1
            talking = False

        cs, ce = float(self.times[idx][0]), float(self.times[idx][1])
        prev_idx = max(0, idx - 1)
        scene_now = self.chunk_scenes[idx] or self.scene_name
        w_mot = self.chunk_world_motions[idx] or self.world_motion
        veh = self.chunk_vehicles[idx] or self.vehicle
        wea = self.chunk_weathers[idx] or self.weather
        cur_fx = self.chunk_fxs[idx] or self.fx

        world = self._world(scene_now)
        bg_frame, winfo = world.compose(t, motion=w_mot, vehicle=veh, weather=wea, bg_speed=self.bg_speed, fx=cur_fx)

        # Resolve Cinema 2.5D camera params up front so world & cast separate by depth plane!
        z, fx, fy, cam_kind = 1.0, self.W * 0.5, self.H * 0.45, "wide"
        if self.cinema_cam and self.cams[idx] != "none":
            z1, fx1, fy1, cam_kind = self._shot_target(idx, t)
            if cam_kind == "cut" or idx == prev_idx:
                z, fx, fy = z1, fx1, fy1
            else:
                z0, fx0, fy0, _ = self._shot_target(prev_idx, t)
                bl = _smoothstep((t - cs) / 0.45)
                z = z0 + (z1 - z0) * bl
                fx = fx0 + (fx1 - fx0) * bl
                fy = fy0 + (fy1 - fy0) * bl
            if cam_kind == "shake":
                fx += math.sin(t * 42.0) * 12.0 * self.res_scale
                fy += math.cos(t * 51.0) * 9.0 * self.res_scale

        # Apply 0.58x parallax warp + subtle shallow DoF bokeh blur on background during closeups
        do_cam_warp = abs(z - 1.0) > 0.005 or cam_kind == "shake"
        if do_cam_warp:
            M_bg, _ = D25.perspective_plane_matrix(self.W, self.H, fx, fy, z, depth=0.58)
            frame = cv2.warpAffine(bg_frame, M_bg, (self.W, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            if z >= 1.18 and scene_now != "train_window":
                frame = cv2.GaussianBlur(frame, (0, 0), max(0.8, (z - 1.14) * 10.0))
        else:
            frame = bg_frame

        # Pre-compute M_1x once if camera zoom/pan active so shadows, actors & vehicle align natively!
        M_1x = None
        if do_cam_warp:
            M_1x, _ = D25.perspective_plane_matrix(self.W, self.H, fx, fy, z, depth=1.0)

        has_veh = veh not in ("none", "", "train_cabin")
        if has_veh:
            vb = CS.draw_vehicle_layer(np.zeros((self.H, self.W, 3), np.uint8), self.W, self.H, veh, winfo, layer="back")
            vb_mask = (np.max(vb, axis=2, keepdims=True) > 0).astype(np.float32)
            if do_cam_warp:
                vb = cv2.warpAffine(vb, M_1x, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
                vb_mask = cv2.warpAffine(vb_mask, M_1x, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)[..., None]
            frame = np.clip(frame.astype(np.float32) * (1.0 - vb_mask) + vb.astype(np.float32) * vb_mask, 0, 255).astype(np.uint8)

        active_spk = self.speakers[idx]
        active_expr = self.exprs[idx]
        active_reacts = self.reactions[idx] or {}
        if self.layout == "cutaway":
            visible_ids = [active_spk]
        else:
            visible_ids = list(self.actor_order)
            visible_ids.sort(key=lambda cid: (not self.actors[cid].back_tier, cid == active_spk))

        n_vis = len(visible_ids)
        bob = winfo.get("bob_px", 0.0)
        in_car = veh in ("car_sedan", "car_suv", "auto_rickshaw", "bike", "bus")
        in_train = veh == "train_cabin" or scene_now == "train_window"

        # Two-pass ROI compositing: draw compact ground shadows first directly onto `frame`, then actors ROI-by-ROI!
        actor_rois = []
        for slot_i, cid in enumerate(visible_ids):
            a = self.actors[cid]
            if not a.is_vector:
                en = resolve(active_expr if cid == active_spk else active_reacts.get(cid, "deadpan"), set(a.rgb_cache.keys()))
                al = a.alp_cache[en]
                rgb = a.rgb_cache[en]
                row_nz = np.flatnonzero(np.any(al > 0.005, axis=1))
                col_nz = np.flatnonzero(np.any(al > 0.005, axis=0))
                if len(row_nz) and len(col_nz):
                    ay0, ay1 = int(row_nz[0]), int(row_nz[-1]) + 1
                    ax0, ax1 = int(col_nz[0]), int(col_nz[-1]) + 1
                    al_c = al[ay0:ay1, ax0:ax1]
                    rgb_c = rgb[ay0:ay1, ax0:ax1]
                    f_layer = np.dstack([rgb_c.astype(np.float32)[..., ::-1] * al_c[..., None], al_c])
                    D25.apply_rim_light_and_ao(f_layer, key_dir=(1.0 if a.cx < self.W * 0.5 else -1.0), strength=0.28, inplace=True)
                    f_layer = D25.warp_25d_card(f_layer, a.cx - ax0, self.H * 0.55 - ay0, yaw_deg=(4.0 * math.sin(t * 1.4 + a.phase)))
                    actor_rois.append((f_layer, ax0, ay0))
                _ground_shadow_cam(frame, a.cx, self.H * 0.89, 135 * self.res_scale, 22 * self.res_scale, 0.40, 0.0, M_cam=M_1x)
                continue

            vis, wdx, wdy = self._actor_walk_offset(cid, t)
            if not vis:
                continue

            is_spk = cid == active_spk
            ex = active_expr if is_spk else active_reacts.get(cid, "deadpan")
            ex = resolve(ex, {"deadpan", "smirk", "wink", "laughing", "shocked", "angry", "confused", "shrug", "sad", "thinking", "point"})

            if self.layout == "cutaway":
                acx = 0.5 * self.W + wdx
                gy = 0.89 * self.H + wdy + bob
                th = 0.72 * self.H
            elif in_car:
                offsets = {1: (0.0,), 2: (-0.07, 0.07), 3: (-0.11, 0.0, 0.11), 4: (-0.13, -0.04, 0.04, 0.13)}.get(n_vis, (-0.07, 0.07))
                acx = (0.50 + offsets[slot_i % len(offsets)]) * self.W + wdx
                gy = 0.84 * self.H + wdy + bob
                th = a.target_h * 0.68
            elif in_train:
                offsets = {1: (0.30,), 2: (0.28, 0.72), 3: (0.22, 0.50, 0.78), 4: (0.18, 0.38, 0.62, 0.82)}.get(n_vis, (0.28, 0.72))
                acx = offsets[slot_i % len(offsets)] * self.W + wdx
                gy = 0.90 * self.H + wdy + bob
                th = a.target_h * 0.86
            else:
                acx = a.cx + wdx
                gy = a.base_ground_y + wdy
                th = a.target_h

            ang = self.angles[idx] if is_spk and self.angles[idx] else "auto"
            f_str = self.facings[idx] if is_spk and self.facings[idx] else None
            if f_str == "left":
                fac = -0.78
            elif f_str == "right":
                fac = 0.78
            elif f_str == "front":
                fac = 0.0
            elif in_car:
                fac = 0.88 if winfo.get("facing_sign", 1.0) >= 0 else -0.88
            elif w_mot and w_mot != "static" and not in_train:
                fac = 0.90 if winfo.get("facing_sign", 1.0) >= 0 else -0.90
            elif self.layout == "cutaway":
                fac = 0.0
            elif is_spk and self.face_each_other:
                fac = a.default_facing
            elif not is_spk and self.face_each_other:
                spk_x = self.actors[active_spk].cx
                fac = 0.52 if spk_x > a.cx else -0.52
            else:
                fac = a.default_facing

            cur_act = self.actions[idx] if is_spk and self.actions[idx] else None
            if not cur_act:
                if abs(wdx) > 4.0:
                    cur_act = "walk"
                elif in_car and is_spk and slot_i == 0:
                    cur_act = "drive"
                elif in_car:
                    cur_act = "sit_talk" if is_spk else "sit"
                elif in_train:
                    cur_act = "ride_train"
                elif w_mot in ("jog_scroll",):
                    cur_act = "jog"
                elif w_mot in ("run_scroll", "sprint_scroll", "run_left"):
                    cur_act = "sprint" if "sprint" in w_mot else "run"
                elif w_mot in ("walk_scroll", "walk_left"):
                    cur_act = "walk"
                elif is_spk and talking:
                    cur_act = {
                        "laughing": "laugh_hard",
                        "shrug": "shrug",
                        "confused": "shrug",
                        "point": "point",
                        "angry": "point",
                        "thinking": "thinking",
                    }.get(ex, "talk")
                else:
                    cur_act = {
                        "laughing": "laugh_hard",
                        "confused": "shrug",
                        "thinking": "thinking",
                        "angry": "cross_arms",
                    }.get(ex, "idle")

            mh = float(self.hopen[min(fi, len(self.hopen) - 1)]) if (is_spk and talking) else 0.0
            mdh = mh - float(self.hopen[max(0, fi - 2)]) if (is_spk and talking) else 0.0
            mw_shape = float(self.mshape[min(fi, len(self.mshape) - 1)]) if (is_spk and talking) else 0.0
            pose = CR.pose_at(cur_act, t, e=float(self.env[min(fi, len(self.env) - 1)]) if (is_spk and talking) else 0.0,
                              facing=fac, phase=a.phase, angle=ang)
            if is_spk and prev_idx != idx and (t - cs) < 0.24:
                prev_act = self.actions[prev_idx] or ("talk" if self.speakers[prev_idx] == cid else "idle")
                p_prev = CR.pose_at(prev_act, t, e=0.2, facing=fac, phase=a.phase, angle=self.angles[prev_idx] or "auto")
                pose = CR.blend_pose(p_prev, pose, _smoothstep((t - cs) / 0.24))

            if not in_car and not in_train:
                lift = max(0.0, -pose.get("hip_dy", 0.0) * (th / 540.0))
                sh_w = th * (0.28 if pose.get("sleep_mode", 0.0) > 0.5 else 0.14)
                _ground_shadow_cam(frame, acx, gy - 4.0 * self.res_scale, sh_w, max(6.0, th * 0.028), 0.45, lift, M_cam=M_1x)

            blink = 0.0 if ex in BLINKS_OFF else max(0.0, math.sin((t + a.phase) * 1.45) - 0.965) * 28.0
            dim = 1.0 if is_spk else 0.92
            layer_roi, ax0, ay0 = CR.render_cinema_actor(
                a.vspec, self.W, self.H, acx, gy, th, pose,
                expr=ex, mouth_h=mh, mouth_dh=mdh, blink_m=_clamp(blink, 0.0, 1.0),
                look_x=0.35 * fac if abs(fac) > 0.1 else 0.0, dim=dim, t=t,
                show_chair=(not in_car and not in_train), inside_vehicle=(in_car or in_train),
                mouth_w=mw_shape, return_roi=True,
            )
            actor_rois.append((layer_roi, ax0, ay0))

        for layer_roi, ax0, ay0 in actor_rois:
            _overlay_roi_cam(frame, layer_roi, ax0, ay0, M_1x)

        fg_roi = world.foreground_roi(t) if (not in_car and not in_train) else None
        if fg_roi is not None:
            fg_f, fx0, fy0 = fg_roi
            M_fg = None
            if do_cam_warp:
                M_fg, _ = D25.perspective_plane_matrix(self.W, self.H, fx, fy, z, depth=1.14)
            _overlay_roi_cam(frame, fg_f, fx0, fy0, M_fg)

        if has_veh:
            if do_cam_warp:
                vf = CS.draw_vehicle_layer(np.zeros((self.H, self.W, 3), np.uint8), self.W, self.H, veh, winfo, layer="front")
                vf_mask = (np.max(vf, axis=2, keepdims=True) > 0).astype(np.float32)
                vf = cv2.warpAffine(vf, M_1x, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
                vf_mask = cv2.warpAffine(vf_mask, M_1x, (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)[..., None]
                frame = np.clip(frame.astype(np.float32) * (1.0 - vf_mask) + vf.astype(np.float32) * vf_mask, 0, 255).astype(np.uint8)
            else:
                frame = CS.draw_vehicle_layer(frame, self.W, self.H, veh, winfo, layer="front")

        # World foreground fx (train window frame / rain streaks / speed lines)
        frame = world.draw_foreground_fx(frame, t, winfo)

        # Captions (word-by-word pop + 9:16 Reels/Shorts safe zone), end card, watermark
        if talking and idx < len(self.caps):
            cap = self.caps[idx]
            if idx < len(self.word_caps) and self.word_caps[idx]:
                for we, w_arr in self.word_caps[idx]:
                    cap = w_arr
                    if t <= we:
                        break
            cy = int(0.85 * self.H) if self.W > self.H else int(0.73 * self.H)
            cx0 = (self.W - cap.shape[1]) // 2
            _overlay_u8_rgba(frame, cap, cx0, cy - cap.shape[0] // 2)

        if not talking and self.endc is not None:
            _overlay_u8_rgba(frame, self.endc, (self.W - self.endc.shape[1]) // 2, int(0.45 * self.H))

        if self.wm is not None:
            m_x = int(round(36 * self.res_scale))
            m_y = int(round((72 if self.H > self.W else 36) * self.res_scale))
            wh, ww = self.wm.shape[:2]
            pos = {
                "top-left": (m_x, m_y),
                "top-right": (self.W - ww - m_x, m_y),
                "center-top": ((self.W - ww) // 2, m_y),
                "bottom-left": (m_x, self.H - wh - m_y),
                "bottom-right": (self.W - ww - m_x, self.H - wh - m_y),
            }.get(self.wm_pos, (self.W - ww - m_x, m_y))
            _overlay_u8_rgba(frame, self.wm, pos[0], pos[1], op=self.wm_op)

        return frame


def _init_cinema(spec):
    global _CR
    _CR = CinemaRenderer(spec)


def _encode_cinema_segment(job):
    _k, f0, f1, out_mp4, ff = job
    w, h, fps = _CR.W, _CR.H, _CR.fps
    qual = _CR.spec.get("quality", "hd")
    enc_args = _cinema_encoder_args(ff, qual)
    cmd = [
        ff, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
        *enc_args, out_mp4,
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for fi in range(f0, f1):
            p.stdin.write(_CR.render_frame(fi).tobytes())
    finally:
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg failed while encoding a Cinema segment.")
    return _k, f1 - f0


def render_cinema_video(
    audio_path, chunks, timing, out_path, *,
    cast, scene="city_street", world_motion="static", vehicle="none", weather="clear", fx="auto", bg_speed=1.0,
    layout="stage", bgm="none", bgm_volume=0.22, sfx_volume=0.45,
    aspect="16:9", quality="hd", fps=30, subtitle_style="cinema",
    cinema_cam=True, face_each_other=True, tail=0.5, end_text="",
    watermark_on=True, watermark_name="Mic Down", watermark_handle="@micd.own",
    watermark_pos="top-right", watermark_opacity=0.78,
    auto_sfx=True, scene_transition=None, is_first_scene=True,
    workers=None, progress=None,
):
    """Render a Cinema V2 scene video clip with parallax scrolling, vehicles, multi-angle cast & foley."""
    prog = progress or (lambda f, m="": None)
    base_w, base_h = ASPECT_SIZES.get(aspect, ASPECT_SIZES["16:9"])
    rw, rh = RESOLUTION_SIZES.get((aspect, quality), (base_w, base_h))
    fps = max(12, min(60, int(fps or 30)))

    tmp = tempfile.mkdtemp(prefix="cinema_")
    try:
        prog(0.02, "Analyzing voice envelope")
        x = A.decode_mono16k(audio_path)
        dur = len(x) / 16000.0
        total = dur + tail
        n_frames_total = int(round(total * fps))
        env, hopen, envs, mshape = A.viseme_envelope(x, fps, n_frames_total + 6, dur)
        env_path = os.path.join(tmp, "env.npz")
        np.savez(env_path, env=env, hopen=hopen, envs=envs, mshape=mshape)

        sfx_cues = []
        bgm_segs = []
        cur_bgm = bgm or "none"
        for i, ch in enumerate(chunks):
            t0, t1 = timing[i]
            for sn in ch.get("sfx") or []:
                sfx_cues.append((float(t0), sn))
            if ch.get("bgm"):
                cur_bgm = ch["bgm"]
            if cur_bgm and cur_bgm != "none":
                if bgm_segs and bgm_segs[-1][2] == cur_bgm:
                    bgm_segs[-1][1] = float(t1)
                else:
                    bgm_segs.append([float(t0), float(t1), cur_bgm])
        if auto_sfx and sfx_volume > 0:
            sfx_cues.extend(
                sfx.plan_retention_sfx(
                    chunks, timing, dur,
                    scene_transition=scene_transition,
                    is_first_scene=is_first_scene,
                )
            )
        if bgm_segs and tail > 0:
            bgm_segs[-1][1] = float(total)

        join_audio = audio_path
        if sfx_cues or (bgm_segs and bgm_volume > 0):
            prog(0.04, "Mixing Cinema foley & soundtrack")
            mixed = os.path.join(tmp, "mixed.wav")
            sfx.mix_movie_audio(audio_path, mixed, [], sfx_cues, bgm_segs, total, sfx_volume=sfx_volume, bgm_volume=bgm_volume)
            join_audio = mixed

        prog(0.06, "Preparing subtitles & cast labels")
        caps_dir = os.path.join(tmp, "caps")
        vec_ids = set(list_movie_characters())
        name_by_id = {}
        for c in cast:
            cid = c["char"]
            name_by_id[cid] = c.get("name") or (load_movie_character(cid)["name"] if cid in vec_ids else Character(cid).name)
        col_by_id = {c["char"]: c.get("color") or CAST_COLORS[i % len(CAST_COLORS)] for i, c in enumerate(cast)}
        chunk_speakers = [(name_by_id.get(c["speaker"], c["speaker"]), col_by_id.get(c["speaker"], "#ff4fa3")) for c in chunks]

        C.render_images(
            caps_dir, [c["text"] for c in chunks], end_text, "", "",
            watermark_name=(watermark_name if watermark_on else ""),
            watermark_handle=(watermark_handle if watermark_on else ""),
            chunk_speakers=chunk_speakers, subtitle_style=subtitle_style,
        )

        spec = {
            "width": rw, "height": rh, "fps": fps,
            "dur": dur, "total": total, "env_path": env_path, "caps_dir": caps_dir,
            "n_chunks": len(chunks), "timing": timing,
            "chunk_texts": [c["text"] for c in chunks],
            "exprs": [c["expr"] for c in chunks],
            "speakers": [c["speaker"] for c in chunks],
            "reactions": [c.get("reactions", {}) for c in chunks],
            "cams": [c.get("cam") for c in chunks],
            "actor_motions": [c.get("motion") for c in chunks],
            "actions": [c.get("action") or c.get("gesture") for c in chunks],
            "facings": [c.get("facing") for c in chunks],
            "angles": [c.get("angle") for c in chunks],
            "chunk_world_motions": [c.get("world_motion") for c in chunks],
            "chunk_vehicles": [c.get("vehicle") for c in chunks],
            "chunk_weathers": [c.get("weather") for c in chunks],
            "chunk_scenes": [c.get("scene") for c in chunks],
            "chunk_fxs": [c.get("fx") for c in chunks],
            "cast": cast, "layout": layout,
            "cinema_cam": cinema_cam, "face_each_other": face_each_other,
            "scene": scene, "world_motion": world_motion, "vehicle": vehicle, "weather": weather, "fx": fx, "bg_speed": bg_speed,
            "watermark_pos": watermark_pos, "watermark_opacity": watermark_opacity,
            "quality": quality,
        }

        if workers is None:
            workers = max(1, min(4, (os.cpu_count() or 2) // 2))
        max_seg = max(60, fps * 3)
        seg_len = max(18, min(max_seg, (n_frames_total + workers - 1) // max(1, workers))) if workers > 1 else max_seg
        ff = A.ffmpeg_exe()
        jobs = [(k, f0, min(n_frames_total, f0 + seg_len), os.path.join(tmp, f"seg_{k:04d}.mp4"), ff)
                for k, f0 in enumerate(range(0, n_frames_total, seg_len))]
        done = 0
        if workers == 1:
            _init_cinema(spec)
            for j in jobs:
                _encode_cinema_segment(j)
                done += j[2] - j[1]
                prog(0.08 + 0.88 * done / max(1, n_frames_total), f"Rendering {done}/{n_frames_total} frames")
        else:
            ctx = multiprocessing.get_context("spawn")
            with cf.ProcessPoolExecutor(max_workers=workers, mp_context=ctx, initializer=_init_cinema, initargs=(spec,)) as ex:
                for _, n in ex.map(_encode_cinema_segment, jobs):
                    done += n
                    prog(0.08 + 0.88 * done / max(1, n_frames_total), f"Rendering {done}/{n_frames_total} frames")

        prog(0.96, "Encoding Cinema audio + video")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            for j in jobs:
                f.write("file '" + j[3].replace("\\", "/") + "'\n")
        vid_len = n_frames_total / fps
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        part = out_path + ".part.mp4"
        cmd = [
            ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", join_audio,
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-ac", "2", "-ar", "44100",
            "-b:a", "192k", "-af", "apad", "-t", f"{vid_len:.3f}", "-movflags", "+faststart", part,
        ]
        if subprocess.run(cmd).returncode != 0:
            raise RuntimeError("ffmpeg failed while joining Cinema video.")
        os.replace(part, out_path)
        prog(1.0, "Done")
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
