"""Cinema V2 Pro 2D Vector Puppet Rig: 2x supersampled cel-shaded art, tapered anatomy, multi-angle & open actions."""
import math
import cv2
import numpy as np

from . import depth25d as D25
from .vector_rig import blend_pose as _base_blend, pose_at as _base_pose_at

CINEMA_ACTIONS = (
    "idle", "talk", "walk", "jog", "run", "sprint",
    "sit", "sit_talk", "drive", "ride_train", "sleep", "lie_awake",
    "clap", "wave", "point", "shrug", "thinking", "laugh_hard", "facepalm",
    "dance", "jump", "cross_arms", "phone_hold", "typing",
)

CINEMA_ANGLES = ("auto", "front", "three_quarter_left", "three_quarter_right", "side_left", "side_right", "back")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _pt_from(px, py, length, deg):
    r = math.radians(deg)
    return px + length * math.sin(r), py + length * math.cos(r)


def _shade(col, factor=0.78):
    return tuple(max(0, min(255, int(round(c * factor)))) for c in col)


def _tint(col, add=26):
    return tuple(max(0, min(255, int(round(c + add)))) for c in col)


def parse_angle(angle_str, facing=0.0):
    """Return `(yaw, back_view)` for a Cinema angle or legacy facing float."""
    a = (angle_str or "auto").lower().strip().replace("-", "_")
    if a in ("front", "center"):
        return 0.0, False
    if a in ("three_quarter_left", "3_4_left", "34_left"):
        return -0.48, False
    if a in ("three_quarter_right", "3_4_right", "34_right"):
        return 0.48, False
    if a in ("side_left", "left", "profile_left"):
        return -0.92, False
    if a in ("side_right", "right", "profile_right"):
        return 0.92, False
    if a in ("back", "ots", "behind"):
        return 0.0, True
    return _clamp(float(facing or 0.0), -1.0, 1.0), False


def pose_at(action, t, e=0.0, facing=0.0, phase=0.0, angle="auto"):
    """Compute multi-angle skeletal channels + Cinema posture metadata."""
    act = (action or "idle").lower().strip().replace("-", "_")
    yaw_ang, back_view = parse_angle(angle, facing=facing)
    dir_s = 1.0 if yaw_ang >= 0 else -1.0
    br = math.sin(t * 2.2 + phase)
    talk_beat = math.sin(t * 7.2 + phase) * min(1.0, e * 1.45)

    p = _base_pose_at(
        act if act in ("idle", "talk", "walk", "run", "clap", "wave", "point", "shrug", "laugh_hard", "facepalm", "dance", "jump", "cross_arms", "phone_hold", "typing") else "idle",
        t, e=e, facing=yaw_ang, phase=phase,
    )
    p["back_view"] = 1.0 if back_view else 0.0
    p["body_roll"] = 0.0
    p["seat_mode"] = 0.0
    p["sleep_mode"] = 0.0
    p["dust_level"] = 0.0

    if act == "jog":
        u = t * 8.4 + phase
        st, ct = math.sin(u), math.cos(u)
        p["yaw"] = dir_s * 0.86 if abs(yaw_ang) < 0.7 else yaw_ang
        p["torso_deg"] = dir_s * (8.5 + 2.0 * abs(st))
        p["hip_dy"] = -17.0 * abs(ct)
        p["hair_lag"] = -dir_s * 8.0 + 4.5 * ct
        p["head_deg"] = -dir_s * 2.0 + 2.0 * st
        p["l_thigh"] = 34.0 * st * dir_s + 5.0 * dir_s
        p["l_knee"] = -44.0 * dir_s * (0.35 + 0.65 * max(0.0, st))
        p["r_thigh"] = -34.0 * st * dir_s + 5.0 * dir_s
        p["r_knee"] = -44.0 * dir_s * (0.35 + 0.65 * max(0.0, -st))
        p["l_shldr"] = -34.0 * st * dir_s
        p["l_elbow"] = 78.0 * dir_s
        p["l_hand"] = "fist"
        p["r_shldr"] = 34.0 * st * dir_s
        p["r_elbow"] = 78.0 * dir_s
        p["r_hand"] = "fist"
        p["dust_level"] = 0.35

    elif act in ("run", "sprint"):
        fast = 1.24 if act == "sprint" else 1.0
        u = t * (12.0 * fast) + phase
        st, ct = math.sin(u), math.cos(u)
        p["yaw"] = dir_s * 0.92 if abs(yaw_ang) < 0.7 else yaw_ang
        p["torso_deg"] = dir_s * ((21.0 if act == "sprint" else 16.0) + 3.0 * st)
        p["hip_dy"] = -28.0 * fast * abs(ct)
        p["hair_lag"] = -dir_s * (18.0 if act == "sprint" else 14.0) + 6.5 * ct
        p["head_deg"] = -dir_s * 6.0 + 2.5 * st
        p["l_thigh"] = (56.0 if act == "sprint" else 48.0) * st * dir_s + 10.0 * dir_s
        p["l_knee"] = -(78.0 if act == "sprint" else 68.0) * dir_s * (0.35 + 0.65 * max(0.0, st))
        p["r_thigh"] = -(56.0 if act == "sprint" else 48.0) * st * dir_s + 10.0 * dir_s
        p["r_knee"] = -(78.0 if act == "sprint" else 68.0) * dir_s * (0.35 + 0.65 * max(0.0, -st))
        p["l_shldr"] = -58.0 * st * dir_s
        p["l_elbow"] = 94.0 * dir_s
        p["l_hand"] = "fist"
        p["r_shldr"] = 58.0 * st * dir_s
        p["r_elbow"] = 94.0 * dir_s
        p["r_hand"] = "fist"
        p["dust_level"] = 1.0 if act == "sprint" else 0.7

    elif act in ("sit", "sit_talk", "ride_train"):
        p["seat_mode"] = 1.0
        if act == "ride_train":
            p["hip_dy"] = 66.0 + 2.5 * math.sin(t * 7.5 + phase)
            p["torso_deg"] = -1.5 + 1.2 * math.sin(t * 5.2 + phase)
        else:
            p["hip_dy"] = 68.0
            p["torso_deg"] = -2.0 + 1.0 * br + (1.2 * talk_beat if act == "sit_talk" else 0.0)
        side_s = dir_s if abs(yaw_ang) > 0.25 else 0.0
        if abs(yaw_ang) > 0.25:
            p["l_thigh"] = 82.0 * side_s
            p["l_knee"] = -80.0 * side_s
            p["r_thigh"] = 78.0 * side_s
            p["r_knee"] = -76.0 * side_s
        else:
            p["l_thigh"] = -32.0
            p["l_knee"] = 28.0
            p["r_thigh"] = 32.0
            p["r_knee"] = -28.0
        if act == "sit_talk":
            p["l_shldr"] = -22.0 - 16.0 * talk_beat
            p["l_elbow"] = 62.0 + 14.0 * abs(talk_beat)
            p["r_shldr"] = 24.0 + 18.0 * talk_beat
            p["r_elbow"] = -62.0 - 14.0 * abs(talk_beat)
        else:
            p["l_shldr"] = -16.0 - 4.0 * talk_beat
            p["l_elbow"] = 54.0 * (side_s if abs(yaw_ang) > 0.4 else 1.0)
            p["r_shldr"] = 16.0 + 4.0 * talk_beat
            p["r_elbow"] = 54.0 * side_s if abs(yaw_ang) > 0.4 else -54.0

    elif act == "drive":
        p["seat_mode"] = 1.0
        steer = 8.0 * math.sin(t * 3.1 + phase)
        p["yaw"] = dir_s * 0.88 if abs(yaw_ang) < 0.4 else yaw_ang
        p["hip_dy"] = 70.0 + 2.2 * math.sin(t * 14.0)
        p["torso_deg"] = dir_s * 6.0 + 0.8 * math.cos(t * 11.0)
        p["head_deg"] = dir_s * 2.0 + 1.5 * talk_beat
        p["l_thigh"] = 80.0 * dir_s
        p["l_knee"] = -72.0 * dir_s
        p["r_thigh"] = 84.0 * dir_s
        p["r_knee"] = -74.0 * dir_s
        p["l_shldr"] = 52.0 * dir_s + steer
        p["l_elbow"] = 24.0 * dir_s
        p["l_hand"] = "fist"
        p["r_shldr"] = 56.0 * dir_s - steer
        p["r_elbow"] = 20.0 * dir_s
        p["r_hand"] = "fist"

    elif act in ("sleep", "lie_awake"):
        p["sleep_mode"] = 1.0 if act == "sleep" else 0.5
        p["yaw"] = dir_s * 0.88 if abs(yaw_ang) < 0.35 else yaw_ang
        p["body_roll"] = 88.0 * dir_s
        p["torso_deg"] = 1.0 * br
        p["head_deg"] = -4.0 * dir_s
        p["l_thigh"] = 14.0 * dir_s
        p["l_knee"] = -20.0 * dir_s
        p["r_thigh"] = 6.0 * dir_s
        p["r_knee"] = -10.0 * dir_s
        if act == "sleep":
            p["l_shldr"] = 16.0 * dir_s
            p["l_elbow"] = 84.0 * dir_s
            p["r_shldr"] = 36.0 * dir_s
            p["r_elbow"] = 96.0 * dir_s
        else:
            p["l_shldr"] = 14.0 * dir_s
            p["l_elbow"] = 70.0 * dir_s
            p["r_shldr"] = 76.0 * dir_s
            p["r_elbow"] = 34.0 * dir_s
            p["r_hand"] = "fist"

    elif act == "thinking":
        p["yaw"] = yaw_ang if angle != "auto" else (0.18 if facing >= 0 else -0.18)
        p["head_deg"] = -7.0 + 1.8 * br
        p["torso_deg"] = -2.0 + 0.8 * br
        p["l_shldr"] = -14.0
        p["l_elbow"] = 30.0
        p["r_shldr"] = 24.0
        p["r_elbow"] = -152.0
        p["r_hand"] = "open"

    elif angle != "auto":
        p["yaw"] = yaw_ang

    if back_view:
        p["back_view"] = 1.0
        p["yaw"] = 0.0

    return p


