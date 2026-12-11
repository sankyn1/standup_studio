"""True 2D Vector Puppet Skeleton Renderer: 17-joint FK rig, multi-angle face, hair lag, open actions."""
import math
import cv2
import numpy as np
from . import depth25d as D25


VECTOR_ACTIONS = (
    "idle", "talk", "walk", "run", "clap", "wave", "point",
    "shrug", "laugh_hard", "facepalm", "sit", "dance", "jump",
    "cross_arms", "phone_hold", "typing",
)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _pt_from(px, py, length, deg):
    r = math.radians(deg)
    return px + length * math.sin(r), py + length * math.cos(r)


def pose_at(action, t, e=0.0, facing=0.0, phase=0.0):
    """Compute smooth 17-joint skeleton channels for any action at time `t`."""
    act = (action or "idle").lower().strip()
    br = math.sin(t * 2.2 + phase)
    talk_beat = math.sin(t * 7.2 + phase) * min(1.0, e * 1.45)
    # 0 deg arm points straight DOWN; negative tilts left (-x), positive tilts right (+x)
    # In 3/4 view (`abs(facing) > 0.25`), forward limb bends forward toward `sign(facing)`
    dir_s = 1.0 if facing >= 0 else -1.0

    p = {
        "hip_dx": 0.0,
        "hip_dy": 0.0,
        "torso_deg": 0.6 * br,
        "head_deg": 1.2 * math.sin(t * 1.8 + phase),
        "yaw": facing,
        "hair_lag": 0.0,
        "l_thigh": -4.0,
        "l_knee": 2.0,
        "r_thigh": 4.0,
        "r_knee": -2.0,
        "l_shldr": -13.0 - 2.0 * br,
        "l_elbow": 6.0,
        "l_hand": "open",
        "r_shldr": 13.0 + 2.0 * br,
        "r_elbow": -6.0,
        "r_hand": "open",
    }

    if act == "walk":
        u = t * 7.2 + phase
        st = math.sin(u)
        ct = math.cos(u)
        p["yaw"] = dir_s * 0.72
        p["torso_deg"] = dir_s * (4.0 + 1.5 * abs(st))
        p["hip_dy"] = -12.0 * abs(ct)
        p["hair_lag"] = -dir_s * 5.0 + 3.5 * ct
        p["head_deg"] = 1.8 * st
        p["l_thigh"] = 30.0 * st * dir_s
        p["l_knee"] = -max(0.0, st) * 34.0 * dir_s - 6.0 * dir_s
        p["r_thigh"] = -30.0 * st * dir_s
        p["r_knee"] = -max(0.0, -st) * 34.0 * dir_s - 6.0 * dir_s
        p["l_shldr"] = -28.0 * st * dir_s
        p["l_elbow"] = 26.0 * dir_s
        p["r_shldr"] = 28.0 * st * dir_s
        p["r_elbow"] = 26.0 * dir_s

    elif act == "run":
        u = t * 12.2 + phase
        st = math.sin(u)
        ct = math.cos(u)
        p["yaw"] = dir_s * 0.86
        p["torso_deg"] = dir_s * (15.0 + 3.0 * st)
        p["hip_dy"] = -26.0 * abs(ct)
        p["hair_lag"] = -dir_s * 14.0 + 6.0 * ct
        p["head_deg"] = -dir_s * 4.0 + 2.5 * st
        p["l_thigh"] = 48.0 * st * dir_s + 8.0 * dir_s
        p["l_knee"] = -62.0 * dir_s * (0.4 + 0.6 * max(0.0, st))
        p["r_thigh"] = -48.0 * st * dir_s + 8.0 * dir_s
        p["r_knee"] = -62.0 * dir_s * (0.4 + 0.6 * max(0.0, -st))
        p["l_shldr"] = -52.0 * st * dir_s
        p["l_elbow"] = 88.0 * dir_s
        p["l_hand"] = "fist"
        p["r_shldr"] = 52.0 * st * dir_s
        p["r_elbow"] = 92.0 * dir_s
        p["r_hand"] = "fist"

    elif act == "clap":
        c = math.sin(t * 13.5 + phase)
        open_gap = max(0.0, c)
        p["torso_deg"] = 2.0 * c
        p["head_deg"] = 3.5 * c
        p["hair_lag"] = -2.5 * c
        p["l_shldr"] = -16.0 - 16.0 * open_gap
        p["l_elbow"] = 82.0 + 18.0 * open_gap
        p["l_hand"] = "clap"
        p["r_shldr"] = 16.0 + 16.0 * open_gap
        p["r_elbow"] = -82.0 - 18.0 * open_gap
        p["r_hand"] = "clap"

    elif act == "wave":
        w = math.sin(t * 10.0)
        p["torso_deg"] = -3.0 + 1.5 * br
        p["head_deg"] = 4.0 + 2.5 * w
        p["hair_lag"] = -3.0 * w
        p["l_shldr"] = -14.0
        p["l_elbow"] = 8.0
        p["r_shldr"] = 128.0 + 14.0 * w
        p["r_elbow"] = 24.0 * w
        p["r_hand"] = "wave"

    elif act == "point":
        bt = math.sin(t * 6.5) * 0.5 + 0.5
        s = dir_s if abs(facing) > 0.1 else 1.0
        p["torso_deg"] = s * (5.0 + 2.0 * bt)
        p["head_deg"] = s * (3.0 + 2.0 * bt)
        if s >= 0:
            p["r_shldr"] = 86.0 + 8.0 * bt
            p["r_elbow"] = 6.0
            p["r_hand"] = "point"
            p["l_shldr"] = -16.0
            p["l_elbow"] = 18.0
        else:
            p["l_shldr"] = -86.0 - 8.0 * bt
            p["l_elbow"] = -6.0
            p["l_hand"] = "point"
            p["r_shldr"] = 16.0
            p["r_elbow"] = -18.0

    elif act == "shrug":
        up = 0.5 + 0.5 * math.sin(t * 3.6 + phase)
        p["torso_deg"] = 0.0
        p["head_deg"] = 8.0 * (up - 0.3)
        p["l_shldr"] = -34.0 - 12.0 * up
        p["l_elbow"] = -52.0 - 10.0 * up
        p["l_hand"] = "palm_up"
        p["r_shldr"] = 34.0 + 12.0 * up
        p["r_elbow"] = 52.0 + 10.0 * up
        p["r_hand"] = "palm_up"

    elif act == "facepalm":
        p["torso_deg"] = -5.0
        p["head_deg"] = 13.0 + 2.0 * br
        p["hair_lag"] = -4.0
        p["l_shldr"] = -14.0
        p["l_elbow"] = 8.0
        p["r_shldr"] = 136.0 + 3.0 * br
        p["r_elbow"] = -126.0
        p["r_hand"] = "palm_up"

    elif act == "laugh_hard":
        rk = math.sin(t * 14.0 + phase)
        p["torso_deg"] = -7.0 + 4.5 * rk
        p["hip_dy"] = 12.0 + 6.0 * abs(rk)
        p["head_deg"] = -10.0 + 5.0 * rk
        p["hair_lag"] = 8.0 - 4.0 * rk
        p["l_thigh"] = -10.0
        p["l_knee"] = 14.0
        p["r_thigh"] = 10.0
        p["r_knee"] = -14.0
        p["l_shldr"] = -20.0 - 8.0 * rk
        p["l_elbow"] = 72.0
        p["r_shldr"] = 20.0 + 8.0 * rk
        p["r_elbow"] = -72.0

    elif act == "sit":
        p["hip_dy"] = 64.0
        p["torso_deg"] = -2.0 + 1.0 * br
        p["l_thigh"] = 72.0 * (dir_s if abs(facing) > 0.2 else -0.45)
        p["l_knee"] = -68.0 * (dir_s if abs(facing) > 0.2 else -0.45)
        p["r_thigh"] = 72.0 * (dir_s if abs(facing) > 0.2 else 0.45)
        p["r_knee"] = -68.0 * (dir_s if abs(facing) > 0.2 else 0.45)
        p["l_shldr"] = -18.0 - 6.0 * talk_beat
        p["l_elbow"] = 48.0
        p["r_shldr"] = 18.0 + 6.0 * talk_beat
        p["r_elbow"] = -48.0

    elif act == "dance":
        b = math.sin(t * 9.0 + phase)
        b2 = math.sin(t * 4.5 + phase)
        p["torso_deg"] = 6.0 * b2
        p["hip_dy"] = -14.0 * abs(b)
        p["head_deg"] = 5.5 * b
        p["hair_lag"] = -6.0 * b2
        p["l_thigh"] = -14.0 * max(0.0, b2)
        p["l_knee"] = 22.0 * max(0.0, b2)
        p["r_thigh"] = 14.0 * max(0.0, -b2)
        p["r_knee"] = -22.0 * max(0.0, -b2)
        p["l_shldr"] = -54.0 - 38.0 * b
        p["l_elbow"] = -52.0 + 22.0 * b2
        p["r_shldr"] = 54.0 + 38.0 * b
        p["r_elbow"] = 52.0 + 22.0 * b2

    elif act == "jump":
        u = (t * 2.2 + phase) % 1.0
        air = max(0.0, math.sin(math.pi * u)) ** 0.75
        p["hip_dy"] = -86.0 * air + (16.0 if air < 0.08 else 0.0)
        p["hair_lag"] = 12.0 * air
        p["l_thigh"] = -24.0 * air - 6.0
        p["l_knee"] = 48.0 * air
        p["r_thigh"] = 24.0 * air + 6.0
        p["r_knee"] = -48.0 * air
        p["l_shldr"] = -125.0 * air - 16.0
        p["l_elbow"] = -22.0 * air
        p["r_shldr"] = 125.0 * air + 16.0
        p["r_elbow"] = 22.0 * air

    elif act == "cross_arms":
        p["torso_deg"] = -1.5 + 0.6 * br
        p["head_deg"] = -3.0 + 1.5 * br
        p["l_shldr"] = -18.0
        p["l_elbow"] = 96.0
        p["r_shldr"] = 18.0
        p["r_elbow"] = -96.0

    elif act == "phone_hold":
        p["torso_deg"] = 2.0 + 0.8 * br
        p["head_deg"] = 10.0 + 1.5 * br
        p["l_shldr"] = -14.0
        p["l_elbow"] = 8.0
        p["r_shldr"] = 28.0
        p["r_elbow"] = -132.0
        p["r_hand"] = "fist"

    elif act == "typing":
        tp = math.sin(t * 18.0 + phase)
        p["torso_deg"] = 4.0
        p["head_deg"] = 8.0 + 1.5 * math.sin(t * 5.0)
        p["l_shldr"] = -20.0 - 4.0 * tp
        p["l_elbow"] = 68.0 - 10.0 * tp
        p["r_shldr"] = 20.0 + 4.0 * tp
        p["r_elbow"] = -68.0 + 10.0 * tp

    elif act == "talk":
        p["torso_deg"] = 1.4 * talk_beat + 0.8 * br
        p["head_deg"] = 3.0 * talk_beat + 1.2 * br
        p["hair_lag"] = -2.0 * talk_beat
        p["l_shldr"] = -22.0 - 18.0 * talk_beat
        p["l_elbow"] = 58.0 + 16.0 * abs(talk_beat)
        p["r_shldr"] = 24.0 + 20.0 * talk_beat
        p["r_elbow"] = -58.0 - 16.0 * abs(talk_beat)

    return p


