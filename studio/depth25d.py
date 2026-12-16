"""Shared 2.5D depth utilities: perspective planes, rim lighting, contact shadows, 3D floors & sunbeams."""
import math
import cv2
import numpy as np


def perspective_plane_matrix(w, h, fx, fy, zoom, depth=1.0, yaw_tilt=0.0):
    """Build 2x3 affine matrix interpolated by `depth` (`0.2` far sky .. `1.0` cast .. `1.35` fg)."""
    z_eff = 1.0 + (zoom - 1.0) * depth
    dx = (fx - w * 0.5) * depth
    dy = (fy - h * 0.5) * depth
    max_x = max(0.0, w * (z_eff - 1.0) * 0.5)
    max_y = max(0.0, h * (z_eff - 1.0) * 0.5)
    tx = max(-max_x, min(max_x, dx))
    ty = max(-max_y, min(max_y, dy))
    sx = w * 0.5 + tx - w / (2.0 * z_eff)
    sy = h * 0.5 + ty - h / (2.0 * z_eff)
    return np.array([[z_eff, 0.0, -sx * z_eff], [0.0, z_eff, -sy * z_eff]], dtype=np.float32), z_eff


def warp_25d_card(layer_f32, cx, cy, yaw_deg=0.0, pitch_deg=0.0, head_shift_px=0.0, head_mask=None):
    """Apply subtle 2.5D perspective tilt + optional Live2D head/body parallax shift to BGRA float32."""
    h, w = layer_f32.shape[:2]
    if abs(yaw_deg) < 0.25 and abs(pitch_deg) < 0.25 and abs(head_shift_px) < 0.4:
        return layer_f32

    out = layer_f32
    # Live2D head vs body horizontal parallax split (cutout PNGs carry a soft `head_mask`)
    if head_mask is not None and abs(head_shift_px) >= 0.4:
        hm = np.clip(head_mask[..., 0] if head_mask.ndim == 3 else head_mask, 0.0, 1.0)
        dx_map = (hm * float(head_shift_px)).astype(np.float32)
        grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        out = cv2.remap(out, grid_x - dx_map, grid_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    if abs(yaw_deg) >= 0.25 or abs(pitch_deg) >= 0.25:
        ry = math.radians(max(-14.0, min(14.0, yaw_deg)))
        rx = math.radians(max(-10.0, min(10.0, pitch_deg)))
        f = max(w, h) * 1.85
        dx_l = -w * 0.35
        dx_r = w * 0.35
        dy_t = -h * 0.40
        dy_b = h * 0.40
        # 4 source points around character center
        src = np.array([[cx + dx_l, cy + dy_t], [cx + dx_r, cy + dy_t], [cx + dx_r, cy + dy_b], [cx + dx_l, cy + dy_b]], dtype=np.float32)
        dst = []
        cy_sin, cy_cos = math.sin(ry), math.cos(ry)
        px_sin, px_cos = math.sin(rx), math.cos(rx)
        for ox, oy in ((dx_l, dy_t), (dx_r, dy_t), (dx_r, dy_b), (dx_l, dy_b)):
            x1 = ox * cy_cos
            z1 = -ox * cy_sin
            y2 = oy * px_cos - z1 * px_sin
            z2 = oy * px_sin + z1 * px_cos
            sc = f / max(200.0, f + z2)
            dst.append([cx + x1 * sc, cy + y2 * sc])
        M = cv2.getPerspectiveTransform(src, np.array(dst, dtype=np.float32))
        out = cv2.warpPerspective(out, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    return out


def apply_rim_light_and_ao(layer_f32, key_dir=1.0, rim_bgr=(255, 224, 185), cool_bgr=(140, 175, 230), strength=0.30, inplace=False):
    """Add crisp directional 2.5D rim-lighting + subtle shadow falloff directly from alpha contour."""
    if strength <= 0.01:
        return layer_f32
    al_full = layer_f32[:, :, 3]
    row_nz = np.flatnonzero(np.any(al_full > 0.005, axis=1))
    if not len(row_nz):
        return layer_f32
    col_nz = np.flatnonzero(np.any(al_full > 0.005, axis=0))
    step = max(2, int(round(layer_f32.shape[1] * 0.0045)))
    y0, y1 = int(row_nz[0]), int(row_nz[-1]) + 1
    x0 = max(0, int(col_nz[0]) - step)
    x1 = min(layer_f32.shape[1], int(col_nz[-1]) + 1 + step)

    out = layer_f32 if inplace else layer_f32.copy()
    al = al_full[y0:y1, x0:x1]
    gx = np.zeros_like(al)
    if al.shape[1] > step:
        gx[:, step:] = al[:, step:] - al[:, :-step]
    gx *= float(key_dir)

    rim = np.clip(-gx * 2.2, 0.0, 1.0) * al
    cool = np.clip(gx * 1.4, 0.0, 0.45) * al
    al_str = (strength * al)[..., None]

    rgb = out[y0:y1, x0:x1, :3]
    rim_c = np.array(rim_bgr, dtype=np.float32)
    cool_c = np.array(cool_bgr, dtype=np.float32) * 0.35
    rgb += (rim[..., None] * rim_c + cool[..., None] * cool_c) * al_str
    np.clip(rgb, 0.0, 255.0, out=rgb)
    return out


def draw_ground_shadow(dst, cx, ground_y, rx, ry, intensity=0.45, lift_px=0.0):
    """Draw a feathered 2.5D oval contact shadow on `ground_y` (`dst` uint8 or float32 BGR)."""
    h, w = dst.shape[:2]
    fade = max(0.18, 1.0 - lift_px / max(1.0, ry * 9.0))
    scale_g = 1.0 + 0.35 * (1.0 - fade)
    erx = max(8, int(round(rx * scale_g)))
    ery = max(4, int(round(ry * scale_g)))
    icx, icy = int(round(cx)), int(round(ground_y))
    x0, y0 = max(0, icx - erx - 8), max(0, icy - ery - 6)
    x1, y1 = min(w, icx + erx + 8), min(h, icy + ery + 6)
    if x1 <= x0 or y1 <= y0:
        return dst
    mask = np.zeros((y1 - y0, x1 - x0), dtype=np.float32)
    cv2.ellipse(mask, (icx - x0, icy - y0), (erx, ery), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    mask = cv2.GaussianBlur(mask, (0, 0), max(2.0, ery * 0.42))
    att = 1.0 - (mask[..., None] * (intensity * fade))
    if dst.dtype == np.uint8:
        dst[y0:y1, x0:x1] = np.clip(dst[y0:y1, x0:x1].astype(np.float32) * att, 0, 255).astype(np.uint8)
    else:
        dst[y0:y1, x0:x1] = dst[y0:y1, x0:x1] * att
    return dst


def add_perspective_floor(img_u8, y_horizon, col_near, col_far, n_planks=12, sheen_cx=0.5, sheen_r=0.38, plank_col=None):
    """Paint a 2.5D vanishing-point receding floor with planks, spotlight sheen & wall AO shadow."""
    rh, rw = img_u8.shape[:2]
    y0 = max(0, min(rh - 2, int(y_horizon)))
    floor_h = rh - y0
    if floor_h <= 4:
        return img_u8

    t_y = np.linspace(0.0, 1.0, floor_h, dtype=np.float32)[:, None, None]
    grad = np.array(col_far, np.float32) * (1.0 - t_y) + np.array(col_near, np.float32) * t_y
    floor = np.broadcast_to(grad, (floor_h, rw, 3)).copy()

    # Glossy overhead spotlight pool reflection
    yy, xx = np.mgrid[0:floor_h, 0:rw].astype(np.float32)
    dx = (xx - rw * sheen_cx) / max(1.0, rw * sheen_r)
    dy = (yy - floor_h * 0.48) / max(1.0, floor_h * 0.45)
    pool = np.exp(-2.2 * (dx * dx + dy * dy)) * 0.24
    floor *= (1.0 + pool[..., None])

    # Wall-to-floor Ambient Occlusion shadow strip at baseboard
    ao = 1.0 - 0.36 * np.exp(-yy / max(4.0, floor_h * 0.14))
    floor *= ao[..., None]

    img_u8[y0:rh, :] = np.clip(floor, 0, 255).astype(np.uint8)

    # Receding perspective lines converging to vanishing point `(rw * 0.5, y0 - floor_h * 0.55)`
    vp_x, vp_y = rw * 0.5, y0 - max(20.0, floor_h * 0.55)
    lcol = plank_col or tuple(max(0, int(c * 0.65)) for c in col_near)
    thick = max(1, int(round(rw / 1000.0)))
    for i in range(1, n_planks):
        bx = -0.35 * rw + (1.70 * rw) * (i / float(n_planks))
        if abs(rh - vp_y) < 1:
            continue
        u = (y0 - vp_y) / (rh - vp_y)
        tx = vp_x + (bx - vp_x) * u
        cv2.line(img_u8, (int(round(tx)), y0), (int(round(bx)), rh), lcol, thick, cv2.LINE_AA)

    # Perspective horizontal board seams (closer near horizon, wider near camera)
    for k in (0.18, 0.42, 0.70):
        sy = y0 + int(round((k ** 1.45) * floor_h))
        cv2.line(img_u8, (0, sy), (rw, sy), lcol, thick, cv2.LINE_AA)
    return img_u8


def add_sunbeams(img_u8, beams, beam_bgr=(210, 236, 255), intensity=0.14):
    """Blend soft volumetric light shafts (`beams` = list of `(x0, y0, x1, y1, spread_w)`)."""
    if not beams or intensity <= 0.005:
        return img_u8
    h, w = img_u8.shape[:2]
    layer = np.zeros((h, w, 3), dtype=np.float32)
    for x0, y0, x1, y1, sw in beams:
        pts = np.array([
            [int(x0), int(y0)],
            [int(x0 + sw * 0.55), int(y0)],
            [int(x1 + sw), int(y1)],
            [int(x1), int(y1)],
        ], dtype=np.int32)
        cv2.fillPoly(layer, [pts], (1.0, 1.0, 1.0), cv2.LINE_AA)
    layer = cv2.GaussianBlur(layer, (0, 0), max(8.0, w * 0.018))
    beam_c = np.array(beam_bgr, dtype=np.float32) * float(intensity)
    out = img_u8.astype(np.float32) + layer * beam_c
    return np.clip(out, 0, 255).astype(np.uint8)
