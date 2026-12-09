"""2D Hierarchical Puppet Rig engine: forward-kinematics limbs, procedural gestures, and walk cycles."""
import math
import os
import cv2
import numpy as np
from PIL import Image


def _rot(cx, cy, deg, tx=0.0, ty=0.0, sc=1.0):
    r = math.radians(deg)
    c, s = math.cos(r) * sc, math.sin(r) * sc
    return np.array(
        [[c, -s, cx - c * cx + s * cy + tx], [s, c, cy - s * cx - c * cy + ty], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )


GESTURE_NAMES = ("talk", "point", "wave", "shrug", "facepalm", "cross_arms", "idle")


def gesture_pose(gesture, t, e=0.0, walking=False, phase=0.0):
    """Return joint angles (deg) for a 2D puppet rig:
    dict keys: torso_deg, arm_l_up, arm_l_low, arm_r_up, arm_r_low, leg_l, leg_r, head_deg.
    """
    g = (gesture or "talk").lower()
    if walking:
        stride = math.sin(t * 9.5 + phase)
        return {
            "torso_deg": 2.0 * abs(stride) * 0.4,
            "arm_l_up": -24.0 * stride,
            "arm_l_low": -12.0 - 10.0 * max(0.0, stride),
            "arm_r_up": 24.0 * stride,
            "arm_r_low": -12.0 - 10.0 * max(0.0, -stride),
            "leg_l": 26.0 * stride,
            "leg_r": -26.0 * stride,
            "head_deg": 1.8 * math.sin(t * 4.5 + phase),
        }

    # Subtle breathing baseline
    breathe = math.sin(t * 2.1 + phase)
    beat = math.sin(t * 6.8 + phase) * min(1.0, e * 1.4)

    if g == "point":
        return {
            "torso_deg": 3.0 + 1.2 * beat,
            "arm_l_up": 8.0 + 4.0 * breathe,
            "arm_l_low": -12.0,
            "arm_r_up": -78.0 - 10.0 * beat,
            "arm_r_low": -14.0 + 6.0 * beat,
            "leg_l": 0.0,
            "leg_r": 0.0,
            "head_deg": 2.5 * beat,
        }
    if g == "wave":
        w = math.sin(t * 10.5)
        return {
            "torso_deg": -2.0 + 1.5 * breathe,
            "arm_l_up": 6.0,
            "arm_l_low": -8.0,
            "arm_r_up": -115.0 + 14.0 * w,
            "arm_r_low": -36.0 + 28.0 * w,
            "leg_l": 0.0,
            "leg_r": 0.0,
            "head_deg": 4.0 * w * 0.35,
        }
    if g == "shrug":
        lift = 0.5 + 0.5 * math.sin(t * 3.4 + phase)
        return {
            "torso_deg": 0.0,
            "arm_l_up": 42.0 + 14.0 * lift,
            "arm_l_low": 55.0 + 12.0 * lift,
            "arm_r_up": -42.0 - 14.0 * lift,
            "arm_r_low": -55.0 - 12.0 * lift,
            "leg_l": 0.0,
            "leg_r": 0.0,
            "head_deg": 7.0 * (lift - 0.3),
        }
    if g == "facepalm":
        return {
            "torso_deg": -4.5,
            "arm_l_up": 8.0,
            "arm_l_low": -8.0,
            "arm_r_up": -128.0 + 3.0 * breathe,
            "arm_r_low": 98.0,
            "leg_l": 0.0,
            "leg_r": 0.0,
            "head_deg": 10.0 + 1.5 * breathe,
        }
    if g == "cross_arms":
        return {
            "torso_deg": -1.5 + 0.8 * breathe,
            "arm_l_up": 28.0,
            "arm_l_low": -76.0,
            "arm_r_up": -28.0,
            "arm_r_low": 76.0,
            "leg_l": 0.0,
            "leg_r": 0.0,
            "head_deg": -2.0 + 1.2 * breathe,
        }
    if g == "talk":
        return {
            "torso_deg": 0.8 * math.sin(t * 1.4 + phase) + 1.4 * beat,
            "arm_l_up": 12.0 + 18.0 * beat + 4.0 * breathe,
            "arm_l_low": -26.0 - 16.0 * abs(beat),
            "arm_r_up": -14.0 - 22.0 * beat - 4.0 * breathe,
            "arm_r_low": 24.0 + 18.0 * abs(beat),
            "leg_l": 0.0,
            "leg_r": 0.0,
            "head_deg": 2.2 * beat + 1.1 * math.sin(t * 1.9 + phase),
        }
    # "idle"
    return {
        "torso_deg": 0.5 * breathe,
        "arm_l_up": 4.0 + 3.0 * breathe,
        "arm_l_low": -6.0,
        "arm_r_up": -4.0 - 3.0 * breathe,
        "arm_r_low": 6.0,
        "leg_l": 0.0,
        "leg_r": 0.0,
        "head_deg": 1.2 * math.sin(t * 1.7 + phase),
    }


def _place_part(char_dir, rel_path, src_w, src_h, S, out_w, out_h, x_off, y_off, flip_x=False):
    p = os.path.join(char_dir, rel_path)
    if not os.path.isfile(p):
        return None
    im = np.array(Image.open(p).convert("RGBA"))
    if flip_x:
        im = im[:, ::-1]
    full_w, full_h = int(round(src_w * S)), int(round(src_h * S))
    bgr = cv2.resize(im[..., :3], (full_w, full_h), interpolation=cv2.INTER_LANCZOS4)[..., ::-1].astype(np.float32)
    al = cv2.resize(im[..., 3], (full_w, full_h), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0

    def _canvas(src):
        sh, sw = src.shape[:2]
        dst = np.zeros((out_h, out_w) + src.shape[2:], dtype=np.float32)
        dx0, dy0 = max(0, x_off), max(0, -y_off)
        dx1, dy1 = min(out_w, x_off + sw), min(out_h, -y_off + sh)
        if dx1 <= dx0 or dy1 <= dy0:
            return dst
        sx0, sy0 = dx0 - x_off, dy0 + y_off
        dst[dy0:dy1, dx0:dx1] = src[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
        return dst

    c_al = _canvas(al)
    c_bgr = _canvas(bgr) * c_al[..., None]
    return np.dstack([c_bgr, c_al])  # premultiplied BGRA float32


class PuppetRig:
    """Modular hierarchical 2D puppet rig driven by `character.json['rig']`."""

    def __init__(self, char_obj, S, out_w, out_h, x_off, y_off, flip_x=False):
        self.cfg = char_obj.cfg
        rig = self.cfg["rig"]
        self.src_w, self.src_h = char_obj.src_w, char_obj.src_h
        self.S = S
        self.W, self.H = out_w, out_h
        self.x_off, self.y_off = x_off, y_off
        self.flip_x = flip_x

        parts_cfg = rig.get("parts", {})
        self.parts = {}
        for name in ("torso", "arm_l_upper", "arm_l_forearm", "arm_r_upper", "arm_r_forearm", "leg_l", "leg_r"):
            rel = parts_cfg.get(name)
            if rel:
                self.parts[name] = _place_part(
                    char_obj.dir, rel, self.src_w, self.src_h, S, out_w, out_h, x_off, y_off, flip_x=flip_x
                )

        def pt(key, default_xy):
            xy = rig.get("joints", {}).get(key, default_xy)
            x = (self.src_w - 1 - xy[0]) if flip_x else xy[0]
            return (x * S + x_off, xy[1] * S - y_off)

        self.joints = {
            "hip_center": pt("hip_center", [self.src_w * 0.5, self.src_h * 0.72]),
            "leg_l": pt("leg_l", [self.src_w * 0.43, self.src_h * 0.72]),
            "leg_r": pt("leg_r", [self.src_w * 0.57, self.src_h * 0.72]),
            "shoulder_l": pt("shoulder_l", [self.src_w * 0.35, self.src_h * 0.44]),
            "elbow_l": pt("elbow_l", [self.src_w * 0.28, self.src_h * 0.56]),
            "shoulder_r": pt("shoulder_r", [self.src_w * 0.65, self.src_h * 0.44]),
            "elbow_r": pt("elbow_r", [self.src_w * 0.72, self.src_h * 0.56]),
            "neck": pt("neck", self.cfg.get("head_pivot", [self.src_w * 0.5, self.src_h * 0.36])),
        }

    def compose(self, head_bgra, cam_m, base_m, pose, dim=1.0):
        """Return list of `(warped_bgra, dim)` layers in z-order (`legs -> back_arm -> torso -> head -> front_arm`)."""
        flip_sgn = -1.0 if self.flip_x else 1.0
        j = self.joints
        M_base = cam_m @ base_m
        M_torso = M_base @ _rot(j["hip_center"][0], j["hip_center"][1], pose["torso_deg"] * flip_sgn)

        layers = []

        def emit(part, M):
            if part is None:
                return
            w = cv2.warpAffine(part, M[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
            layers.append((w, dim))

        # Legs attached at hips under torso rotation slightly damped
        emit(self.parts.get("leg_l"), M_base @ _rot(j["leg_l"][0], j["leg_l"][1], pose["leg_l"] * flip_sgn))
        emit(self.parts.get("leg_r"), M_base @ _rot(j["leg_r"][0], j["leg_r"][1], pose["leg_r"] * flip_sgn))

        # Back arm (left side when facing front/right)
        M_al_u = M_torso @ _rot(j["shoulder_l"][0], j["shoulder_l"][1], pose["arm_l_up"] * flip_sgn)
        M_al_l = M_al_u @ _rot(j["elbow_l"][0], j["elbow_l"][1], pose["arm_l_low"] * flip_sgn)
        emit(self.parts.get("arm_l_upper"), M_al_u)
        emit(self.parts.get("arm_l_forearm"), M_al_l)

        # Torso & head
        emit(self.parts.get("torso"), M_torso)
        M_head = M_torso @ _rot(j["neck"][0], j["neck"][1], pose["head_deg"] * flip_sgn)
        if head_bgra is not None:
            w_h = cv2.warpAffine(head_bgra, M_head[:2], (self.W, self.H), flags=cv2.INTER_LINEAR, borderValue=0)
            layers.append((w_h, dim))

        # Front arm (right side)
        M_ar_u = M_torso @ _rot(j["shoulder_r"][0], j["shoulder_r"][1], pose["arm_r_up"] * flip_sgn)
        M_ar_l = M_ar_u @ _rot(j["elbow_r"][0], j["elbow_r"][1], pose["arm_r_low"] * flip_sgn)
        emit(self.parts.get("arm_r_upper"), M_ar_u)
        emit(self.parts.get("arm_r_forearm"), M_ar_l)
        return layers