def blend_pose(a, b, alpha):
    return _base_blend(a, b, alpha)


# ---------------------------------------------------------------------------- pro 2D vector drawing
def _tapered_chain(bgr, al, joints, radii, fill_col, ink_col, ink_w, cel_shadow=True):
    """Draw a multi-joint tapered limb (thigh+shin or upper+forearm) with ZERO dividing joint seams."""
    iw = max(2.0, ink_w)
    segs = []
    for i in range(len(joints) - 1):
        p0, p1 = joints[i], joints[i + 1]
        r0, r1 = radii[i], radii[i + 1]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy)
        if L >= 1.0:
            segs.append((p0, p1, r0, r1, -dy / L, dx / L))
    if not segs:
        return

    # Pass 1: Continuous outer ink silhouette across ALL segments & joints
    for p0, p1, r0, r1, nx, ny in segs:
        outer = np.array([
            [p0[0] + nx * (r0 + iw), p0[1] + ny * (r0 + iw)],
            [p1[0] + nx * (r1 + iw), p1[1] + ny * (r1 + iw)],
            [p1[0] - nx * (r1 + iw), p1[1] - ny * (r1 + iw)],
            [p0[0] - nx * (r0 + iw), p0[1] - ny * (r0 + iw)],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [outer], ink_col, cv2.LINE_AA)
        cv2.fillPoly(al, [outer], 255, cv2.LINE_AA)
        cv2.circle(bgr, (int(round(p0[0])), int(round(p0[1]))), max(2, int(round(r0 + iw))), ink_col, -1, cv2.LINE_AA)
        cv2.circle(al, (int(round(p0[0])), int(round(p0[1]))), max(2, int(round(r0 + iw))), 255, -1, cv2.LINE_AA)
    last_p, last_r = joints[-1], radii[-1]
    cv2.circle(bgr, (int(round(last_p[0])), int(round(last_p[1]))), max(2, int(round(last_r + iw))), ink_col, -1, cv2.LINE_AA)
    cv2.circle(al, (int(round(last_p[0])), int(round(last_p[1]))), max(2, int(round(last_r + iw))), 255, -1, cv2.LINE_AA)

    # Pass 2: Seamless inner color + cel-shadow across ALL segments
    sh_col = _shade(fill_col, 0.80)
    for p0, p1, r0, r1, nx, ny in segs:
        inner = np.array([
            [p0[0] + nx * r0, p0[1] + ny * r0],
            [p1[0] + nx * r1, p1[1] + ny * r1],
            [p1[0] - nx * r1, p1[1] - ny * r1],
            [p0[0] - nx * r0, p0[1] - ny * r0],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [inner], fill_col, cv2.LINE_AA)
        cv2.circle(bgr, (int(round(p0[0])), int(round(p0[1]))), max(2, int(round(r0))), fill_col, -1, cv2.LINE_AA)
        if cel_shadow and r0 >= 5.0:
            sh_poly = np.array([
                [p0[0] - nx * (r0 * 0.35), p0[1] - ny * (r0 * 0.35)],
                [p1[0] - nx * (r1 * 0.35), p1[1] - ny * (r1 * 0.35)],
                [p1[0] - nx * r1, p1[1] - ny * r1],
                [p0[0] - nx * r0, p0[1] - ny * r0],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [sh_poly], sh_col, cv2.LINE_AA)
    cv2.circle(bgr, (int(round(last_p[0])), int(round(last_p[1]))), max(2, int(round(last_r))), fill_col, -1, cv2.LINE_AA)


def _tapered_limb(bgr, al, p0, p1, r0, r1, fill_col, ink_col, ink_w, cel_shadow=True):
    _tapered_chain(bgr, al, [p0, p1], [r0, r1], fill_col, ink_col, ink_w, cel_shadow=cel_shadow)


def _draw_sneaker(bgr, al, ankle, foot_dir, scale, shoe_col, ink_col, ink_w):
    """Draw a stylish 2D sneaker with toe curve, midsole white stripe, and ink outline."""
    ax, ay = float(ankle[0]), float(ankle[1])
    fd = 1.0 if foot_dir >= 0 else -1.0
    iw = max(2, int(round(ink_w)))
    mid_col = (232, 234, 240) if max(shoe_col) < 160 else (180, 184, 194)

    # Sneaker profile polygon: heel back -> ankle collar -> toe vamp -> sole flat
    pts = np.array([
        [ax - fd * 9 * scale, ay - 3 * scale],
        [ax + fd * 7 * scale, ay - 5 * scale],
        [ax + fd * 24 * scale, ay + 4 * scale],
        [ax + fd * 26 * scale, ay + 12 * scale],
        [ax - fd * 12 * scale, ay + 12 * scale],
    ], dtype=np.int32)
    cv2.fillPoly(bgr, [pts], shoe_col, cv2.LINE_AA)
    cv2.fillPoly(al, [pts], 255, cv2.LINE_AA)
    # Sole strip along bottom edge
    sole = np.array([
        [ax - fd * 11 * scale, ay + 8 * scale],
        [ax + fd * 25 * scale, ay + 8 * scale],
        [ax + fd * 26 * scale, ay + 12 * scale],
        [ax - fd * 12 * scale, ay + 12 * scale],
    ], dtype=np.int32)
    cv2.fillPoly(bgr, [sole], mid_col, cv2.LINE_AA)
    cv2.polylines(bgr, [pts], True, ink_col, iw, cv2.LINE_AA)
    cv2.polylines(al, [pts], True, 255, iw, cv2.LINE_AA)


def _draw_hand(bgr, al, wrist, ang_deg, hand_pose, scale, skin_col, ink_col, ink_w, is_far=False):
    """Draw contoured cartoon palm + thumb + articulated fingers (no stick lines)."""
    wx, wy = float(wrist[0]), float(wrist[1])
    iw = max(2, int(round(ink_w * 0.9)))
    px_c, py_c = _pt_from(wx, wy, 5.5 * scale, ang_deg)
    rx, ry = max(3, int(round(8.2 * scale))), max(4, int(round(10.5 * scale)))
    center = (int(round(px_c)), int(round(py_c)))

    cv2.ellipse(bgr, center, (rx + iw, ry + iw), -ang_deg, 0, 360, ink_col, -1, cv2.LINE_AA)
    cv2.ellipse(al, center, (rx + iw, ry + iw), -ang_deg, 0, 360, 255, -1, cv2.LINE_AA)
    cv2.ellipse(bgr, center, (rx, ry), -ang_deg, 0, 360, skin_col, -1, cv2.LINE_AA)

    if hand_pose == "point":
        fx, fy = _pt_from(px_c, py_c, 16 * scale, ang_deg)
        _tapered_limb(bgr, al, (px_c, py_c), (fx, fy), 4.0 * scale, 2.5 * scale, skin_col, ink_col, ink_w * 0.72, cel_shadow=False)
    elif hand_pose in ("wave", "open", "palm_up"):
        for off_a, flen in ((-28, 11.5), (-8, 14.0), (14, 13.0)):
            fx, fy = _pt_from(px_c, py_c, flen * scale, ang_deg + off_a)
            _tapered_limb(bgr, al, (px_c, py_c), (fx, fy), 3.1 * scale, 2.0 * scale, skin_col, ink_col, ink_w * 0.65, cel_shadow=False)
    elif not is_far:
        # Subtle thumb accent for sleek silhouette
        tx, ty = _pt_from(wx, wy, 9.0 * scale, ang_deg - 42)
        _tapered_limb(bgr, al, (wx, wy), (tx, ty), 3.2 * scale, 2.4 * scale, skin_col, ink_col, ink_w * 0.6, cel_shadow=False)


def _draw_torso(bgr, al, pelvis, shoulders_mid, sh_w, hip_w, torso_deg, outfit, pal, scale, ink_w, back_view=False, yaw=0.0):
    """Draw tailored jacket/hoodie/tee with curved waist, lapels, pocket welts & cel-shading."""
    px, py = float(pelvis[0]), float(pelvis[1])
    nx, ny = float(shoulders_mid[0]), float(shoulders_mid[1])
    tr = math.radians(torso_deg)
    ux, uy = math.cos(tr), -math.sin(tr)
    sh_c = tuple(int(v) for v in pal["shirt"])
    jk_c = tuple(int(v) for v in pal["jacket"])
    ink_c = tuple(int(v) for v in pal["ink"])
    iw = max(2, int(round(ink_w)))

    mid_x, mid_y = 0.45 * nx + 0.55 * px, 0.45 * ny + 0.55 * py
    waist_w = 0.42 * sh_w + 0.58 * hip_w * 0.90
    top_w = sh_w * 0.96
    hem_w = hip_w * 1.06
    collar_drop = 10.0 * scale

    pts = np.array([
        [nx - ux * (top_w * 0.55), ny - uy * (top_w * 0.55) + collar_drop * 0.2],
        [nx + ux * (top_w * 0.55), ny + uy * (top_w * 0.55) + collar_drop * 0.2],
        [nx + ux * top_w, ny + uy * top_w + collar_drop],
        [mid_x + ux * waist_w, mid_y + uy * waist_w],
        [px + ux * hem_w, py + uy * hem_w + 6 * scale],
        [px, py + 8 * scale],
        [px - ux * hem_w, py - uy * hem_w + 6 * scale],
        [mid_x - ux * waist_w, mid_y - uy * waist_w],
        [nx - ux * top_w, ny - uy * top_w + collar_drop],
    ], dtype=np.int32)
    cv2.fillPoly(bgr, [pts], jk_c, cv2.LINE_AA)
    cv2.fillPoly(al, [pts], 255, cv2.LINE_AA)

    # 1-step cel shading along trailing side of torso
    sh_side = -1.0 if yaw >= 0 else 1.0
    cel_poly = np.array([
        [nx + sh_side * ux * (top_w * 0.48), ny + sh_side * uy * (top_w * 0.48) + collar_drop * 0.6],
        [nx + sh_side * ux * top_w, ny + sh_side * uy * top_w + collar_drop],
        [mid_x + sh_side * ux * waist_w, mid_y + sh_side * uy * waist_w],
        [px + sh_side * ux * hem_w, py + sh_side * uy * hem_w + 6 * scale],
        [px + sh_side * ux * (hem_w * 0.42), py + sh_side * uy * (hem_w * 0.42) + 6 * scale],
        [mid_x + sh_side * ux * (waist_w * 0.40), mid_y + sh_side * uy * (waist_w * 0.40)],
    ], dtype=np.int32)
    cv2.fillPoly(bgr, [cel_poly], _shade(jk_c, 0.80), cv2.LINE_AA)

    if not back_view:
        fcx_off = yaw * top_w * 0.26
        in_t = top_w * 0.44
        in_b = hem_w * 0.28
        if outfit == "blazer_tee":
            # Crisp inner shirt V + sharp jacket lapels + breast pocket line
            vx_m, vy_m = px + fcx_off * 0.5, 0.34 * ny + 0.66 * py
            inner = np.array([
                [nx + fcx_off - ux * in_t, ny + collar_drop * 0.4],
                [nx + fcx_off + ux * in_t, ny + collar_drop * 0.4],
                [vx_m + ux * (in_b * 0.35), vy_m],
                [vx_m - ux * (in_b * 0.35), vy_m],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [inner], sh_c, cv2.LINE_AA)
            cv2.polylines(bgr, [inner], True, ink_c, max(1, int(iw * 0.8)), cv2.LINE_AA)
            # Jacket lapels & center placket
            lap_col = _tint(jk_c, 16)
            for ls in (-1.0, 1.0):
                lp = np.array([
                    [nx + fcx_off + ls * ux * in_t, ny + collar_drop * 0.4],
                    [nx + fcx_off + ls * ux * (in_t * 1.48), ny + collar_drop * 2.2],
                    [vx_m + ls * ux * (in_b * 0.45), vy_m],
                ], dtype=np.int32)
                cv2.fillPoly(bgr, [lp], lap_col, cv2.LINE_AA)
                cv2.polylines(bgr, [lp], True, ink_c, max(1, int(iw * 0.7)), cv2.LINE_AA)
            cv2.line(bgr, (int(vx_m), int(vy_m)), (int(px + fcx_off * 0.5), int(py + 6 * scale)), ink_c, max(1, int(iw * 0.8)), cv2.LINE_AA)
            # Pocket accent
            pk0 = (int(nx + fcx_off + ux * top_w * 0.34), int(0.42 * ny + 0.58 * py))
            pk1 = (int(nx + fcx_off + ux * top_w * 0.68), int(0.42 * ny + 0.58 * py))
            cv2.line(bgr, pk0, pk1, ink_c, max(1, int(iw * 0.8)), cv2.LINE_AA)
        elif outfit == "hoodie_jacket":
            # Inner white tee, open bomber zipper track, hood collar rim & drawstrings
            inner = np.array([
                [nx + fcx_off - ux * (in_t * 0.75), ny + collar_drop * 0.4],
                [nx + fcx_off + ux * (in_t * 0.75), ny + collar_drop * 0.4],
                [px + fcx_off * 0.5 + ux * (in_b * 0.55), py + 6 * scale],
                [px + fcx_off * 0.5 - ux * (in_b * 0.55), py + 6 * scale],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [inner], sh_c, cv2.LINE_AA)
            cv2.polylines(bgr, [inner], True, ink_c, max(1, int(iw * 0.8)), cv2.LINE_AA)
            # Raised hoodie collar behind neck
            cv2.ellipse(bgr, (int(nx + fcx_off * 0.4), int(ny + collar_drop * 0.5)), (int(top_w * 0.52), int(14 * scale)), -torso_deg, 175, 365, _shade(jk_c, 0.85), max(3, int(7 * scale)), cv2.LINE_AA)
            # Drawstrings
            for ds in (-1.0, 1.0):
                d0 = (int(nx + fcx_off + ds * 11 * scale), int(ny + collar_drop * 0.9))
                d1 = (int(nx + fcx_off + ds * 13 * scale), int(ny + collar_drop * 3.8))
                cv2.line(bgr, d0, d1, (240, 240, 245), max(2, int(2.6 * scale)), cv2.LINE_AA)
        elif outfit == "kurta_vest":
            # Crisp kurta placket + Nehru vest collar + pocket square accent
            inner = np.array([
                [nx + fcx_off - ux * (in_t * 0.65), ny + collar_drop * 0.3],
                [nx + fcx_off + ux * (in_t * 0.65), ny + collar_drop * 0.3],
                [px + fcx_off * 0.5 + ux * (in_b * 0.45), py + 6 * scale],
                [px + fcx_off * 0.5 - ux * (in_b * 0.45), py + 6 * scale],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [inner], sh_c, cv2.LINE_AA)
            cv2.polylines(bgr, [inner], True, ink_c, max(1, int(iw * 0.8)), cv2.LINE_AA)
            for bt_f in (0.28, 0.48, 0.68):
                bx = int(nx + fcx_off * (1.0 - bt_f * 0.4))
                by = int(ny + (py - ny) * bt_f)
                cv2.circle(bgr, (bx, by), max(2, int(2.6 * scale)), ink_c, -1, cv2.LINE_AA)
            pk = np.array([
                [nx + fcx_off + ux * top_w * 0.36, 0.36 * ny + 0.64 * py],
                [nx + fcx_off + ux * top_w * 0.60, 0.36 * ny + 0.64 * py],
                [nx + fcx_off + ux * top_w * 0.48, 0.28 * ny + 0.72 * py],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [pk], (238, 226, 200), cv2.LINE_AA)
        elif outfit == "doctor_coat":
            # Teal V-neck scrubs + open white doctor coat lapels + stethoscope curve
            vx_m, vy_m = px + fcx_off * 0.5, 0.38 * ny + 0.62 * py
            inner = np.array([
                [nx + fcx_off - ux * in_t, ny + collar_drop * 0.3],
                [nx + fcx_off + ux * in_t, ny + collar_drop * 0.3],
                [px + fcx_off * 0.5 + ux * (in_b * 0.65), py + 6 * scale],
                [px + fcx_off * 0.5 - ux * (in_b * 0.65), py + 6 * scale],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [inner], sh_c, cv2.LINE_AA)
            cv2.polylines(bgr, [inner], True, ink_c, max(1, int(iw * 0.75)), cv2.LINE_AA)
            # Stethoscope around neck
            cv2.ellipse(bgr, (int(nx + fcx_off * 0.6), int(ny + collar_drop * 2.2)), (int(top_w * 0.42), int(26 * scale)), -torso_deg, 15, 165, (64, 68, 76), max(2, int(3.8 * scale)), cv2.LINE_AA)
            cv2.circle(bgr, (int(nx + fcx_off + ux * top_w * 0.36), int(0.46 * ny + 0.54 * py)), max(4, int(6.5 * scale)), (180, 186, 196), -1, cv2.LINE_AA)
            cv2.circle(bgr, (int(nx + fcx_off + ux * top_w * 0.36), int(0.46 * ny + 0.54 * py)), max(4, int(6.5 * scale)), ink_c, max(1, int(1.6 * scale)), cv2.LINE_AA)
        elif outfit == "uniform_khaki":
            # Khaki officer shirt + shoulder epaulets + two chest flap pockets + badge
            for ls in (-1.0, 1.0):
                ep0 = (int(nx + ls * ux * top_w * 0.52), int(ny + collar_drop * 0.4))
                ep1 = (int(nx + ls * ux * top_w * 0.92), int(ny + collar_drop * 0.9))
                cv2.line(bgr, ep0, ep1, _shade(jk_c, 0.72), max(4, int(7 * scale)), cv2.LINE_AA)
                px_c = int(nx + fcx_off + ls * ux * top_w * 0.46)
                py_c = int(0.38 * ny + 0.62 * py)
                pw, ph = max(6, int(13 * scale)), max(6, int(14 * scale))
                cv2.rectangle(bgr, (px_c - pw, py_c - ph), (px_c + pw, py_c + ph), _shade(jk_c, 0.88), -1)
                cv2.rectangle(bgr, (px_c - pw, py_c - ph), (px_c + pw, py_c + ph), ink_c, max(1, int(1.6 * scale)))
            cv2.line(bgr, (int(nx + fcx_off * 0.5), int(ny + collar_drop)), (int(px + fcx_off * 0.5), int(py + 6 * scale)), ink_c, max(1, int(iw * 0.7)), cv2.LINE_AA)
            # Sam Browne belt + gold buckle
            cv2.line(bgr, (int(px - ux * hem_w), int(py - 4 * scale)), (int(px + ux * hem_w), int(py - 4 * scale)), (34, 28, 26), max(4, int(8 * scale)), cv2.LINE_AA)
            cv2.rectangle(bgr, (int(px + fcx_off * 0.4 - 6 * scale), int(py - 8 * scale)), (int(px + fcx_off * 0.4 + 6 * scale), int(py + 1 * scale)), (82, 198, 244), -1)
        elif outfit == "saree_shawl":
            # Inner blouse + diagonal silk pallu/shawl sash with gold border
            sash = np.array([
                [nx - ux * top_w * 0.88, ny + collar_drop * 0.5],
                [nx - ux * top_w * 0.25, ny + collar_drop * 0.4],
                [px + ux * hem_w * 0.92, py + 6 * scale],
                [px + ux * hem_w * 0.28, py + 6 * scale],
            ], dtype=np.int32)
            cv2.fillPoly(bgr, [sash], sh_c, cv2.LINE_AA)
            cv2.polylines(bgr, [sash], True, (82, 194, 242), max(2, int(3.0 * scale)), cv2.LINE_AA)
            cv2.polylines(bgr, [sash], True, ink_c, max(1, int(iw * 0.7)), cv2.LINE_AA)
        elif outfit == "tee_backpack":
            # Crewneck tee + twin backpack straps
            cv2.ellipse(bgr, (int(nx + fcx_off * 0.5), int(ny + collar_drop * 0.3)), (int(top_w * 0.38), int(11 * scale)), -torso_deg, 10, 170, ink_c, max(1, int(iw * 0.85)), cv2.LINE_AA)
            for ls in (-1.0, 1.0):
                st_x = int(nx + fcx_off * 0.4 + ls * ux * top_w * 0.55)
                sb_x = int(px + fcx_off * 0.4 + ls * ux * hem_w * 0.62)
                cv2.line(bgr, (st_x, int(ny + collar_drop * 0.5)), (sb_x, int(py + 2 * scale)), (38, 42, 48), max(4, int(7.5 * scale)), cv2.LINE_AA)
                cv2.line(bgr, (st_x, int(ny + collar_drop * 0.5)), (sb_x, int(py + 2 * scale)), ink_c, max(1, int(1.6 * scale)), cv2.LINE_AA)
        else:
            # Minimal tee: neck collar arc + clean hem welt
            cv2.ellipse(bgr, (int(nx + fcx_off * 0.5), int(ny + collar_drop * 0.3)), (int(top_w * 0.38), int(11 * scale)), -torso_deg, 10, 170, ink_c, max(1, int(iw * 0.85)), cv2.LINE_AA)
            cv2.line(bgr, (int(px - ux * hem_w * 0.88), int(py - uy * hem_w * 0.88)), (int(px + ux * hem_w * 0.88), int(py + uy * hem_w * 0.88)), _shade(jk_c, 0.78), max(1, int(iw * 0.8)), cv2.LINE_AA)
    else:
        cv2.line(bgr, (int(nx), int(ny + 8 * scale)), (int(px), int(py + 2 * scale)), _shade(jk_c, 0.70), max(1, iw), cv2.LINE_AA)

    cv2.polylines(bgr, [pts], True, ink_c, iw, cv2.LINE_AA)
    cv2.polylines(al, [pts], True, 255, iw, cv2.LINE_AA)


def _draw_head_and_face(bgr, al, char_spec, neck, pose, expr, mouth_h, mouth_dh, blink_m, look_x, scale, mouth_w=0.0):
    pal = char_spec["palette"]
    props = char_spec["proportions"]
    hair_style = char_spec.get("hair_style", "short_fade")
    style = char_spec.get("style", "human")
    yaw = _clamp(pose["yaw"], -1.0, 1.0)
    back_view = pose.get("back_view", 0.0) > 0.5
    sleep_closed = pose.get("sleep_mode", 0.0) >= 0.85
    profile = abs(yaw) >= 0.75 and not back_view
    dir_s = 1.0 if yaw >= 0 else -1.0

    hdeg = pose["head_deg"] + pose["torso_deg"] * 0.4
    hr = math.radians(hdeg)

    hrx = int(round(props["head_ry" if profile else "head_rx"] * (0.94 if profile else 1.0) * scale))
    hry = int(round(props["head_ry"] * scale))
    iw = max(2, int(round(3.0 * scale)))
    skin = tuple(int(v) for v in pal["skin"])
    skin_sh = tuple(int(v) for v in pal["skin_shadow"])
    hair = tuple(int(v) for v in pal["hair"])
    ink = tuple(int(v) for v in pal["ink"])

    hx, hy = _pt_from(neck[0], neck[1], -(hry * 0.94), hdeg)
    _tapered_limb(bgr, al, (neck[0], neck[1] + 6 * scale), (hx, hy + hry * 0.35), 14.0 * scale, 12.0 * scale, skin_sh, ink, iw * 0.85, cel_shadow=False)

    hlag = pose.get("hair_lag", 0.0)
    # Back cascading hair (`wavy_long`), ponytail (`high_ponytail`), or silver bun (`silver_bun`)
    if hair_style == "wavy_long":
        bhx = int(round(hx - yaw * hrx * 0.28 + hlag * 1.4 * scale))
        bhy = int(round(hy + hry * 0.34))
        cv2.ellipse(bgr, (bhx, bhy), (int(hrx * 1.24) + iw, int(hry * 1.38) + iw), -hdeg + hlag * 0.5, 0, 360, ink, -1, cv2.LINE_AA)
        cv2.ellipse(al, (bhx, bhy), (int(hrx * 1.24) + iw, int(hry * 1.38) + iw), -hdeg + hlag * 0.5, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (bhx, bhy), (int(hrx * 1.24), int(hry * 1.38)), -hdeg + hlag * 0.5, 0, 360, hair, -1, cv2.LINE_AA)
        # Hair luster shine crescent
        cv2.ellipse(bgr, (bhx - int(hrx * 0.15), bhy - int(hry * 0.38)), (int(hrx * 0.62), int(hry * 0.26)), -hdeg, 200, 320, _tint(hair, 32), max(2, int(4.5 * scale)), cv2.LINE_AA)
    elif hair_style == "high_ponytail":
        tail_x = int(round(hx - dir_s * hrx * (0.95 if abs(yaw) > 0.2 else 0.78) + hlag * 1.8 * scale))
        tail_y = int(round(hy - hry * 0.10))
        cv2.ellipse(bgr, (tail_x, tail_y), (int(hrx * 0.42) + iw, int(hry * 0.82) + iw), -hdeg + dir_s * 16 + hlag * 0.8, 0, 360, ink, -1, cv2.LINE_AA)
        cv2.ellipse(al, (tail_x, tail_y), (int(hrx * 0.42) + iw, int(hry * 0.82) + iw), -hdeg + dir_s * 16 + hlag * 0.8, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (tail_x, tail_y), (int(hrx * 0.42), int(hry * 0.82)), -hdeg + dir_s * 16 + hlag * 0.8, 0, 360, hair, -1, cv2.LINE_AA)
    elif hair_style == "silver_bun":
        bun_x = int(round(hx - yaw * hrx * 0.72))
        bun_y = int(round(hy - hry * 0.76))
        br = max(8, int(round(19 * scale)))
        cv2.circle(bgr, (bun_x, bun_y), br + iw, ink, -1, cv2.LINE_AA)
        cv2.circle(al, (bun_x, bun_y), br + iw, 255, -1, cv2.LINE_AA)
        cv2.circle(bgr, (bun_x, bun_y), br, hair, -1, cv2.LINE_AA)

    # Ears with inner shell curve
    for esign in (-1, 1):
        if not back_view and esign * yaw > 0.38:
            continue
        if profile and esign * yaw > 0.0:
            continue
        ex = int(round(hx + esign * (hrx * (0.96 if not profile else 0.22) - abs(yaw) * hrx * 0.14)))
        ey = int(round(hy + hry * 0.08))
        erx, ery = max(4, int(round(9.5 * scale))), max(5, int(round(13.5 * scale)))
        cv2.ellipse(bgr, (ex, ey), (erx + iw, ery + iw), 0, 0, 360, ink, -1, cv2.LINE_AA)
        cv2.ellipse(al, (ex, ey), (erx + iw, ery + iw), 0, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (ex, ey), (erx, ery), 0, 0, 360, skin, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (ex, ey), (max(2, int(erx * 0.5)), max(2, int(ery * 0.5))), 0, -40, 140, skin_sh, max(1, int(1.8 * scale)), cv2.LINE_AA)
        if char_spec.get("earrings"):
            cv2.circle(bgr, (ex, ey + int(ery * 0.95)), max(3, int(5.0 * scale)), (95, 205, 245), max(1, int(2.0 * scale)), cv2.LINE_AA)

    # Sculpted jawline + upper head silhouette
    cd, sd = math.cos(-hr), math.sin(-hr)
    def h_rot(dx, dy):
        return hx + dx * cd - dy * sd, hy + dx * sd + dy * cd

    # Profile nose protrusion cleanly joined into head ink
    if profile and style != "toon":
        nx0, ny0 = h_rot(dir_s * hrx * 0.86, -hry * 0.08)
        nx1, ny1 = h_rot(dir_s * hrx * 1.24, hry * 0.10)
        nx2, ny2 = h_rot(dir_s * hrx * 0.85, hry * 0.22)
        n_pts = np.array([[nx0, ny0], [nx1, ny1], [nx2, ny2]], dtype=np.int32)
        cv2.fillPoly(bgr, [n_pts], skin, cv2.LINE_AA)
        cv2.fillPoly(al, [n_pts], 255, cv2.LINE_AA)
        cv2.polylines(bgr, [n_pts], False, ink, iw, cv2.LINE_AA)
        cv2.polylines(al, [n_pts], False, 255, iw, cv2.LINE_AA)

    hcenter = (int(round(hx)), int(round(hy)))
    cv2.ellipse(bgr, hcenter, (hrx + iw, hry + iw), -hdeg, 0, 360, ink, -1, cv2.LINE_AA)
    cv2.ellipse(al, hcenter, (hrx + iw, hry + iw), -hdeg, 0, 360, 255, -1, cv2.LINE_AA)
    cv2.ellipse(bgr, hcenter, (hrx, hry), -hdeg, 0, 360, hair if back_view else skin, -1, cv2.LINE_AA)

    if back_view:
        # Clean contoured nape neck fade & back hair shine curve
        cv2.ellipse(bgr, (int(round(hx)), int(round(hy + hry * 0.72))), (int(hrx * 0.42), int(hry * 0.22)), -hdeg, 15, 165, skin_sh, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(round(hx)), int(round(hy - hry * 0.24))), (int(hrx * 0.62), int(hry * 0.24)), -hdeg, 200, 340, _tint(hair, 28), max(2, int(4 * scale)), cv2.LINE_AA)
        return

    # Soft cheek/jaw cel shadow crescent
    sh_cx, sh_cy = h_rot(-dir_s * hrx * 0.22 if abs(yaw) > 0.15 else 0.0, hry * 0.16)
    if style != "toon" and not char_spec.get("beard"):
        cv2.ellipse(bgr, (int(round(hx)), int(round(hy))), (hrx - 1, hry - 1), -hdeg, 32, 148, skin_sh, max(2, int(5 * scale)), cv2.LINE_AA)

    fcx = hx + yaw * hrx * (0.54 if profile else 0.42)
    fcy = hy + hry * 0.04

    def rot_pt(dx, dy):
        return fcx + dx * cd - dy * sd, fcy + dx * sd + dy * cd

    # Beard fade
    if char_spec.get("beard"):
        bx, by = rot_pt(0, hry * 0.36)
        cv2.ellipse(bgr, (int(bx), int(by)), (int(hrx * (0.52 if profile else 0.76)), int(hry * 0.43)), -hdeg, 12, 168, skin_sh, -1, cv2.LINE_AA)

    # Expressive Pro Cartoon Eyes + Iris + Cornea Catchlight + Lashes
    ex = expr or "deadpan"
    eye_gap = 0.0 if profile else hrx * 0.35 * (1.0 - 0.30 * abs(yaw))
    eye_rx = max(4, int(round((9.0 if style == "toon" else 11.5) * scale)))
    ey_open = 1.26 if ex == "shocked" else (0.15 if ex == "laughing" else 1.0)
    has_lashes = bool(char_spec.get("earrings"))

    sides = (0,) if profile else (-1, 1)
    for idx_e, sgn in enumerate(sides):
        if not profile and sgn * yaw < -0.78:
            continue
        px, py = rot_pt(sgn * eye_gap + (dir_s * hrx * 0.06 if profile else 0.0), -hry * 0.12)
        pe = (int(round(px)), int(round(py)))
        is_wink = (ex == "wink" and idx_e == 1)
        if sleep_closed or blink_m > 0.55 or is_wink or ex == "laughing":
            r_lid = max(4, int(eye_rx * 0.92))
            ang0, ang1 = (195, 345) if ex == "laughing" else (15, 165)
            cv2.ellipse(bgr, pe, (r_lid, max(3, int(r_lid * 0.44))), -hdeg, ang0, ang1, ink, max(2, int(3.2 * scale)), cv2.LINE_AA)
        else:
            ey_h = max(3, int(round(eye_rx * (0.94 if style == "toon" else 0.88) * ey_open * (1.0 - 0.76 * blink_m))))
            if style != "toon":
                cv2.ellipse(bgr, pe, (eye_rx, ey_h), -hdeg, 0, 360, (252, 252, 254), -1, cv2.LINE_AA)
                cv2.ellipse(bgr, pe, (eye_rx, ey_h), -hdeg, 0, 360, ink, max(1, int(2.0 * scale)), cv2.LINE_AA)
                # Expressive dark upper eyelid crease
                cv2.ellipse(bgr, pe, (eye_rx + 1, ey_h + 1), -hdeg, 192, 348, ink, max(2, int((4.2 if has_lashes else 3.0) * scale)), cv2.LINE_AA)
            # Iris + Pupil + Crisp Catchlight Glint
            pup_r = max(2, int(round(eye_rx * (0.36 if ex == "shocked" else 0.50))))
            ppx = int(round(px + (_clamp(look_x, -1.0, 1.0) * 0.34 + (dir_s * 0.20 if profile else 0.0)) * eye_rx))
            ppy = int(round(py))
            if style != "toon":
                cv2.circle(bgr, (ppx, ppy), max(2, int(pup_r * 1.18)), (54, 42, 34), -1, cv2.LINE_AA)
            cv2.circle(bgr, (ppx, ppy), pup_r, ink, -1, cv2.LINE_AA)
            cv2.circle(bgr, (ppx - max(1, int(pup_r * 0.36)), ppy - max(1, int(pup_r * 0.36))), max(1, int(round(pup_r * 0.34))), (255, 255, 255), -1, cv2.LINE_AA)

        # Tapered sculpted eyebrow
        by_off = -hry * (0.43 if ex == "shocked" else (0.28 if ex == "angry" else 0.35))
        btilt = (15.0 * (dir_s if profile else sgn) if ex == "angry" else (-10.0 * (dir_s if profile else sgn) if ex == "sad" else (-5.0 if (ex == "smirk" and idx_e == 1) else 0.0)))
        b0 = rot_pt(sgn * eye_gap - eye_rx * 0.95, by_off - btilt * 0.4 * scale)
        b1 = rot_pt(sgn * eye_gap + eye_rx * 0.95, by_off + btilt * 0.4 * scale)
        cv2.line(bgr, (int(b0[0]), int(b0[1])), (int(b1[0]), int(b1[1])), ink, max(2, int((3.8 if style != "toon" else 3.2) * scale)), cv2.LINE_AA)

    # Stylized L-bridge nose (front/3-4)
    if not profile and style != "toon":
        n0 = rot_pt(yaw * 3 * scale, -hry * 0.02)
        n1 = rot_pt(yaw * 10 * scale, hry * 0.16)
        n2 = rot_pt(yaw * 5 * scale, hry * 0.19)
        cv2.polylines(bgr, [np.array([n0, n1, n2], dtype=np.int32)], False, ink, max(1, int(2.3 * scale)), cv2.LINE_AA)

    # Glasses (`round`, `rect`, `cat_eye`)
    gl_kind = char_spec.get("glasses")
    if gl_kind:
        gl_r = max(7, int(round(14.8 * scale)))
        gl_w = max(1, int(round(1.9 * scale)))
        gl_col = (44, 42, 48)
        g_pts = []
        for sgn in sides:
            if not profile and sgn * yaw < -0.78:
                continue
            gx_p, gy_p = rot_pt(sgn * eye_gap + (dir_s * hrx * 0.06 if profile else 0.0), -hry * 0.12)
            gp = (int(round(gx_p)), int(round(gy_p)))
            g_pts.append(gp)
            if gl_kind == "rect":
                cv2.rectangle(bgr, (gp[0] - gl_r, gp[1] - int(gl_r * 0.74)), (gp[0] + gl_r, gp[1] + int(gl_r * 0.74)), gl_col, gl_w, cv2.LINE_AA)
            elif gl_kind == "cat_eye":
                cv2.ellipse(bgr, gp, (int(gl_r * 1.05), int(gl_r * 0.72)), -hdeg - sgn * 8, 0, 360, (62, 32, 92), gl_w, cv2.LINE_AA)
            else:
                cv2.circle(bgr, gp, gl_r, gl_col, gl_w, cv2.LINE_AA)
        if len(g_pts) == 2:
            cv2.line(bgr, (g_pts[0][0] + int(gl_r * 0.8), g_pts[0][1]), (g_pts[1][0] - int(gl_r * 0.8), g_pts[1][1]), gl_col, gl_w, cv2.LINE_AA)

    # Mustache (`mustache`: True)
    if char_spec.get("mustache"):
        ms_l = rot_pt(-hrx * 0.34, hry * 0.29)
        ms_c = rot_pt(0, hry * 0.24)
        ms_r = rot_pt(hrx * 0.34, hry * 0.29)
        ms_poly = np.array([
            ms_l,
            rot_pt(-hrx * 0.14, hry * 0.21),
            ms_c,
            rot_pt(hrx * 0.14, hry * 0.21),
            ms_r,
            rot_pt(hrx * 0.18, hry * 0.32),
            rot_pt(0, hry * 0.28),
            rot_pt(-hrx * 0.18, hry * 0.32),
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [ms_poly], hair, cv2.LINE_AA)
        cv2.polylines(bgr, [ms_poly], True, ink, max(1, int(1.6 * scale)), cv2.LINE_AA)

    # 4-shape Viseme Mouth with Teeth + Tongue
    mcx, mcy = rot_pt(dir_s * hrx * 0.08 if profile else 0.0, hry * 0.44)
    mw = hrx * (0.28 if profile else 0.42 * (1.0 - 0.25 * abs(yaw)))
    if sleep_closed:
        mouth_h = 0.0
    if ex == "laughing" and mouth_h < 0.2:
        mouth_h = 0.65
    if mouth_h < 0.08:
        curve = -6.5 * scale if ex in ("smirk", "laughing", "wink") else (5.5 * scale if ex == "sad" else 0.0)
        p_l = rot_pt(-mw, hry * 0.44 + curve * 0.3)
        p_m = rot_pt(0, hry * 0.44 - curve * 0.4)
        p_r = rot_pt(mw, hry * 0.44 + curve * 0.3)
        cv2.polylines(bgr, [np.array([p_l, p_m, p_r], dtype=np.int32)], False, ink, max(2, int(3.1 * scale)), cv2.LINE_AA)
    else:
        is_oh = (mouth_w < -0.18) or ((0.14 <= mouth_h < 0.42) and (mouth_dh < 0.05) and mouth_w <= 0.12)
        is_wide = (mouth_w > 0.22) and not is_oh
        w_mult = 0.50 if is_oh else (1.12 if is_wide else 0.96)
        h_mult = 15.5 if is_wide else 18.0
        rx_m = max(4, int(round(mw * w_mult)))
        ry_m = max(4, int(round(mouth_h * h_mult * scale)))
        m_pos = (int(round(mcx)), int(round(mcy + ry_m * 0.22)))
        cv2.ellipse(bgr, m_pos, (rx_m, ry_m), -hdeg, 0, 360, (34, 24, 72), -1, cv2.LINE_AA)
        if not is_oh and ry_m > 6 * scale:
            # Upper teeth arc + lower coral tongue
            cv2.ellipse(bgr, (int(round(mcx)), int(round(mcy - ry_m * 0.08))), (int(rx_m * 0.78), max(2, int(ry_m * 0.34))), -hdeg, 0, 180, (248, 248, 250), -1, cv2.LINE_AA)
            cv2.ellipse(bgr, (int(round(mcx)), int(round(mcy + ry_m * 0.62))), (int(rx_m * 0.56), max(2, int(ry_m * 0.36))), -hdeg, 180, 360, (108, 108, 224), -1, cv2.LINE_AA)
        cv2.ellipse(bgr, m_pos, (rx_m, ry_m), -hdeg, 0, 360, ink, max(2, int(2.6 * scale)), cv2.LINE_AA)

    # Top Hair Crown + Glossy Highlight
    top_x, top_y = _pt_from(hx, hy, -(hry * 0.62), hdeg + hlag * 0.35)
    # Smooth skull-hugging back/side hair arc in 3/4 & side views (zero skin gaps!)
    if hair_style in ("short_fade", "spiky_quiff") and abs(yaw) > 0.20:
        back_side = -dir_s
        a0, a1 = (175, 295) if dir_s > 0 else (-115, 5)
        arc = []
        for deg in range(a0, a1 + 1, 10):
            r = math.radians(deg)
            arc.append(h_rot(math.cos(r) * (hrx * 1.03), math.sin(r) * (hry * 1.03)))
        arc.append(h_rot(back_side * hrx * 0.36, -hry * 0.32))
        arc.append(h_rot(back_side * hrx * 0.68, hry * 0.10))
        hc_pts = np.array(arc, dtype=np.int32)
        cv2.fillPoly(bgr, [hc_pts], hair, cv2.LINE_AA)
        cv2.fillPoly(al, [hc_pts], 255, cv2.LINE_AA)
    if hair_style == "short_fade":
        # Sculpted modern fade wave
        w_pts = np.array([
            [top_x - hrx * 0.96, top_y + hry * 0.24],
            [top_x - hrx * 0.85, top_y - hry * 0.24],
            [top_x - hrx * 0.20 + hlag * scale, top_y - hry * 0.58],
            [top_x + hrx * 0.64 + hlag * scale, top_y - hry * 0.42],
            [top_x + hrx * 0.96, top_y + hry * 0.16],
            [top_x + hrx * 0.35, top_y + hry * 0.04],
            [top_x - hrx * 0.55, top_y + hry * 0.08],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [w_pts], hair, cv2.LINE_AA)
        cv2.fillPoly(al, [w_pts], 255, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y - hry * 0.22)), (int(hrx * 0.55), int(hry * 0.14)), -hdeg, 200, 340, _tint(hair, 32), max(2, int(3.0 * scale)), cv2.LINE_AA)
        cv2.polylines(bgr, [w_pts], True, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
    elif hair_style == "wavy_long":
        cv2.ellipse(bgr, (int(top_x), int(top_y)), (int(hrx * 1.07), int(hry * 0.52)), -hdeg, 175, 365, hair, -1, cv2.LINE_AA)
        cv2.ellipse(al, (int(top_x), int(top_y)), (int(hrx * 1.07), int(hry * 0.52)), -hdeg, 175, 365, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y - hry * 0.15)), (int(hrx * 0.62), int(hry * 0.16)), -hdeg, 200, 340, _tint(hair, 36), max(2, int(3.2 * scale)), cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y)), (int(hrx * 1.07), int(hry * 0.52)), -hdeg, 175, 365, ink, max(2, int(2.6 * scale)), cv2.LINE_AA)
    elif hair_style == "spiky_quiff":
        c_pts = np.array([
            [top_x - hrx * 0.96, top_y + hry * 0.18],
            [top_x - hrx * 0.55 + hlag * scale, top_y - hry * 0.62],
            [top_x - hrx * 0.05 + hlag * 1.3 * scale, top_y - hry * 0.88],
            [top_x + hrx * 0.48 + hlag * 1.2 * scale, top_y - hry * 0.66],
            [top_x + hrx * 0.96, top_y + hry * 0.18],
            [top_x + hrx * 0.42, top_y - hry * 0.04],
            [top_x - hrx * 0.38, top_y - hry * 0.02],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [c_pts], hair, cv2.LINE_AA)
        cv2.fillPoly(al, [c_pts], 255, cv2.LINE_AA)
        cv2.polylines(bgr, [c_pts], True, ink, max(2, int(2.6 * scale)), cv2.LINE_AA)
    elif hair_style == "bald_tuft":
        p0 = (int(top_x), int(top_y - hry * 0.18))
        cv2.line(bgr, p0, (int(top_x - 8 * scale + hlag * scale), int(top_y - hry * 0.48)), ink, max(2, int(2.8 * scale)), cv2.LINE_AA)
        cv2.line(bgr, p0, (int(top_x + 9 * scale + hlag * scale), int(top_y - hry * 0.44)), ink, max(2, int(2.8 * scale)), cv2.LINE_AA)
    elif hair_style in ("side_part_salt", "silver_bun"):
        cv2.ellipse(bgr, (int(top_x), int(top_y + hry * 0.04)), (int(hrx * 1.03), int(hry * 0.46)), -hdeg, 175, 365, hair, -1, cv2.LINE_AA)
        cv2.ellipse(al, (int(top_x), int(top_y + hry * 0.04)), (int(hrx * 1.03), int(hry * 0.46)), -hdeg, 175, 365, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y + hry * 0.04)), (int(hrx * 1.03), int(hry * 0.46)), -hdeg, 175, 365, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
    elif hair_style == "high_ponytail":
        cv2.ellipse(bgr, (int(top_x), int(top_y + hry * 0.04)), (int(hrx * 1.05), int(hry * 0.50)), -hdeg, 175, 365, hair, -1, cv2.LINE_AA)
        cv2.ellipse(al, (int(top_x), int(top_y + hry * 0.04)), (int(hrx * 1.05), int(hry * 0.50)), -hdeg, 175, 365, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y + hry * 0.04)), (int(hrx * 1.05), int(hry * 0.50)), -hdeg, 175, 365, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
    elif hair_style == "curly_crop":
        for ck in (-0.65, -0.32, 0.0, 0.34, 0.66):
            cx_c = int(round(top_x + ck * hrx * 0.92 + hlag * 0.5 * scale))
            cy_c = int(round(top_y - (1.0 - abs(ck) * 0.45) * hry * 0.22))
            cr = max(6, int(round(16 * scale)))
            cv2.circle(bgr, (cx_c, cy_c), cr + 2, ink, -1, cv2.LINE_AA)
            cv2.circle(al, (cx_c, cy_c), cr + 2, 255, -1, cv2.LINE_AA)
            cv2.circle(bgr, (cx_c, cy_c), cr, hair, -1, cv2.LINE_AA)
    elif hair_style == "cop_cap":
        # Khaki peaked police cap + shiny dark visor + gold crest
        cap_poly = np.array([
            [top_x - hrx * 1.12, top_y + hry * 0.08],
            [top_x - hrx * 0.95, top_y - hry * 0.52],
            [top_x + hrx * 0.95, top_y - hry * 0.52],
            [top_x + hrx * 1.12, top_y + hry * 0.08],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [cap_poly], (96, 134, 158), cv2.LINE_AA)
        cv2.fillPoly(al, [cap_poly], 255, cv2.LINE_AA)
        cv2.polylines(bgr, [cap_poly], True, ink, max(2, int(2.6 * scale)), cv2.LINE_AA)
        visor = np.array([
            [top_x - hrx * 0.96, top_y + hry * 0.08],
            [top_x + hrx * 1.18 * (dir_s if abs(yaw) > 0.2 else 1.0), top_y + hry * 0.16],
            [top_x + hrx * 0.96, top_y + hry * 0.22],
            [top_x - hrx * 0.96, top_y + hry * 0.18],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [visor], (28, 28, 32), cv2.LINE_AA)
        cv2.fillPoly(al, [visor], 255, cv2.LINE_AA)
        cv2.circle(bgr, (int(top_x + yaw * hrx * 0.35), int(top_y - hry * 0.22)), max(4, int(7 * scale)), (72, 198, 244), -1, cv2.LINE_AA)
    elif hair_style == "cap_backwards":
        # Bright snapback baseball cap worn backwards
        dome = (int(top_x), int(top_y - hry * 0.04))
        cv2.ellipse(bgr, dome, (int(hrx * 1.04), int(hry * 0.50)), -hdeg, 175, 365, (64, 128, 242), -1, cv2.LINE_AA)
        cv2.ellipse(al, dome, (int(hrx * 1.04), int(hry * 0.50)), -hdeg, 175, 365, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, dome, (int(hrx * 1.04), int(hry * 0.50)), -hdeg, 175, 365, ink, max(2, int(2.6 * scale)), cv2.LINE_AA)
        brim_x = int(round(top_x - dir_s * hrx * 1.08))
        cv2.ellipse(bgr, (brim_x, int(top_y + hry * 0.05)), (int(hrx * 0.58), max(4, int(7 * scale))), -hdeg, 0, 360, (44, 96, 196), -1, cv2.LINE_AA)
        cv2.ellipse(al, (brim_x, int(top_y + hry * 0.05)), (int(hrx * 0.58), max(4, int(7 * scale))), -hdeg, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (brim_x, int(top_y + hry * 0.05)), (int(hrx * 0.58), max(4, int(7 * scale))), -hdeg, 0, 360, ink, max(2, int(2.2 * scale)), cv2.LINE_AA)


def render_cinema_actor(char_spec, canvas_w, canvas_h, cx, ground_y, target_h, pose,
                        expr="deadpan", mouth_h=0.0, mouth_dh=0.0, blink_m=0.0, look_x=0.0, dim=1.0,
                        t=0.0, show_chair=True, inside_vehicle=False, mouth_w=0.0, return_roi=False):
    """Render an ultra-crisp 2x supersampled cel-shaded 2D vector actor onto `(canvas_h, canvas_w, 4)`.

    When `return_roi=True`, returns `(actor_f32, x0, y0)` tightly cropped to the visible actor box
    instead of allocating a full-frame canvas.
    """
    SS = 2  # 2x vector oversampling -> silky Lanczos/area anti-aliasing!
    bw = min(canvas_w, max(64, int(round(target_h * 1.55))))
    bh = min(canvas_h, max(64, int(round(target_h * 1.38))))
    box_x0 = int(round(cx - bw * 0.5))
    box_y0 = int(round(ground_y - bh * 0.88))

    # Clamp draw box safely inside canvas
    rw_s, rh_s = bw * SS, bh * SS
    lcx = (cx - box_x0) * SS
    lgy = (ground_y - box_y0) * SS
    lth = target_h * SS

    props = char_spec["proportions"]
    pal = char_spec["palette"]
    total_src_h = (props["head_ry"] * 2 + props["torso_h"] + props["thigh"] + props["shin"])
    scale = (lth / max(1.0, total_src_h)) * float(char_spec.get("height_scale", 1.0))

    bgr = np.zeros((rh_s, rw_s, 3), dtype=np.uint8)
    al = np.zeros((rh_s, rw_s), dtype=np.uint8)

    ink = tuple(int(v) for v in pal["ink"])
    skin = tuple(int(v) for v in pal["skin"])
    jacket = tuple(int(v) for v in pal["jacket"])
    pants = tuple(int(v) for v in pal["pants"])
    shoes = tuple(int(v) for v in pal["shoes"])
    iw = max(2.2, 2.7 * scale)

    yaw = _clamp(pose["yaw"], -1.0, 1.0)
    back_view = pose.get("back_view", 0.0) > 0.5
    sh_foreshort = 0.92 if back_view else max(0.32, math.cos(yaw * 1.15))
    sh_w = props["shoulder_w"] * scale * sh_foreshort
    hip_w = props["hip_w"] * scale * sh_foreshort
    torso_h = props["torso_h"] * scale
    u_arm = props["upper_arm"] * scale
    f_arm = props["forearm"] * scale
    thigh_l = props["thigh"] * scale
    shin_l = props["shin"] * scale

    leg_base_y = lgy - 14.0 * scale - (thigh_l + shin_l)
    px = lcx + pose["hip_dx"] * scale
    py = leg_base_y + pose["hip_dy"] * scale
    pelvis = (px, py)
    t_deg = pose["torso_deg"]
    nx, ny = _pt_from(px, py, -torso_h, t_deg)

    tr = math.radians(t_deg)
    ux, uy = math.cos(tr), -math.sin(tr)
    sh_drop = 15.0 * scale
    sx_c, sy_c = _pt_from(nx, ny, sh_drop, t_deg)
    sh_l = (sx_c - ux * sh_w * 0.90, sy_c - uy * sh_w * 0.90)
    sh_r = (sx_c + ux * sh_w * 0.90, sy_c + uy * sh_w * 0.90)
    hp_l = (px - ux * hip_w * 0.60, py - uy * hip_w * 0.60)
    hp_r = (px + ux * hip_w * 0.60, py + uy * hip_w * 0.60)

    stick_mode = char_spec.get("style") == "toon"
    uarm_r = (5.0 if stick_mode else 13.5) * scale
    farm_r = (4.2 if stick_mode else 10.5) * scale
    wrist_r = (3.8 if stick_mode else 8.2) * scale
    thigh_r = (5.2 if stick_mode else 16.0) * scale
    knee_r = (4.5 if stick_mode else 13.0) * scale
    ank_r = (4.0 if stick_mode else 10.5) * scale
    foot_dir = 1.0 if yaw >= 0 else -1.0
    far_left = yaw >= 0.0
    profile_mode = abs(yaw) > 0.42

    if show_chair and not inside_vehicle and pose.get("seat_mode", 0.0) > 0.5 and abs(pose.get("body_roll", 0.0)) < 10.0:
        sy_seat = int(round(py + 12 * scale))
        sx_seat = int(round(px - foot_dir * 8 * scale))
        sw = int(round(58 * scale))
        cv2.rectangle(bgr, (sx_seat - sw, sy_seat), (sx_seat + sw, sy_seat + int(16 * scale)), (74, 92, 128), -1)
        cv2.rectangle(al, (sx_seat - sw, sy_seat), (sx_seat + sw, sy_seat + int(16 * scale)), 255, -1)
        for lx in (sx_seat - sw + int(10 * scale), sx_seat + sw - int(10 * scale)):
            cv2.line(bgr, (lx, sy_seat + int(16 * scale)), (lx, int(lgy)), (54, 64, 78), max(4, int(9 * scale)), cv2.LINE_AA)
            cv2.line(al, (lx, sy_seat + int(16 * scale)), (lx, int(lgy)), 255, max(4, int(9 * scale)), cv2.LINE_AA)

    def draw_leg(hip_pt, th_ang, kn_ang, fdir, is_far=False):
        col = _shade(pants, 0.78) if (is_far and profile_mode) else pants
        scol = _shade(shoes, 0.78) if (is_far and profile_mode) else shoes
        k_pt = _pt_from(hip_pt[0], hip_pt[1], thigh_l, th_ang)
        a_pt = _pt_from(k_pt[0], k_pt[1], shin_l, th_ang + kn_ang)
        _tapered_chain(bgr, al, [hip_pt, k_pt, a_pt], [thigh_r, knee_r, ank_r], col, ink, iw)
        _draw_sneaker(bgr, al, a_pt, fdir, scale, scol, ink, iw)

    def draw_arm(sh_pt, s_ang, e_ang, hand_p, is_far=False):
        jcol = ink if stick_mode else (_shade(jacket, 0.76) if (is_far and profile_mode) else jacket)
        skcol = _shade(skin, 0.80) if (is_far and profile_mode) else skin
        el_pt = _pt_from(sh_pt[0], sh_pt[1], u_arm, s_ang + t_deg)
        wr_pt = _pt_from(el_pt[0], el_pt[1], f_arm, s_ang + e_ang + t_deg)
        _tapered_chain(bgr, al, [sh_pt, el_pt, wr_pt], [uarm_r, farm_r, wrist_r], jcol, ink, iw * (0.55 if stick_mode else 1.0))
        _draw_hand(bgr, al, wr_pt, s_ang + e_ang + t_deg, hand_p, scale, skcol, ink, iw, is_far=is_far)

    if far_left:
        draw_arm(sh_l, pose["l_shldr"], pose["l_elbow"], pose["l_hand"], is_far=True)
    else:
        draw_arm(sh_r, pose["r_shldr"], pose["r_elbow"], pose["r_hand"], is_far=True)

    if far_left:
        draw_leg(hp_l, pose["l_thigh"], pose["l_knee"], foot_dir if abs(yaw) > 0.25 else -1.0, is_far=True)
        draw_leg(hp_r, pose["r_thigh"], pose["r_knee"], foot_dir if abs(yaw) > 0.25 else 1.0, is_far=False)
    else:
        draw_leg(hp_r, pose["r_thigh"], pose["r_knee"], foot_dir if abs(yaw) > 0.25 else 1.0, is_far=True)
        draw_leg(hp_l, pose["l_thigh"], pose["l_knee"], foot_dir if abs(yaw) > 0.25 else -1.0, is_far=False)

    _draw_torso(bgr, al, pelvis, (nx, ny), sh_w, hip_w, t_deg, char_spec.get("outfit", "blazer_tee"), pal, scale, iw, back_view=back_view, yaw=yaw)
    _draw_head_and_face(bgr, al, char_spec, (nx, ny), pose, expr, mouth_h, mouth_dh, blink_m, look_x, scale, mouth_w=mouth_w)

    if far_left:
        draw_arm(sh_r, pose["r_shldr"], pose["r_elbow"], pose["r_hand"], is_far=False)
    else:
        draw_arm(sh_l, pose["l_shldr"], pose["l_elbow"], pose["l_hand"], is_far=False)

    roll = float(pose.get("body_roll", 0.0))
    if abs(roll) > 1.0:
        anchor = (float(px), float(py))
        M = cv2.getRotationMatrix2D(anchor, roll, 1.0)
        bed_drop = (lgy - 78.0 * scale) - anchor[1]
        M[1, 2] += bed_drop
        bgr = cv2.warpAffine(bgr, M, (rw_s, rh_s), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
        al = cv2.warpAffine(al, M, (rw_s, rh_s), flags=cv2.INTER_LINEAR, borderValue=0)
        if pose.get("sleep_mode", 0.0) >= 0.85:
            head_wx = int(round(px - math.sin(math.radians(roll)) * (torso_h * 0.92)))
            head_wy = int(round(lgy - 122.0 * scale))
            for k in range(3):
                ph_z = ((t * 0.7 + k * 0.33) % 1.0)
                zx = head_wx + int(round((14 + 28 * math.sin(ph_z * 4.0) + k * 14) * scale))
                zy = head_wy - int(round(ph_z * 110.0 * scale))
                z_sc = max(0.5, (0.65 + 0.55 * ph_z) * scale)
                cv2.putText(bgr, "Z", (zx + 2, zy + 2), cv2.FONT_HERSHEY_DUPLEX, z_sc, (28, 32, 46), max(2, int(4 * scale)), cv2.LINE_AA)
                cv2.putText(bgr, "Z", (zx, zy), cv2.FONT_HERSHEY_DUPLEX, z_sc, (220, 238, 255), max(1, int(2.2 * scale)), cv2.LINE_AA)
                cv2.putText(al, "Z", (zx, zy), cv2.FONT_HERSHEY_DUPLEX, z_sc, 240, max(2, int(4 * scale)), cv2.LINE_AA)

    dust = float(pose.get("dust_level", 0.0))
    if dust > 0.1 and abs(roll) < 10.0:
        for k in range(3):
            ph_d = (t * 2.8 + k * 0.34) % 1.0
            dx = int(round(px - foot_dir * (38 + ph_d * 115) * scale))
            dy = int(round(lgy - (10 + ph_d * 24) * scale))
            dr = max(3, int(round((14 * (1.0 - ph_d * 0.65)) * dust * scale)))
            cv2.circle(bgr, (dx, dy), dr, (206, 212, 222), -1, cv2.LINE_AA)
            cv2.circle(al, (dx, dy), dr, int(145 * (1.0 - ph_d)), -1, cv2.LINE_AA)

    # Crop tightly around drawn actor at 2x uint8, downsample via fast SIMD uint8 INTER_AREA, then rim-light!
    rx, ry, rw_bb, rh_bb = cv2.boundingRect(al)
    if rw_bb <= 0 or rh_bb <= 0:
        if return_roi:
            return np.zeros((1, 1, 4), dtype=np.float32), 0, 0
        return np.zeros((canvas_h, canvas_w, 4), dtype=np.float32)

    pad = 4
    sx0 = max(0, (rx - pad) & ~1)
    sy0 = max(0, (ry - pad) & ~1)
    sx1 = min(rw_s, ((rx + rw_bb + pad + 1) & ~1))
    sy1 = min(rh_s, ((ry + rh_bb + pad + 1) & ~1))
    tw = max(1, (sx1 - sx0) // SS)
    th = max(1, (sy1 - sy0) // SS)

    bgr_1x = cv2.resize(bgr[sy0:sy1, sx0:sx1], (tw, th), interpolation=cv2.INTER_AREA)
    al_1x_u8 = cv2.resize(al[sy0:sy1, sx0:sx1], (tw, th), interpolation=cv2.INTER_AREA)
    al_1x = np.clip(al_1x_u8.astype(np.float32) * (1.0 / 255.0), 0.0, 1.0)
    pre_1x = bgr_1x.astype(np.float32) * (dim * al_1x[..., None])
    actor_1x = np.empty((th, tw, 4), dtype=np.float32)
    actor_1x[:, :, :3] = pre_1x
    actor_1x[:, :, 3] = al_1x
    D25.apply_rim_light_and_ao(actor_1x, key_dir=(1.0 if yaw <= 0 else -1.0), strength=0.32, inplace=True)

    abs_x0 = box_x0 + sx0 // SS
    abs_y0 = box_y0 + sy0 // SS
    if return_roi:
        return actor_1x, abs_x0, abs_y0

    out = np.zeros((canvas_h, canvas_w, 4), dtype=np.float32)
    x0, y0 = max(0, abs_x0), max(0, abs_y0)
    x1, y1 = min(canvas_w, abs_x0 + tw), min(canvas_h, abs_y0 + th)
    if x1 > x0 and y1 > y0:
        cx0, cy0 = x0 - abs_x0, y0 - abs_y0
        out[y0:y1, x0:x1] = actor_1x[cy0:cy0 + (y1 - y0), cx0:cx0 + (x1 - x0)]
    return out