def blend_pose(a, b, alpha):
    alpha = _clamp(alpha, 0.0, 1.0)
    out = {}
    for k, va in a.items():
        vb = b[k]
        if isinstance(va, str):
            out[k] = vb if alpha >= 0.5 else va
        else:
            out[k] = va + (vb - va) * alpha
    return out


# ---------------------------------------------------------------------------- drawing primitives
def _capsule(bgr, al, p0, p1, radius, fill_col, ink_col, ink_w):
    x0, y0 = int(round(p0[0])), int(round(p0[1]))
    x1, y1 = int(round(p1[0])), int(round(p1[1]))
    r_f = max(2, int(round(radius)))
    r_i = r_f + max(2, int(round(ink_w)))
    cv2.line(bgr, (x0, y0), (x1, y1), ink_col, r_i * 2, cv2.LINE_AA)
    cv2.line(al, (x0, y0), (x1, y1), 255, r_i * 2, cv2.LINE_AA)
    cv2.line(bgr, (x0, y0), (x1, y1), fill_col, r_f * 2, cv2.LINE_AA)
    cv2.line(al, (x0, y0), (x1, y1), 255, r_f * 2, cv2.LINE_AA)


def _draw_shoe(bgr, al, ankle, foot_dir, scale, shoe_col, ink_col, ink_w):
    ax, ay = int(round(ankle[0])), int(round(ankle[1]))
    rx = int(round(20 * scale))
    ry = int(round(10 * scale))
    cx = ax + int(round(foot_dir * 8 * scale))
    cy = ay + int(round(4 * scale))
    iw = max(2, int(round(ink_w)))
    cv2.ellipse(bgr, (cx, cy), (rx + iw, ry + iw), 0, 0, 360, ink_col, -1, cv2.LINE_AA)
    cv2.ellipse(al, (cx, cy), (rx + iw, ry + iw), 0, 0, 360, 255, -1, cv2.LINE_AA)
    cv2.ellipse(bgr, (cx, cy), (rx, ry), 0, 0, 360, shoe_col, -1, cv2.LINE_AA)


def _draw_hand(bgr, al, wrist, ang_deg, hand_pose, scale, skin_col, ink_col, ink_w):
    wx, wy = wrist
    r = max(3, int(round(10 * scale)))
    iw = max(2, int(round(ink_w)))
    c_pos = (int(round(wx)), int(round(wy)))
    cv2.circle(bgr, c_pos, r + iw, ink_col, -1, cv2.LINE_AA)
    cv2.circle(al, c_pos, r + iw, 255, -1, cv2.LINE_AA)
    cv2.circle(bgr, c_pos, r, skin_col, -1, cv2.LINE_AA)
    if hand_pose == "point":
        fx, fy = _pt_from(wx, wy, 17 * scale, ang_deg)
        _capsule(bgr, al, (wx, wy), (fx, fy), 3.6 * scale, skin_col, ink_col, max(1.5, iw * 0.7))
    elif hand_pose in ("wave", "open", "palm_up"):
        for off_a in (-24, 0, 24):
            fx, fy = _pt_from(wx, wy, 13 * scale, ang_deg + off_a)
            _capsule(bgr, al, (wx, wy), (fx, fy), 2.8 * scale, skin_col, ink_col, max(1.2, iw * 0.65))


def _draw_torso(bgr, al, pelvis, shoulders_mid, sh_w, hip_w, torso_deg, outfit, pal, scale, ink_w):
    px, py = pelvis
    nx, ny = shoulders_mid
    tr = math.radians(torso_deg)
    ux, uy = math.cos(tr), -math.sin(tr)
    sh_c = pal["shirt"]
    jk_c = pal["jacket"]
    ink_c = pal["ink"]
    iw = max(2, int(round(ink_w)))

    pts = np.array([
        [nx - ux * sh_w, ny - uy * sh_w],
        [nx + ux * sh_w, ny + uy * sh_w],
        [px + ux * hip_w, py + uy * hip_w],
        [px - ux * hip_w, py - uy * hip_w],
    ], dtype=np.int32)
    cv2.fillPoly(bgr, [pts], jk_c, cv2.LINE_AA)
    cv2.polylines(bgr, [pts], True, ink_c, iw * 2, cv2.LINE_AA)
    cv2.fillPoly(al, [pts], 255, cv2.LINE_AA)
    cv2.polylines(al, [pts], True, 255, iw * 2, cv2.LINE_AA)

    if outfit in ("blazer_tee", "hoodie_jacket"):
        in_w_t = sh_w * 0.42
        in_w_b = hip_w * 0.36
        inner = np.array([
            [nx - ux * in_w_t, ny - uy * in_w_t],
            [nx + ux * in_w_t, ny + uy * in_w_t],
            [px + ux * in_w_b, py + uy * in_w_b],
            [px - ux * in_w_b, py - uy * in_w_b],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [inner], sh_c, cv2.LINE_AA)
        cv2.polylines(bgr, [inner], True, ink_c, max(1, iw), cv2.LINE_AA)


def _draw_head_and_face(bgr, al, char_spec, neck, pose, expr, mouth_h, mouth_dh, blink_m, look_x, scale):
    pal = char_spec["palette"]
    props = char_spec["proportions"]
    hair_style = char_spec.get("hair_style", "short_fade")
    style = char_spec.get("style", "human")
    yaw = _clamp(pose["yaw"], -1.0, 1.0)
    hdeg = pose["head_deg"] + pose["torso_deg"] * 0.4
    hr = math.radians(hdeg)

    hrx = int(round(props["head_rx"] * scale))
    hry = int(round(props["head_ry"] * scale))
    iw = max(2, int(round(3.0 * scale)))
    skin = tuple(int(v) for v in pal["skin"])
    hair = tuple(int(v) for v in pal["hair"])
    ink = tuple(int(v) for v in pal["ink"])

    # Neck
    hx, hy = _pt_from(neck[0], neck[1], -(hry * 0.82), hdeg)
    _capsule(bgr, al, neck, (hx, hy + hry * 0.25), 14 * scale, pal["skin_shadow"], ink, iw * 0.85)

    # Secondary back hair layer (lags behind head tilt & side motion)
    hlag = pose.get("hair_lag", 0.0)
    if hair_style == "wavy_long":
        bhx = int(round(hx - yaw * hrx * 0.25 + hlag * 1.4 * scale))
        bhy = int(round(hy + hry * 0.35))
        cv2.ellipse(bgr, (bhx, bhy), (int(hrx * 1.24) + iw, int(hry * 1.38) + iw), -hdeg + hlag * 0.5, 0, 360, ink, -1, cv2.LINE_AA)
        cv2.ellipse(al, (bhx, bhy), (int(hrx * 1.24) + iw, int(hry * 1.38) + iw), -hdeg + hlag * 0.5, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (bhx, bhy), (int(hrx * 1.24), int(hry * 1.38)), -hdeg + hlag * 0.5, 0, 360, hair, -1, cv2.LINE_AA)

    # Ears (far ear hidden in full side view, back ear visible opposite yaw)
    for esign in (-1, 1):
        if esign * yaw > 0.45:
            continue
        ex = int(round(hx + esign * (hrx * 0.96 - abs(yaw) * hrx * 0.22)))
        ey = int(round(hy + hry * 0.08))
        erx, ery = max(4, int(round(10 * scale))), max(5, int(round(14 * scale)))
        cv2.ellipse(bgr, (ex, ey), (erx + iw, ery + iw), 0, 0, 360, ink, -1, cv2.LINE_AA)
        cv2.ellipse(al, (ex, ey), (erx + iw, ery + iw), 0, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (ex, ey), (erx, ery), 0, 0, 360, skin, -1, cv2.LINE_AA)
        if char_spec.get("earrings"):
            cv2.circle(bgr, (ex, ey + int(ery * 0.9)), max(2, int(4 * scale)), (110, 210, 240), -1, cv2.LINE_AA)

    # Head base ellipse
    hcenter = (int(round(hx)), int(round(hy)))
    cv2.ellipse(bgr, hcenter, (hrx + iw, hry + iw), -hdeg, 0, 360, ink, -1, cv2.LINE_AA)
    cv2.ellipse(al, hcenter, (hrx + iw, hry + iw), -hdeg, 0, 360, 255, -1, cv2.LINE_AA)
    cv2.ellipse(bgr, hcenter, (hrx, hry), -hdeg, 0, 360, skin, -1, cv2.LINE_AA)

    # Face center shifted horizontally by yaw for true 2.5D head turns!
    fcx = hx + yaw * hrx * 0.46
    fcy = hy + hry * 0.04

    def rot_pt(dx, dy):
        cd, sd = math.cos(-hr), math.sin(-hr)
        return fcx + dx * cd - dy * sd, fcy + dx * sd + dy * cd

    # Beard shadow if Vikram-style
    if char_spec.get("beard"):
        bx, by = rot_pt(0, hry * 0.36)
        cv2.ellipse(bgr, (int(bx), int(by)), (int(hrx * 0.78), int(hry * 0.45)), -hdeg, 10, 170, pal["skin_shadow"], -1, cv2.LINE_AA)

    # Eyes & brows
    ex = expr or "deadpan"
    eye_gap = hrx * 0.36 * (1.0 - 0.30 * abs(yaw))
    eye_r = max(4, int(round((8.5 if style == "toon" else 11.0) * scale)))
    ey_open = 1.25 if ex == "shocked" else (0.15 if ex in ("laughing",) else 1.0)

    for idx_e, sgn in enumerate((-1, 1)):
        # Hide far eye at steep profile
        if sgn * yaw < -0.78:
            continue
        px, py = rot_pt(sgn * eye_gap, -hry * 0.12)
        pe = (int(round(px)), int(round(py)))
        is_wink = (ex == "wink" and idx_e == 1)
        if blink_m > 0.55 or is_wink or ex == "laughing":
            r_lid = max(4, int(eye_r * 0.9))
            cv2.ellipse(bgr, pe, (r_lid, max(3, int(r_lid * 0.45))), -hdeg, 190 if ex == "laughing" else 15, 350 if ex == "laughing" else 165, ink, max(2, int(3.0 * scale)), cv2.LINE_AA)
        else:
            ey_h = max(3, int(round(eye_r * ey_open * (1.0 - 0.75 * blink_m))))
            if style != "toon":
                cv2.ellipse(bgr, pe, (eye_r, ey_h), -hdeg, 0, 360, (250, 250, 252), -1, cv2.LINE_AA)
                cv2.ellipse(bgr, pe, (eye_r, ey_h), -hdeg, 0, 360, ink, max(1, int(2.2 * scale)), cv2.LINE_AA)
            pup_r = max(2, int(round(eye_r * (0.34 if ex == "shocked" else 0.48))))
            ppx = int(round(px + _clamp(look_x, -1.0, 1.0) * eye_r * 0.35))
            cv2.circle(bgr, (ppx, int(round(py))), pup_r, ink, -1, cv2.LINE_AA)

        # Eyebrows
        by_off = -hry * (0.42 if ex == "shocked" else (0.28 if ex == "angry" else 0.34))
        btilt = (14.0 * sgn if ex == "angry" else (-10.0 * sgn if ex == "sad" else (-6.0 if (ex == "smirk" and idx_e == 1) else 0.0)))
        b0 = rot_pt(sgn * eye_gap - eye_r * 1.1, by_off - btilt * 0.4 * scale)
        b1 = rot_pt(sgn * eye_gap + eye_r * 1.1, by_off + btilt * 0.4 * scale)
        cv2.line(bgr, (int(b0[0]), int(b0[1])), (int(b1[0]), int(b1[1])), ink, max(2, int(3.2 * scale)), cv2.LINE_AA)

    # Nose
    if style != "toon":
        n0 = rot_pt(yaw * 4 * scale, 0)
        n1 = rot_pt(yaw * 9 * scale, hry * 0.16)
        cv2.line(bgr, (int(n0[0]), int(n0[1])), (int(n1[0]), int(n1[1])), ink, max(1, int(2.2 * scale)), cv2.LINE_AA)

    # 4-shape Viseme Mouth
    mcx, mcy = rot_pt(0, hry * 0.44)
    mw = hrx * 0.42 * (1.0 - 0.25 * abs(yaw))
    if ex == "laughing" and mouth_h < 0.2:
        mouth_h = 0.65
    if mouth_h < 0.08:
        curve = -6.0 * scale if ex in ("smirk", "laughing", "wink") else (5.0 * scale if ex == "sad" else 0.0)
        p_l = rot_pt(-mw, hry * 0.44 + curve * 0.3)
        p_m = rot_pt(0, hry * 0.44 - curve * 0.4)
        p_r = rot_pt(mw, hry * 0.44 + curve * 0.3)
        pts = np.array([p_l, p_m, p_r], dtype=np.int32)
        cv2.polylines(bgr, [pts], False, ink, max(2, int(3.2 * scale)), cv2.LINE_AA)
    else:
        is_oh = (0.14 <= mouth_h < 0.42) and (mouth_dh < 0.05)
        rx_m = max(4, int(round(mw * (0.52 if is_oh else 0.96))))
        ry_m = max(4, int(round(mouth_h * 19.0 * scale)))
        cv2.ellipse(bgr, (int(round(mcx)), int(round(mcy + ry_m * 0.25))), (rx_m, ry_m), -hdeg, 0, 360, (28, 22, 68), -1, cv2.LINE_AA)
        if not is_oh and ry_m > 8 * scale:
            cv2.ellipse(bgr, (int(round(mcx)), int(round(mcy - ry_m * 0.1))), (int(rx_m * 0.72), max(2, int(ry_m * 0.32))), -hdeg, 0, 180, (246, 246, 248), -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(round(mcx)), int(round(mcy + ry_m * 0.25))), (rx_m, ry_m), -hdeg, 0, 360, ink, max(2, int(2.6 * scale)), cv2.LINE_AA)

    # Top Hair / Bangs layer (note: `_pt_from(..., -d)` points UP when d > 0)
    top_x, top_y = _pt_from(hx, hy, -(hry * 0.68), hdeg + hlag * 0.4)
    if hair_style == "short_fade":
        cv2.ellipse(bgr, (int(top_x), int(top_y)), (int(hrx * 0.96), int(hry * 0.44)), -hdeg, 175, 365, hair, -1, cv2.LINE_AA)
        cv2.ellipse(al, (int(top_x), int(top_y)), (int(hrx * 0.96), int(hry * 0.44)), -hdeg, 175, 365, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y)), (int(hrx * 0.96), int(hry * 0.44)), -hdeg, 175, 365, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
    elif hair_style == "wavy_long":
        cv2.ellipse(bgr, (int(top_x), int(top_y)), (int(hrx * 1.06), int(hry * 0.50)), -hdeg, 175, 365, hair, -1, cv2.LINE_AA)
        cv2.ellipse(al, (int(top_x), int(top_y)), (int(hrx * 1.06), int(hry * 0.50)), -hdeg, 175, 365, 255, -1, cv2.LINE_AA)
        cv2.ellipse(bgr, (int(top_x), int(top_y)), (int(hrx * 1.06), int(hry * 0.50)), -hdeg, 175, 365, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
    elif hair_style == "spiky_quiff":
        c_pts = np.array([
            [top_x - hrx * 0.96, top_y + hry * 0.14],
            [top_x - hrx * 0.55 + hlag * scale, top_y - hry * 0.62],
            [top_x - hrx * 0.05 + hlag * 1.3 * scale, top_y - hry * 0.85],
            [top_x + hrx * 0.48 + hlag * 1.2 * scale, top_y - hry * 0.66],
            [top_x + hrx * 0.96, top_y + hry * 0.14],
            [top_x + hrx * 0.45, top_y - hry * 0.06],
            [top_x - hrx * 0.35, top_y - hry * 0.04],
        ], dtype=np.int32)
        cv2.fillPoly(bgr, [c_pts], hair, cv2.LINE_AA)
        cv2.fillPoly(al, [c_pts], 255, cv2.LINE_AA)
        cv2.polylines(bgr, [c_pts], True, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
        cv2.polylines(al, [c_pts], True, 255, max(2, int(2.5 * scale)), cv2.LINE_AA)
    elif hair_style == "bald_tuft":
        p0 = (int(top_x), int(top_y - hry * 0.2))
        p1 = (int(top_x - 8 * scale + hlag * scale), int(top_y - hry * 0.46))
        p2 = (int(top_x + 9 * scale + hlag * scale), int(top_y - hry * 0.42))
        cv2.line(bgr, p0, p1, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)
        cv2.line(bgr, p0, p2, ink, max(2, int(2.5 * scale)), cv2.LINE_AA)


def render_vector_actor(char_spec, canvas_w, canvas_h, cx, ground_y, target_h, pose,
                        expr="deadpan", mouth_h=0.0, mouth_dh=0.0, blink_m=0.0, look_x=0.0, dim=1.0):
    """Render an articulated 2D vector puppet onto an RGBA `(canvas_h, canvas_w, 4)` float32 BGR+A layer."""
    props = char_spec["proportions"]
    pal = char_spec["palette"]
    total_src_h = (props["head_ry"] * 2 + props["torso_h"] + props["thigh"] + props["shin"])
    scale = (target_h / max(1.0, total_src_h)) * float(char_spec.get("height_scale", 1.0))

    bgr = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)
    al = np.zeros((canvas_h, canvas_w), dtype=np.uint8)

    ink = tuple(int(v) for v in pal["ink"])
    skin = tuple(int(v) for v in pal["skin"])
    jacket = tuple(int(v) for v in pal["jacket"])
    pants = tuple(int(v) for v in pal["pants"])
    shoes = tuple(int(v) for v in pal["shoes"])
    iw = max(2.0, 2.8 * scale)

    yaw = _clamp(pose["yaw"], -1.0, 1.0)
    sh_foreshort = max(0.35, math.cos(yaw * 1.15))
    sh_w = props["shoulder_w"] * scale * sh_foreshort
    hip_w = props["hip_w"] * scale * sh_foreshort
    torso_h = props["torso_h"] * scale
    u_arm = props["upper_arm"] * scale
    f_arm = props["forearm"] * scale
    thigh_l = props["thigh"] * scale
    shin_l = props["shin"] * scale

    leg_base_y = ground_y - 14.0 * scale - (thigh_l + shin_l)
    px = cx + pose["hip_dx"] * scale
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
    hp_l = (px - ux * hip_w * 0.62, py - uy * hip_w * 0.62)
    hp_r = (px + ux * hip_w * 0.62, py + uy * hip_w * 0.62)

    stick_mode = char_spec.get("style") == "toon"
    limb_r = (4.5 if stick_mode else 12.5) * scale
    leg_r = (4.5 if stick_mode else 14.5) * scale
    foot_dir = 1.0 if yaw >= 0 else -1.0

    # Determine far vs front limb z-order when turned in 3/4 or profile
    far_left = yaw >= 0.0

    def draw_leg(hip_pt, th_ang, kn_ang, fdir):
        k_pt = _pt_from(hip_pt[0], hip_pt[1], thigh_l, th_ang)
        a_pt = _pt_from(k_pt[0], k_pt[1], shin_l, th_ang + kn_ang)
        _capsule(bgr, al, hip_pt, k_pt, leg_r, pants, ink, iw)
        _capsule(bgr, al, k_pt, a_pt, leg_r * 0.88, pants, ink, iw)
        _draw_shoe(bgr, al, a_pt, fdir, scale, shoes, ink, iw)

    def draw_arm(sh_pt, s_ang, e_ang, hand_p):
        el_pt = _pt_from(sh_pt[0], sh_pt[1], u_arm, s_ang + t_deg)
        wr_pt = _pt_from(el_pt[0], el_pt[1], f_arm, s_ang + e_ang + t_deg)
        _capsule(bgr, al, sh_pt, el_pt, limb_r, jacket if not stick_mode else ink, ink, iw * (0.5 if stick_mode else 1.0))
        _capsule(bgr, al, el_pt, wr_pt, limb_r * 0.86, jacket if not stick_mode else ink, ink, iw * (0.5 if stick_mode else 1.0))
        _draw_hand(bgr, al, wr_pt, s_ang + e_ang + t_deg, hand_p, scale, skin, ink, iw)

    # 1. Back Arm (when turned in 3/4 or side)
    if far_left:
        draw_arm(sh_l, pose["l_shldr"], pose["l_elbow"], pose["l_hand"])
    else:
        draw_arm(sh_r, pose["r_shldr"], pose["r_elbow"], pose["r_hand"])

    # 2. Back Leg then Front Leg
    if far_left:
        draw_leg(hp_l, pose["l_thigh"], pose["l_knee"], foot_dir if abs(yaw) > 0.25 else -1.0)
        draw_leg(hp_r, pose["r_thigh"], pose["r_knee"], foot_dir if abs(yaw) > 0.25 else 1.0)
    else:
        draw_leg(hp_r, pose["r_thigh"], pose["r_knee"], foot_dir if abs(yaw) > 0.25 else 1.0)
        draw_leg(hp_l, pose["l_thigh"], pose["l_knee"], foot_dir if abs(yaw) > 0.25 else -1.0)

    # 3. Torso
    _draw_torso(bgr, al, pelvis, (nx, ny), sh_w, hip_w, t_deg, char_spec.get("outfit", "blazer_tee"), pal, scale, iw)

    # 4. Head + Face + Dynamic Hair
    _draw_head_and_face(bgr, al, char_spec, (nx, ny), pose, expr, mouth_h, mouth_dh, blink_m, look_x, scale)

    # 5. Front Arm on top
    if far_left:
        draw_arm(sh_r, pose["r_shldr"], pose["r_elbow"], pose["r_hand"])
    else:
        draw_arm(sh_l, pose["l_shldr"], pose["l_elbow"], pose["l_hand"])

    al_f = cv2.GaussianBlur(al.astype(np.float32) / 255.0, (0, 0), 0.5)
    bgr_f = bgr.astype(np.float32) * (dim * al_f[..., None])
    return D25.apply_rim_light_and_ao(np.dstack([bgr_f, al_f]), key_dir=(1.0 if yaw <= 0 else -1.0), strength=0.30)
