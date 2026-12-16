"""Cinema V2: parallax scrolling worlds, 20+ environments, vehicles, weather & custom AI backgrounds."""
import hashlib
import json
import math
import os
import re
import cv2
import numpy as np

from . import depth25d as D25
from .config import BG_DIR
from .scenes import build_scene as _build_base_scene

# Metadata for every built-in location. Custom images in `backgrounds/` use `custom:<slug>`.
CINEMA_SCENES = {
    # --- Motion & outdoor travel worlds ---
    "highway_drive": {
        "label": "Highway Drive (Day)",
        "category": "Travel & Motion",
        "indoors": False,
        "default_motion": "drive_right",
        "default_vehicle": "car_sedan",
        "default_weather": "clear",
        "default_fx": "birds",
        "parallax": True,
    },
    "highway_night": {
        "label": "Highway Night Drive",
        "category": "Travel & Motion",
        "indoors": False,
        "default_motion": "drive_right",
        "default_vehicle": "car_sedan",
        "default_weather": "night",
        "default_fx": "fireflies",
        "parallax": True,
    },
    "train_window": {
        "label": "Inside Moving Train",
        "category": "Travel & Motion",
        "indoors": True,
        "default_motion": "train_right",
        "default_vehicle": "train_cabin",
        "default_weather": "clear",
        "default_fx": "birds",
        "parallax": True,
    },
    "train_platform": {
        "label": "Railway Platform",
        "category": "Travel & Motion",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "birds,steam",
        "parallax": True,
    },
    "metro_station": {
        "label": "Metro Platform",
        "category": "Travel & Motion",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "city_life,sparkles",
        "parallax": True,
    },
    "city_street": {
        "label": "City Street",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "city_life,birds",
        "parallax": True,
    },
    "park_jog": {
        "label": "Park & Jogging Track",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "jog_scroll",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "butterflies,birds",
        "parallax": True,
    },
    "garden_patio": {
        "label": "Garden Lawn & Flowers",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "butterflies,birds,petals",
        "parallax": True,
    },
    "wedding_mandap": {
        "label": "Indian Wedding Venue",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "sunset",
        "default_fx": "petals,sparkles",
        "parallax": False,
    },
    "dhaba_roadside": {
        "label": "Highway Chai Dhaba",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "sunset",
        "default_fx": "steam,fireflies",
        "parallax": True,
    },
    "grocery_market": {
        "label": "Grocery & Sabzi Market",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "city_life,birds",
        "parallax": True,
    },
    "beach": {
        "label": "Sunny Beach Walk",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "birds,sparkles",
        "parallax": True,
    },
    "rooftop_night": {
        "label": "City Rooftop Night",
        "category": "City & Outdoor",
        "indoors": False,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "night",
        "default_fx": "fireflies,sparkles",
        "parallax": True,
    },
    "airport": {
        "label": "Airport Terminal",
        "category": "Travel & Motion",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "birds",
        "parallax": False,
    },
    # --- Indoor & core movie sets ---
    "living_room": {
        "label": "Living Room",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "bedroom": {
        "label": "Cozy Bedroom",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "kitchen": {
        "label": "Home Kitchen",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "steam,dust_fan",
        "parallax": False,
    },
    "office": {
        "label": "Office Desk",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "steam,dust_fan",
        "parallax": False,
    },
    "cafe": {
        "label": "Cozy Cafe",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "steam,dust_fan",
        "parallax": False,
    },
    "classroom": {
        "label": "Classroom",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "hospital": {
        "label": "Hospital Room",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "courtroom": {
        "label": "Courtroom",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "police_station": {
        "label": "Police Station",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "gym": {
        "label": "Fitness Gym",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "sparkles",
        "parallax": False,
    },
    "podcast_studio": {
        "label": "Creator Podcast Studio",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "night",
        "default_fx": "sparkles,dust_fan",
        "parallax": False,
    },
    "elevator": {
        "label": "Stuck Elevator",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "sparkles",
        "parallax": False,
    },
    "mall_atrium": {
        "label": "Shopping Mall Atrium",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "sparkles,city_life",
        "parallax": False,
    },
    "barber_salon": {
        "label": "Barber Shop",
        "category": "Indoor",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "dust_fan",
        "parallax": False,
    },
    "phone_call": {
        "label": "Split-Screen Call",
        "category": "Special",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "none",
        "parallax": False,
    },
    "stage": {
        "label": "Standup Club Stage",
        "category": "Special",
        "indoors": True,
        "default_motion": "static",
        "default_vehicle": "none",
        "default_weather": "clear",
        "default_fx": "sparkles",
        "parallax": False,
    },
}

AMBIENT_FX = (
    "auto", "butterflies", "birds", "fireflies", "petals",
    "steam", "dust_fan", "city_life", "sparkles", "leaves", "none",
)

MOTION_SPEEDS = {
    "static": 0.0,
    "walk_scroll": 135.0,
    "jog_scroll": 240.0,
    "run_scroll": 390.0,
    "sprint_scroll": 540.0,
    "drive_right": 560.0,
    "drive_left": -560.0,
    "train_right": 880.0,
    "train_left": -880.0,
    "walk_left": -135.0,
    "run_left": -390.0,
}

VEHICLES = ("none", "car_sedan", "car_suv", "auto_rickshaw", "bike", "bus", "train_cabin")
WEATHERS = ("clear", "rain", "night", "sunset")


def _slug(s):
    return re.sub(r"[^a-z0-9_-]+", "_", (s or "").strip().lower()).strip("_-") or "custom_bg"


def list_cinema_backgrounds():
    """Return all built-in + custom `backgrounds/` entries sorted nicely."""
    out = []
    for key, meta in CINEMA_SCENES.items():
        out.append({
            "id": key,
            "label": meta["label"],
            "category": meta["category"],
            "custom": False,
            "default_motion": meta["default_motion"],
            "default_vehicle": meta["default_vehicle"],
            "default_weather": meta["default_weather"],
            "default_fx": meta.get("default_fx", "auto"),
            "parallax": meta["parallax"],
        })
    os.makedirs(BG_DIR, exist_ok=True)
    for fn in sorted(os.listdir(BG_DIR)):
        low = fn.lower()
        if not low.endswith((".png", ".jpg", ".jpeg", ".webp")):
            continue
        stem = os.path.splitext(fn)[0]
        bid = f"custom:{stem}"
        meta = {}
        meta_path = os.path.join(BG_DIR, stem + ".json")
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        out.append({
            "id": bid,
            "label": meta.get("label") or stem.replace("_", " ").title(),
            "category": "Custom / AI",
            "custom": True,
            "file": fn,
            "default_motion": meta.get("default_motion", "static"),
            "default_vehicle": meta.get("default_vehicle", "none"),
            "default_weather": meta.get("default_weather", "clear"),
            "default_fx": meta.get("default_fx", "auto"),
            "parallax": True,
            "prompt": meta.get("prompt", ""),
        })
    return out


def resolve_custom_bg_path(bg_id):
    if not (bg_id or "").startswith("custom:"):
        return None
    stem = bg_id[7:]
    if not os.path.isdir(BG_DIR):
        return None
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        cand = os.path.join(BG_DIR, stem + ext)
        if os.path.isfile(cand):
            return cand
    return None


def save_custom_background(name, image_bytes, *, seamless=False, prompt="", default_motion="static"):
    """Save an uploaded PNG/JPG/WebP image into `backgrounds/` with sidecar metadata."""
    os.makedirs(BG_DIR, exist_ok=True)
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Uploaded file could not be read as a valid image.")
    slug = _slug(name)
    out_png = os.path.join(BG_DIR, f"{slug}.png")
    cv2.imwrite(out_png, img)
    meta = {
        "label": (name or slug).strip(),
        "seamless": bool(seamless),
        "default_motion": default_motion or ("drive_right" if seamless else "static"),
        "default_vehicle": "none",
        "default_weather": "clear",
        "prompt": prompt or "",
    }
    with open(os.path.join(BG_DIR, f"{slug}.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return {
        "id": f"custom:{slug}",
        "label": meta["label"],
        "category": "Custom / AI",
        "custom": True,
        "file": f"{slug}.png",
        "default_motion": meta["default_motion"],
    }


def build_bg_prompt(description, mood="daylight", indoor_outdoor="outdoor", seamless=False, aspect="16:9"):
    """Create an optimized AI image generation prompt for a Cinema V2 backdrop."""
    desc = (description or "Cozy urban Indian tea stall outside an office building").strip()
    motion_note = (
        "Wide panoramic 21:9 horizontal composition designed for smooth seamless left-to-right parallax camera scrolling, "
        "continuous flat ground road/path across the entire bottom third, consistent horizon height across left and right edges"
        if seamless
        else f"Crisp {aspect} wide establishing shot composition with open floor/ground space in the center-bottom foreground for 2D characters to stand, sit, or walk"
    )
    lighting = {
        "daylight": "bright sunny warm daylight colors, soft natural sky gradient",
        "night": "moody midnight blue sky, glowing warm streetlamps and subtle neon window lights",
        "sunset": "golden hour warm amber and coral sky gradient, long soft shadows",
        "cozy_indoor": "warm inviting interior tungsten lighting, clean soft shadows",
        "dramatic": "cinematic rim-lit contrast, atmospheric depth",
    }.get(mood, "clean balanced cartoon lighting")
    env_tag = "indoor interior architectural set" if indoor_outdoor == "indoor" else "outdoor environment scenery"
    return (
        f"2D vector animation background illustration of {desc}, {env_tag}. "
        f"Style: clean modern flat-shaded 2D animated series background (like a crisp comedy show set), smooth bold shapes, subtle gradients, clean outlines, vibrant cohesive palette. "
        f"Lighting: {lighting}. "
        f"Framing: {motion_note}. "
        f"CRITICAL RULES: Completely empty stage — NO people, NO humans, NO cartoon characters, NO animals, NO text or watermarks anywhere in the image."
    )


def _rect(img, x0, y0, x1, y1, color, thick=-1):
    cv2.rectangle(img, (int(x0), int(y0)), (int(x1), int(y1)), color, thick, cv2.LINE_AA if thick > 0 else cv2.LINE_8)


def _round_box(img, x0, y0, x1, y1, r, color):
    x0, y0, x1, y1, r = int(x0), int(y0), int(x1), int(y1), max(1, int(r))
    if x1 <= x0 or y1 <= y0:
        return
    r = min(r, max(1, (x1 - x0) // 2), max(1, (y1 - y0) // 2))
    cv2.rectangle(img, (x0 + r, y0), (x1 - r, y1), color, -1)
    cv2.rectangle(img, (x0, y0 + r), (x1, y1 - r), color, -1)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
        cv2.circle(img, (cx, cy), r, color, -1, cv2.LINE_AA)


def _blend_rgba(dst_bgr, overlay_bgra):
    if overlay_bgra is None:
        return dst_bgr
    al_u8 = overlay_bgra[:, :, 3]
    row_nz = np.flatnonzero(np.any(al_u8, axis=1))
    if not len(row_nz):
        return dst_bgr
    y0, y1 = int(row_nz[0]), int(row_nz[-1]) + 1
    out = dst_bgr.copy()
    a = al_u8[y0:y1, :, None].astype(np.float32) * (1.0 / 255.0)
    blended = out[y0:y1].astype(np.float32) * (1.0 - a) + overlay_bgra[y0:y1, :, :3].astype(np.float32) * a
    out[y0:y1] = np.clip(blended, 0, 255).astype(np.uint8)
    return out


def _shift_x(arr, dx_px):
    """Wrap-shift image horizontally by dx_px (positive shifts art right, negative shifts left)."""
    s = int(round(dx_px)) % arr.shape[1]
    if s == 0:
        return arr
    return np.roll(arr, s, axis=1)


def _make_sky_strip(rw, rh, top_bgr, bot_bgr, stars=False, clouds=True, night_moon=False):
    yy = np.linspace(0.0, 1.0, rh, dtype=np.float32)[:, None, None]
    sky = np.array(top_bgr, np.float32) * (1.0 - yy) + np.array(bot_bgr, np.float32) * yy
    img = np.broadcast_to(sky, (rh, rw, 3)).astype(np.uint8).copy()
    sx, sy = rw / 1920.0, rh / 1080.0
    rng = np.random.RandomState(17)
    if stars:
        for _ in range(70):
            x = int(rng.uniform(0, rw))
            y = int(rng.uniform(0, rh * 0.52))
            rad = 1 if rng.rand() < 0.75 else 2
            cv2.circle(img, (x, y), rad, (220, 232, 255), -1, cv2.LINE_AA)
    if night_moon:
        cv2.circle(img, (int(0.80 * rw), int(0.18 * rh)), int(44 * min(sx, sy)), (220, 240, 255), -1, cv2.LINE_AA)
        cv2.circle(img, (int(0.80 * rw + 14 * sx), int(0.18 * rh - 8 * sy)), int(38 * min(sx, sy)), tuple(int(c) for c in img[int(0.18 * rh), int(0.80 * rw)]), -1, cv2.LINE_AA)
    if clouds:
        c_col = (242, 246, 252) if not stars else (72, 74, 96)
        for cx_f, cy_f, cw_f in ((0.15, 0.16, 1.0), (0.45, 0.24, 0.8), (0.76, 0.14, 1.15), (0.94, 0.22, 0.7)):
            cx, cy = int(cx_f * rw), int(cy_f * rh)
            for ox, oy, rad in ((-48, 8, 28), (0, -6, 38), (48, 8, 26)):
                cv2.circle(img, ((cx + int(ox * sx * cw_f)) % rw, cy + int(oy * sy * cw_f)), int(rad * min(sx, sy) * cw_f), c_col, -1, cv2.LINE_AA)
    return img


def _build_parallax_layers(scene_name, rw, rh):
    """Build tileable parallax strips `(sky_bgr, far_bgra, mid_bgra, ground_bgr, y_horizon, cabin_bgra)`."""
    sx, sy = rw / 1920.0, rh / 1080.0
    m = min(sx, sy)
    rng = np.random.RandomState(int(hashlib.md5(scene_name.encode()).hexdigest()[:8], 16) % 100000)

    far = np.zeros((rh, rw, 4), np.uint8)
    mid = np.zeros((rh, rw, 4), np.uint8)
    ground = np.zeros((rh, rw, 4), np.uint8)
    cabin = None

    if scene_name in ("highway_drive", "highway_night", "train_window", "city_street"):
        night = scene_name == "highway_night"
        if night:
            sky = _make_sky_strip(rw, rh, (26, 18, 12), (62, 40, 32), stars=True, clouds=True, night_moon=True)
            hill_c = (48, 36, 30, 255)
            bld_cols = [(52, 42, 38, 255), (64, 48, 42, 255), (44, 34, 34, 255)]
            tree_c = (42, 58, 32, 255)
            road_c = (40, 38, 36, 255)
            line_c = (180, 210, 235, 255)
        else:
            sky = _make_sky_strip(rw, rh, (238, 194, 138), (245, 232, 212), stars=False, clouds=True)
            hill_c = (158, 174, 136, 255)
            bld_cols = [(168, 152, 136, 255), (150, 138, 146, 255), (144, 162, 168, 255)]
            tree_c = (56, 126, 62, 255)
            road_c = (66, 64, 62, 255)
            line_c = (110, 210, 248, 255)

        y_h = int(0.64 * rh)
        # Far rolling hills + city skyline
        pts_hill = [(0, y_h)]
        for i in range(0, 17):
            px = int(i * rw / 16)
            py = y_h - int((45 + 38 * math.sin(i * 0.9 + 0.4) + rng.uniform(-12, 12)) * sy)
            pts_hill.append((px, py))
        pts_hill.append((rw, y_h))
        cv2.fillPoly(far, [np.array(pts_hill, np.int32)], hill_c)

        # Distant buildings spanning seamlessly
        bx = 0
        while bx < rw:
            bw = int(rng.uniform(75, 138) * sx)
            bh = int(rng.uniform(90, 230) * sy)
            col = bld_cols[int(rng.randint(0, len(bld_cols)))]
            x1 = min(rw, bx + bw)
            _rect(far, bx, y_h - bh, x1, y_h, col)
            if x1 - bx > int(34 * sx):
                for wy in range(y_h - bh + int(18 * sy), y_h - int(22 * sy), int(26 * sy)):
                    for wx in range(bx + int(12 * sx), x1 - int(14 * sx), int(20 * sx)):
                        lit = night and rng.rand() < 0.65
                        wc = (120, 215, 252, 255) if lit else (112, 132, 150, 255) if not night else (62, 54, 52, 255)
                        _rect(far, wx, wy, wx + int(10 * sx), wy + int(14 * sy), wc)
            bx += bw + int(rng.uniform(8, 28) * sx)

        # Mid layer: passing trees, light poles, shops/bushes
        for k in range(7):
            tx = int((k + 0.35) * rw / 7)
            tw = int((68 + (k % 3) * 16) * sx)
            ty = y_h - int(10 * sy)
            if scene_name == "city_street" and k % 2 == 0:
                sh_col = [(130, 162, 210, 255), (170, 136, 128, 255), (122, 178, 152, 255)][k % 3]
                _rect(mid, tx - tw, y_h - int(190 * sy), tx + tw, ty + int(16 * sy), sh_col)
                _rect(mid, tx - tw + int(12 * sx), y_h - int(140 * sy), tx + tw - int(12 * sx), y_h - int(24 * sy), (185, 224, 240, 255))
                _rect(mid, tx - tw - int(4 * sx), y_h - int(198 * sy), tx + tw + int(4 * sx), y_h - int(172 * sy), (60, 82, 190, 255))
            else:
                # Trunk + fluffy layered canopy
                _rect(mid, tx - int(9 * sx), ty - int(84 * sy), tx + int(9 * sx), ty + int(12 * sy), (52, 68, 96, 255))
                cv2.circle(mid, (tx, ty - int(108 * sy)), int(52 * m), tree_c, -1, cv2.LINE_AA)
                cv2.circle(mid, (tx - int(32 * sx), ty - int(88 * sy)), int(38 * m), tree_c, -1, cv2.LINE_AA)
                cv2.circle(mid, (tx + int(32 * sx), ty - int(88 * sy)), int(38 * m), tree_c, -1, cv2.LINE_AA)

            # Streetlight / overhead pole
            px = int((k + 0.8) * rw / 7) % rw
            pole_top = y_h - int(250 * sy) if scene_name != "train_window" else y_h - int(290 * sy)
            _rect(mid, px - int(4 * sx), pole_top, px + int(4 * sx), y_h + int(8 * sy), (78, 84, 92, 255))
            if scene_name == "train_window":
                _rect(mid, px, pole_top, px + int(40 * sx), pole_top + int(7 * sy), (78, 84, 92, 255))
            elif night:
                cv2.circle(mid, (px + int(14 * sx), pole_top + int(14 * sy)), int(14 * m), (140, 230, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(mid, (px + int(14 * sx), pole_top + int(14 * sy)), int(44 * m), (120, 210, 255, 68), -1, cv2.LINE_AA)
            else:
                _round_box(mid, px - int(6 * sx), pole_top, px + int(28 * sx), pole_top + int(12 * sy), int(5 * m), (210, 232, 248, 255))

        # Ground strip: curb/grass verge + asphalt road + dashed center stripe
        _rect(ground, 0, y_h, rw, int(y_h + 36 * sy), (62, 114, 62, 255) if not night else (36, 48, 36, 255))
        _rect(ground, 0, int(y_h + 26 * sy), rw, rh, road_c)
        _rect(ground, 0, int(y_h + 24 * sy), rw, int(y_h + 34 * sy), (138, 146, 152, 255))
        if scene_name == "train_window":
            # Ballast sleepers rushing below window sill
            _rect(ground, 0, int(y_h + 26 * sy), rw, rh, (58, 56, 62, 255))
            for kx in range(0, rw, int(72 * sx)):
                _rect(ground, kx, int(y_h + 50 * sy), kx + int(42 * sx), int(y_h + 70 * sy), (82, 74, 66, 255))
        else:
            dy = int(0.82 * rh)
            for dx in range(0, rw, int(180 * sx)):
                _rect(ground, dx, dy, dx + int(95 * sx), dy + int(14 * sy), line_c)

        if scene_name == "train_window":
            # Interior coach surround with two large panoramic windows (alpha = 0 inside panes!)
            cabin = np.zeros((rh, rw, 4), np.uint8)
            wall_col = (146, 134, 122, 255)
            trim_col = (94, 86, 82, 255)
            # Top luggage overhead + lower cabin wall below window sill
            win_y0, win_y1 = int(0.14 * rh), int(0.62 * rh)
            _rect(cabin, 0, 0, rw, win_y0, wall_col)
            _rect(cabin, 0, win_y1, rw, rh, wall_col)
            # Lower seat backs / blue cushion trim
            _rect(cabin, 0, int(0.64 * rh), rw, int(0.67 * rh), trim_col)
            _rect(cabin, int(0.06 * rw), int(0.72 * rh), int(0.28 * rw), int(0.96 * rh), (136, 90, 56, 255))
            _rect(cabin, int(0.72 * rw), int(0.72 * rh), int(0.94 * rw), int(0.96 * rh), (136, 90, 56, 255))
            # Side & center mullions framing windows
            _rect(cabin, 0, win_y0, int(0.06 * rw), win_y1, wall_col)
            _rect(cabin, int(0.94 * rw), win_y0, rw, win_y1, wall_col)
            _rect(cabin, int(0.47 * rw), win_y0, int(0.53 * rw), win_y1, wall_col)
            for wx0, wx1 in ((int(0.06 * rw), int(0.47 * rw)), (int(0.53 * rw), int(0.94 * rw))):
                cv2.rectangle(cabin, (wx0, win_y0), (wx1, win_y1), trim_col, max(4, int(10 * m)), cv2.LINE_AA)
                # Subtle diagonal window glare
                cv2.line(cabin, (wx0 + int(30 * sx), win_y0 + int(20 * sy)), (wx0 + int(110 * sx), win_y1 - int(20 * sy)), (255, 255, 255, 28), max(4, int(14 * m)), cv2.LINE_AA)
            # Top overhead metal rail
            _rect(cabin, 0, int(0.08 * rh), rw, int(0.10 * rh), (195, 200, 208, 255))

        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": cabin, "y_h": y_h / float(rh)}

    if scene_name in ("park_jog", "beach", "train_platform", "rooftop_night"):
        night = scene_name == "rooftop_night"
        if scene_name == "rooftop_night":
            sky = _make_sky_strip(rw, rh, (24, 16, 12), (56, 34, 28), stars=True, clouds=True, night_moon=True)
            y_h = int(0.68 * rh)
            for bx in range(0, rw, int(140 * sx)):
                bh = int(rng.uniform(140, 290) * sy)
                _rect(far, bx, y_h - bh, bx + int(115 * sx), y_h, (46, 36, 34, 255))
                for wy in range(y_h - bh + int(20 * sy), y_h - int(20 * sy), int(28 * sy)):
                    for wx in range(bx + int(14 * sx), bx + int(100 * sx), int(24 * sx)):
                        if rng.rand() < 0.55:
                            _rect(far, wx, wy, wx + int(10 * sx), wy + int(14 * sy), (130, 215, 255, 255))
            # Railing & string festoon lights
            _rect(mid, 0, int(0.60 * rh), rw, int(0.615 * rh), (72, 76, 86, 255))
            for rx in range(int(40 * sx), rw, int(140 * sx)):
                _rect(mid, rx, int(0.60 * rh), rx + int(8 * sx), y_h, (64, 68, 78, 255))
            for lx in range(int(60 * sx), rw, int(120 * sx)):
                cv2.circle(mid, (lx, int(0.16 * rh + 18 * math.sin(lx * 0.02) * sy)), int(9 * m), (140, 232, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(mid, (lx, int(0.16 * rh + 18 * math.sin(lx * 0.02) * sy)), int(28 * m), (110, 210, 255, 70), -1, cv2.LINE_AA)
            _rect(ground, 0, y_h, rw, rh, (56, 54, 58, 255))
        elif scene_name == "beach":
            sky = _make_sky_strip(rw, rh, (240, 198, 128), (242, 236, 210), stars=False, clouds=True)
            y_h = int(0.56 * rh)
            _rect(far, 0, y_h, rw, int(0.70 * rh), (205, 162, 68, 255))
            _rect(far, 0, int(0.69 * rh), rw, int(0.715 * rh), (246, 246, 240, 255))
            for px in (int(0.18 * rw), int(0.84 * rw)):
                _rect(mid, px - int(10 * sx), int(0.32 * rh), px + int(10 * sx), int(0.74 * rh), (62, 86, 118, 255))
                for ang in (-150, -110, -70, -25, 20):
                    r = math.radians(ang)
                    cv2.ellipse(mid, (px + int(48 * math.cos(r) * sx), int(0.32 * rh) + int(26 * math.sin(r) * sy)), (int(66 * m), int(20 * m)), ang * 0.4, 0, 360, (58, 146, 72, 255), -1, cv2.LINE_AA)
            _rect(ground, 0, int(0.70 * rh), rw, rh, (152, 214, 244, 255))
        elif scene_name == "train_platform":
            sky = _make_sky_strip(rw, rh, (226, 194, 152), (242, 232, 222), stars=False, clouds=True)
            y_h = int(0.66 * rh)
            _rect(far, 0, y_h - int(22 * sy), rw, y_h, (94, 112, 92, 255))
            # Station iron canopy + hanging clock + signboard
            _rect(mid, 0, int(0.06 * rh), rw, int(0.14 * rh), (66, 78, 96, 255))
            for px in (int(0.15 * rw), int(0.5 * rw), int(0.85 * rw)):
                _rect(mid, px - int(10 * sx), int(0.14 * rh), px + int(10 * sx), y_h, (76, 86, 98, 255))
            _round_box(mid, int(0.38 * rw), int(0.18 * rh), int(0.62 * rw), int(0.28 * rh), int(8 * m), (66, 190, 246, 255))
            _rect(ground, 0, y_h, rw, rh, (124, 126, 132, 255))
            _rect(ground, 0, y_h, rw, int(y_h + 18 * sy), (48, 206, 248, 255))
        else:  # park_jog
            sky = _make_sky_strip(rw, rh, (240, 198, 136), (246, 234, 216), stars=False, clouds=True)
            y_h = int(0.65 * rh)
            cv2.fillPoly(far, [np.array([[0, y_h], [int(0.25 * rw), int(0.50 * rh)], [int(0.58 * rw), int(0.55 * rh)], [int(0.86 * rw), int(0.49 * rh)], [rw, int(0.56 * rh)], [rw, y_h]], np.int32)], (98, 162, 102, 255))
            for k in range(6):
                tx = int((k + 0.4) * rw / 6)
                _rect(mid, tx - int(9 * sx), y_h - int(76 * sy), tx + int(9 * sx), y_h + int(8 * sy), (58, 78, 110, 255))
                cv2.circle(mid, (tx, y_h - int(102 * sy)), int(52 * m), (58, 138, 66, 255), -1, cv2.LINE_AA)
                if k % 2 == 1:
                    bx = int((tx + int(130 * sx)) % rw)
                    _rect(mid, bx - int(46 * sx), y_h - int(36 * sy), bx + int(46 * sx), y_h - int(18 * sy), (74, 112, 152, 255))
                    _rect(mid, bx - int(40 * sx), y_h - int(18 * sy), bx - int(32 * sx), y_h + int(8 * sy), (56, 62, 70, 255))
                    _rect(mid, bx + int(32 * sx), y_h - int(18 * sy), bx + int(40 * sx), y_h + int(8 * sy), (56, 62, 70, 255))
            _rect(ground, 0, y_h, rw, rh, (72, 156, 82, 255))
            _rect(ground, 0, int(0.70 * rh), rw, int(0.92 * rh), (112, 128, 158, 255))

        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": y_h / float(rh)}

    # Classic & new indoor rooms: preserve foreground room props (`fg`) so desks/tables frame actors with 2.5D depth
    if scene_name in ("living_room", "office", "cafe", "phone_call", "stage"):
        base, _light, mid_f, fg_f = _build_base_scene("cafe" if scene_name == "stage" else scene_name, rw, rh)
        sky = np.clip(base, 0, 255).astype(np.uint8)
        mid_u8 = np.clip(np.dstack([mid_f[:, :, :3], mid_f[:, :, 3:4] * 255.0]), 0, 255).astype(np.uint8)
        fg_u8 = np.clip(np.dstack([fg_f[:, :, :3], fg_f[:, :, 3:4] * 255.0]), 0, 255).astype(np.uint8)
        if scene_name == "office":
            # Add wall clock right + subtle skyline outside partition for richer office storytelling
            cv2.circle(sky, (int(0.86 * rw), int(0.20 * rh)), max(12, int(34 * min(sx, sy))), (240, 242, 246), -1, cv2.LINE_AA)
            cv2.circle(sky, (int(0.86 * rw), int(0.20 * rh)), max(12, int(34 * min(sx, sy))), (52, 58, 66), max(2, int(4 * min(sx, sy))), cv2.LINE_AA)
            cv2.line(sky, (int(0.86 * rw), int(0.20 * rh)), (int(0.86 * rw), int(0.20 * rh - 20 * sy)), (42, 46, 54), max(2, int(3 * min(sx, sy))), cv2.LINE_AA)
            cv2.line(sky, (int(0.86 * rw), int(0.20 * rh)), (int(0.86 * rw + 14 * sx), int(0.20 * rh + 6 * sy)), (210, 64, 64), max(2, int(2.5 * min(sx, sy))), cv2.LINE_AA)
        return {"sky": sky, "far": far, "mid": mid_u8, "ground": ground, "fg": fg_u8, "cabin": None, "y_h": 0.68}

    if scene_name == "bedroom":
        sky = _make_sky_strip(rw, rh, (108, 92, 118), (82, 72, 92), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (84, 98, 128), (54, 64, 86), n_planks=12, sheen_cx=0.52)
        _rect(sky, 0, int(0.665 * rh), rw, int(0.68 * rh), (138, 146, 162))
        # Night window + stars
        _rect(sky, int(0.72 * rw), int(0.14 * rh), int(0.90 * rw), int(0.44 * rh), (54, 34, 24))
        cv2.rectangle(sky, (int(0.72 * rw), int(0.14 * rh)), (int(0.90 * rw), int(0.44 * rh)), (168, 174, 186), max(4, int(6 * m)))
        # Wide bed silhouette across mid lower half for sleep pose!
        _round_box(mid, int(0.22 * rw), int(0.46 * rh), int(0.78 * rw), int(0.66 * rh), int(12 * m), (78, 98, 134, 255))
        _round_box(mid, int(0.24 * rw), int(0.59 * rh), int(0.76 * rw), int(0.78 * rh), int(10 * m), (192, 206, 224, 255))
        _round_box(mid, int(0.27 * rw), int(0.55 * rh), int(0.39 * rw), int(0.63 * rh), int(12 * m), (236, 242, 248, 255))
        _round_box(mid, int(0.40 * rw), int(0.60 * rh), int(0.76 * rw), int(0.79 * rh), int(10 * m), (168, 128, 210, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "kitchen":
        sky = _make_sky_strip(rw, rh, (210, 216, 224), (186, 198, 208), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (174, 184, 198), (130, 142, 156), n_planks=10, sheen_cx=0.50)
        _rect(mid, int(0.06 * rw), int(0.38 * rh), int(0.26 * rw), int(0.76 * rh), (206, 212, 218, 255))
        _rect(mid, int(0.28 * rw), int(0.50 * rh), int(0.94 * rw), int(0.75 * rh), (120, 146, 172, 255))
        _rect(mid, int(0.27 * rw), int(0.48 * rh), int(0.95 * rw), int(0.51 * rh), (235, 238, 242, 255))
        _rect(mid, int(0.32 * rw), int(0.14 * rh), int(0.88 * rw), int(0.30 * rh), (112, 136, 162, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "classroom":
        sky = _make_sky_strip(rw, rh, (192, 206, 216), (176, 192, 204), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (128, 150, 178), (88, 106, 128), n_planks=12, sheen_cx=0.50)
        sky = D25.add_sunbeams(sky, [(0.05 * rw, 0.12 * rh, 0.35 * rw, rh, 0.25 * rw)], intensity=0.10)
        _rect(mid, int(0.18 * rw), int(0.14 * rh), int(0.82 * rw), int(0.50 * rh), (58, 92, 52, 255))
        cv2.rectangle(mid, (int(0.18 * rw), int(0.14 * rh)), (int(0.82 * rw), int(0.50 * rh)), (74, 112, 154, 255), max(6, int(10 * m)))
        cv2.circle(mid, (int(0.90 * rw), int(0.20 * rh)), int(38 * m), (242, 244, 246, 255), -1, cv2.LINE_AA)
        # Classroom front desk row in foreground depth plane
        fg_cls = np.zeros((rh, rw, 4), np.uint8)
        _rect(fg_cls, int(0.10 * rw), int(0.86 * rh), int(0.90 * rw), rh, (92, 68, 48, 255))
        _rect(fg_cls, int(0.08 * rw), int(0.84 * rh), int(0.92 * rw), int(0.87 * rh), (128, 96, 68, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "fg": fg_cls, "cabin": None, "y_h": 0.68}

    if scene_name == "hospital":
        sky = _make_sky_strip(rw, rh, (230, 236, 230), (212, 224, 214), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (204, 214, 210), (164, 176, 172), n_planks=10, sheen_cx=0.50)
        _rect(mid, int(0.08 * rw), int(0.10 * rh), int(0.24 * rw), int(0.72 * rh), (186, 214, 184, 255))
        _rect(mid, int(0.74 * rw), int(0.22 * rh), int(0.92 * rw), int(0.42 * rh), (42, 46, 48, 255))
        _round_box(mid, int(0.26 * rw), int(0.56 * rh), int(0.74 * rw), int(0.75 * rh), int(10 * m), (235, 240, 244, 255))
        # Subtle red medical cross emblem on wall
        _rect(mid, int(0.485 * rw), int(0.14 * rh), int(0.515 * rw), int(0.26 * rh), (72, 72, 220, 255))
        _rect(mid, int(0.455 * rw), int(0.18 * rh), int(0.545 * rw), int(0.22 * rh), (72, 72, 220, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "courtroom":
        sky = _make_sky_strip(rw, rh, (72, 86, 116), (56, 68, 96), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (72, 92, 132), (42, 56, 82), n_planks=12, sheen_cx=0.50)
        _rect(mid, int(0.22 * rw), int(0.46 * rh), int(0.78 * rw), int(0.74 * rh), (64, 92, 134, 255))
        _rect(mid, int(0.20 * rw), int(0.43 * rh), int(0.80 * rw), int(0.47 * rh), (84, 118, 168, 255))
        _round_box(mid, int(0.44 * rw), int(0.15 * rh), int(0.56 * rw), int(0.32 * rh), int(14 * m), (82, 168, 212, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "garden_patio":
        sky = _make_sky_strip(rw, rh, (242, 206, 140), (248, 238, 218), stars=False, clouds=True)
        y_h = int(0.64 * rh)
        cv2.fillPoly(far, [np.array([[0, y_h], [int(0.3 * rw), int(0.48 * rh)], [int(0.65 * rw), int(0.52 * rh)], [rw, int(0.49 * rh)], [rw, y_h]], np.int32)], (104, 174, 108, 255))
        # Picket fence + blooming colorful flower bushes
        _rect(mid, 0, int(0.54 * rh), rw, int(0.56 * rh), (242, 242, 238, 255))
        for fx in range(int(20 * sx), rw, int(64 * sx)):
            _rect(mid, fx, int(0.46 * rh), fx + int(22 * sx), y_h, (244, 244, 240, 255))
        for bx in range(int(70 * sx), rw, int(190 * sx)):
            cv2.circle(mid, (bx, y_h - int(22 * sy)), int(44 * m), (66, 150, 74, 255), -1, cv2.LINE_AA)
            for dx_f, dy_f, col_f in ((-18, -26, (92, 126, 248)), (14, -18, (88, 216, 248)), (0, -34, (218, 128, 242))):
                cv2.circle(mid, (bx + int(dx_f * sx), y_h + int(dy_f * sy)), max(4, int(8 * m)), (*col_f, 255), -1, cv2.LINE_AA)
        _rect(ground, 0, y_h, rw, rh, (78, 166, 84, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.64}

    if scene_name == "wedding_mandap":
        sky = _make_sky_strip(rw, rh, (124, 96, 178), (156, 138, 232), stars=False, clouds=True)
        D25.add_perspective_floor(sky, int(0.68 * rh), (62, 54, 138), (40, 34, 96), n_planks=10, sheen_cx=0.50)
        # Decorative red/gold pillars + marigold garland drapes + warm fairy arch
        for px in (int(0.16 * rw), int(0.84 * rw)):
            _rect(mid, px - int(22 * sx), int(0.08 * rh), px + int(22 * sx), int(0.70 * rh), (68, 52, 174, 255))
            _rect(mid, px - int(26 * sx), int(0.10 * rh), px + int(26 * sx), int(0.16 * rh), (82, 198, 248, 255))
        for k in range(18):
            gx = int((0.16 + 0.68 * (k / 17.0)) * rw)
            gy_g = int((0.14 + 0.08 * math.sin(math.pi * k / 17.0)) * rh)
            cv2.circle(mid, (gx, gy_g), max(7, int(18 * m)), (68, 176, 248, 255) if k % 2 == 0 else (56, 136, 246, 255), -1, cv2.LINE_AA)
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "dhaba_roadside":
        sky = _make_sky_strip(rw, rh, (148, 128, 198), (168, 166, 238), stars=False, clouds=True)
        y_h = int(0.64 * rh)
        cv2.fillPoly(far, [np.array([[0, y_h], [int(0.28 * rw), int(0.50 * rh)], [int(0.72 * rw), int(0.52 * rh)], [rw, int(0.49 * rh)], [rw, y_h]], np.int32)], (78, 94, 82, 255))
        # Rustic bamboo shack awning + glowing lantern + chai kettle stove
        _rect(mid, int(0.12 * rw), int(0.12 * rh), int(0.88 * rw), int(0.24 * rh), (58, 118, 210, 255))
        for px in (int(0.16 * rw), int(0.84 * rw)):
            _rect(mid, px - int(8 * sx), int(0.22 * rh), px + int(8 * sx), y_h, (66, 94, 124, 255))
        _rect(ground, 0, y_h, rw, rh, (92, 108, 126, 255))
        fg_dh = np.zeros((rh, rw, 4), np.uint8)
        _round_box(fg_dh, int(0.70 * rw), int(0.78 * rh), int(0.92 * rw), rh, int(10 * m), (78, 92, 118, 255))
        _round_box(fg_dh, int(0.75 * rw), int(0.70 * rh), int(0.85 * rw), int(0.80 * rh), int(14 * m), (196, 202, 212, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "fg": fg_dh, "cabin": None, "y_h": 0.64}

    if scene_name == "police_station":
        sky = _make_sky_strip(rw, rh, (174, 186, 196), (148, 162, 174), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (128, 136, 144), (92, 98, 106), n_planks=10, sheen_cx=0.50)
        # Jail bars left + notice board + wall clock + front wooden charge desk
        _rect(mid, int(0.06 * rw), int(0.18 * rh), int(0.30 * rw), int(0.68 * rh), (62, 66, 72, 255))
        for bx in range(int(0.09 * rw), int(0.29 * rw), int(0.036 * rw)):
            _rect(mid, bx, int(0.18 * rh), bx + max(3, int(6 * sx)), int(0.68 * rh), (186, 194, 202, 255))
        _round_box(mid, int(0.42 * rw), int(0.16 * rh), int(0.70 * rw), int(0.38 * rh), int(8 * m), (132, 96, 62, 255))
        cv2.circle(mid, (int(0.86 * rw), int(0.22 * rh)), max(12, int(34 * m)), (240, 242, 246, 255), -1, cv2.LINE_AA)
        fg_pol = np.zeros((rh, rw, 4), np.uint8)
        _rect(fg_pol, int(0.14 * rw), int(0.84 * rh), int(0.86 * rw), rh, (66, 88, 126, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "fg": fg_pol, "cabin": None, "y_h": 0.68}

    if scene_name == "grocery_market":
        sky = _make_sky_strip(rw, rh, (240, 204, 146), (246, 236, 218), stars=False, clouds=True)
        y_h = int(0.66 * rh)
        for idx_s, sx0 in enumerate(range(int(0.06 * rw), int(0.86 * rw), int(0.28 * rw))):
            col_aw = (62, 134, 232) if idx_s % 2 == 0 else (76, 168, 86)
            _rect(mid, sx0, int(0.24 * rh), sx0 + int(0.22 * rw), int(0.35 * rh), (*col_aw, 255))
            _rect(mid, sx0 + int(0.01 * rw), int(0.35 * rh), sx0 + int(0.21 * rw), y_h, (88, 108, 134, 255))
            for cr_x in range(sx0 + int(0.03 * rw), sx0 + int(0.19 * rw), int(0.045 * rw)):
                cv2.circle(mid, (cr_x, int(0.56 * rh)), max(6, int(14 * m)), (64, 198, 244, 255) if cr_x % 2 == 0 else (68, 72, 224, 255), -1, cv2.LINE_AA)
        _rect(ground, 0, y_h, rw, rh, (108, 114, 124, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.66}

    if scene_name == "metro_station":
        sky = _make_sky_strip(rw, rh, (194, 202, 214), (168, 178, 192), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (168, 174, 184), (118, 124, 134), n_planks=12, sheen_cx=0.50)
        _rect(mid, int(0.12 * rw), int(0.16 * rh), int(0.88 * rw), int(0.26 * rh), (164, 86, 46, 255))
        _rect(mid, int(0.16 * rw), int(0.29 * rh), int(0.84 * rw), int(0.40 * rh), (232, 236, 242, 255))
        for dot_x in range(int(0.22 * rw), int(0.80 * rw), int(0.10 * rw)):
            cv2.circle(mid, (dot_x, int(0.345 * rh)), max(4, int(8 * m)), (64, 192, 92, 255), -1, cv2.LINE_AA)
        _rect(ground, 0, int(0.68 * rh), rw, int(0.71 * rh), (54, 214, 248, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "podcast_studio":
        sky = _make_sky_strip(rw, rh, (54, 34, 62), (34, 22, 42), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (48, 36, 56), (26, 20, 34), n_planks=10, sheen_cx=0.50)
        # Acoustic panels + warm neon rim strips + podcast table foreground
        for px in range(int(0.12 * rw), int(0.88 * rw), int(0.14 * rw)):
            _round_box(mid, px, int(0.16 * rh), px + int(0.11 * rw), int(0.56 * rh), int(8 * m), (68, 52, 78, 255))
        _rect(mid, int(0.40 * rw), int(0.12 * rh), int(0.60 * rw), int(0.20 * rh), (112, 54, 238, 255))
        fg_pod = np.zeros((rh, rw, 4), np.uint8)
        _rect(fg_pod, int(0.14 * rw), int(0.84 * rh), int(0.86 * rw), rh, (58, 44, 52, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "fg": fg_pod, "cabin": None, "y_h": 0.68}

    if scene_name == "elevator":
        sky = _make_sky_strip(rw, rh, (156, 162, 170), (126, 132, 142), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.70 * rh), (108, 112, 120), (74, 78, 86), n_planks=8, sheen_cx=0.50)
        _rect(mid, int(0.22 * rw), int(0.14 * rh), int(0.78 * rw), int(0.70 * rh), (176, 182, 190, 255))
        cv2.line(mid, (int(0.50 * rw), int(0.14 * rh)), (int(0.50 * rw), int(0.70 * rh)), (68, 72, 78, 255), max(3, int(5 * m)))
        _round_box(mid, int(0.42 * rw), int(0.06 * rh), int(0.58 * rw), int(0.13 * rh), int(6 * m), (36, 40, 44, 255))
        _rect(mid, int(0.81 * rw), int(0.32 * rh), int(0.88 * rw), int(0.52 * rh), (56, 60, 68, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.70}

    if scene_name == "mall_atrium":
        sky = _make_sky_strip(rw, rh, (236, 226, 212), (218, 212, 206), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (222, 216, 208), (174, 170, 164), n_planks=14, sheen_cx=0.50)
        _rect(mid, int(0.06 * rw), int(0.16 * rh), int(0.94 * rw), int(0.38 * rh), (178, 198, 214, 170))
        _rect(mid, int(0.06 * rw), int(0.36 * rh), int(0.94 * rw), int(0.39 * rh), (124, 132, 144, 255))
        for wx in (int(0.12 * rw), int(0.40 * rw), int(0.68 * rw)):
            _round_box(mid, wx, int(0.44 * rh), wx + int(0.20 * rw), int(0.66 * rh), int(8 * m), (194, 224, 240, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "barber_salon":
        sky = _make_sky_strip(rw, rh, (226, 222, 212), (204, 200, 192), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (196, 194, 188), (150, 148, 144), n_planks=12, sheen_cx=0.50)
        for mx in (int(0.16 * rw), int(0.56 * rw)):
            _round_box(mid, mx, int(0.14 * rh), mx + int(0.28 * rw), int(0.52 * rh), int(10 * m), (236, 232, 218, 255))
            cv2.rectangle(mid, (mx, int(0.14 * rh)), (mx + int(0.28 * rw), int(0.52 * rh)), (74, 62, 54, 255), max(4, int(8 * m)))
        _round_box(mid, int(0.88 * rw), int(0.22 * rh), int(0.93 * rw), int(0.48 * rh), int(8 * m), (66, 78, 218, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "gym":
        sky = _make_sky_strip(rw, rh, (86, 88, 96), (62, 66, 74), stars=False, clouds=False)
        D25.add_perspective_floor(sky, int(0.68 * rh), (58, 58, 66), (36, 36, 42), n_planks=10, sheen_cx=0.50)
        # Large wall mirrors + dumbbell rack
        _rect(mid, int(0.12 * rw), int(0.14 * rh), int(0.88 * rw), int(0.58 * rh), (156, 168, 180, 120))
        _rect(mid, int(0.08 * rw), int(0.58 * rh), int(0.32 * rw), int(0.72 * rh), (44, 48, 54, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.68}

    if scene_name == "airport":
        sky = _make_sky_strip(rw, rh, (236, 198, 146), (242, 232, 218), stars=False, clouds=True)
        y_h = int(0.62 * rh)
        _rect(far, 0, int(0.58 * rh), rw, int(0.66 * rh), (138, 144, 152, 255))
        # Distant airplane silhouette on tarmac
        cv2.ellipse(far, (int(0.68 * rw), int(0.54 * rh)), (int(110 * sx), int(18 * sy)), 0, 0, 360, (236, 240, 244, 255), -1, cv2.LINE_AA)
        cv2.fillPoly(far, [np.array([[int(0.76 * rw), int(0.54 * rh)], [int(0.82 * rw), int(0.45 * rh)], [int(0.79 * rw), int(0.54 * rh)]], np.int32)], (72, 110, 210, 255))
        for wx in range(int(0.18 * rw), int(0.9 * rw), int(0.24 * rw)):
            _rect(mid, wx, int(0.06 * rh), wx + int(10 * sx), int(0.66 * rh), (88, 96, 108, 255))
        _rect(ground, 0, y_h, rw, rh, (186, 194, 206, 255))
        return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.66}

    # Custom uploaded background `custom:<slug>` or fallback
    cpath = resolve_custom_bg_path(scene_name)
    if cpath:
        raw = cv2.imread(cpath, cv2.IMREAD_COLOR)
        if raw is not None:
            ch, cw = raw.shape[:2]
            scale = max(rw / float(cw), rh / float(ch))
            nw, nh = max(rw, int(round(cw * scale))), max(rh, int(round(ch * scale)))
            rs = cv2.resize(raw, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
            x0, y0 = (nw - rw) // 2, (nh - rh) // 2
            sky = rs[y0:y0 + rh, x0:x0 + rw].copy()
            return {"sky": sky, "far": far, "mid": mid, "ground": ground, "cabin": None, "y_h": 0.70, "custom_raw": rs}

    return _build_parallax_layers("city_street", rw, rh)


class ParallaxWorld:
    """Fast stateful world renderer supporting scrolling backgrounds, vehicles & weather."""

    def __init__(self, scene_name, rw, rh):
        self.scene_name = scene_name
        self.rw = rw
        self.rh = rh
        self.layers = _build_parallax_layers(scene_name, rw, rh)
        self._static_cache = {}
        self._fg_roi = None
        fg = self.layers.get("fg")
        if fg is not None:
            rx, ry, rw_bb, rh_bb = cv2.boundingRect(fg[:, :, 3])
            if rw_bb > 0 and rh_bb > 0:
                crop = fg[ry:ry + rh_bb, rx:rx + rw_bb]
                al = crop[:, :, 3:4].astype(np.float32) * (1.0 / 255.0)
                fg_f = np.empty((rh_bb, rw_bb, 4), dtype=np.float32)
                fg_f[:, :, :3] = crop[:, :, :3].astype(np.float32) * al
                fg_f[:, :, 3:4] = al
                self._fg_roi = (fg_f, rx, ry)
        rng = np.random.RandomState(99)
        self._rain_seeds = [(rng.uniform(0, rw), rng.uniform(0, rh), rng.uniform(0.6, 1.35)) for _ in range(85)]
        self._bfly_seeds = [
            (rng.uniform(0.10 * rw, 0.90 * rw), rng.uniform(0.18 * rh, 0.62 * rh), rng.uniform(0.0, 6.28), rng.uniform(0.8, 1.35),
             [(70, 184, 255), (242, 198, 68), (218, 118, 248), (112, 232, 178)][k % 4])
            for k in range(6)
        ]
        self._dust_seeds = [(rng.uniform(0.08 * rw, 0.92 * rw), rng.uniform(0.12 * rh, 0.78 * rh), rng.uniform(0.0, 6.28)) for _ in range(18)]

    def compose(self, t, *, motion="static", vehicle="none", weather="clear", bg_speed=1.0, fx="auto"):
        """Render the animated background frame at `t` + return `(bg_bgr, motion_info)`."""
        vx = MOTION_SPEEDS.get(motion or "static", 0.0) * float(bg_speed or 1.0)
        dist = vx * t  # px moved; positive motion speeds move world backwards (-dist)
        shift_dir = -dist
        w_low = (weather or "clear").lower()

        if abs(vx) < 0.01:
            if w_low not in self._static_cache:
                sky = self.layers["sky"]
                bg = sky.copy()
                if np.any(self.layers["far"][:, :, 3]):
                    bg = _blend_rgba(bg, self.layers["far"])
                if np.any(self.layers["ground"][:, :, 3]):
                    bg = _blend_rgba(bg, self.layers["ground"])
                if np.any(self.layers["mid"][:, :, 3]):
                    bg = _blend_rgba(bg, self.layers["mid"])
                if w_low == "sunset":
                    grade = np.array([0.84, 0.96, 1.18], np.float32)
                    bg = np.clip(bg.astype(np.float32) * grade, 0, 255).astype(np.uint8)
                elif w_low == "night" and self.scene_name not in ("highway_night", "rooftop_night"):
                    grade = np.array([0.78, 0.62, 0.56], np.float32)
                    bg = np.clip(bg.astype(np.float32) * grade, 0, 255).astype(np.uint8)
                elif w_low == "rain":
                    bg = np.clip(bg.astype(np.float32) * 0.80, 0, 255).astype(np.uint8)
                self._static_cache[w_low] = bg
            bg = self._static_cache[w_low].copy()
        else:
            sky = self.layers["sky"]
            if "custom_raw" in self.layers and abs(vx) > 1.0:
                raw = self.layers["custom_raw"]
                # Continuous wrap scroll across custom panoramic image!
                s = int(round(shift_dir)) % raw.shape[1]
                rolled = np.roll(raw, s, axis=1)
                bg = rolled[:self.rh, :self.rw].copy()
            else:
                bg = _shift_x(sky, shift_dir * 0.05).copy()
                if np.any(self.layers["far"][:, :, 3]):
                    bg = _blend_rgba(bg, _shift_x(self.layers["far"], shift_dir * 0.25))
                if np.any(self.layers["ground"][:, :, 3]):
                    bg = _blend_rgba(bg, _shift_x(self.layers["ground"], shift_dir * 1.35))
                if np.any(self.layers["mid"][:, :, 3]):
                    bg = _blend_rgba(bg, _shift_x(self.layers["mid"], shift_dir * 0.75))

            # Apply atmospheric weather/time grade on the outdoor world
            if w_low == "sunset":
                grade = np.array([0.84, 0.96, 1.18], np.float32)
                bg = np.clip(bg.astype(np.float32) * grade, 0, 255).astype(np.uint8)
            elif w_low == "night" and self.scene_name not in ("highway_night", "rooftop_night"):
                grade = np.array([0.78, 0.62, 0.56], np.float32)
                bg = np.clip(bg.astype(np.float32) * grade, 0, 255).astype(np.uint8)
            elif w_low == "rain":
                bg = np.clip(bg.astype(np.float32) * 0.80, 0, 255).astype(np.uint8)

        # Gentle suspension bounce for moving vehicles / train
        bob_px = 0.0
        wheel_rad = 0.0
        if vehicle not in (None, "", "none"):
            wheel_rad = dist * 0.045
            if abs(vx) > 5.0:
                bob_px = 3.2 * math.sin(t * 14.0) + 1.4 * math.cos(t * 27.0)

        info = {
            "vx": vx,
            "dist": dist,
            "y_h": self.layers["y_h"],
            "bob_px": bob_px,
            "wheel_rad": wheel_rad,
            "cabin": self.layers.get("cabin"),
            "facing_sign": 1.0 if vx >= 0 else -1.0,
            "weather": w_low,
            "vehicle": vehicle or "none",
            "fx": fx or "auto",
        }
        return bg, info

    def foreground_layer(self, t=0.0):
        """Return uint8 BGRA indoor foreground props layer (desk, sofa table, cafe table) or None."""
        fg = self.layers.get("fg")
        if fg is not None and np.any(fg[:, :, 3]):
            return fg
        return None

    def foreground_roi(self, t=0.0):
        """Return `(premult_fg_f32, x0, y0)` cropped tightly to foreground props, or None."""
        return self._fg_roi

    def draw_foreground_fx(self, frame, t, info):
        """Apply train cabin interior, weather rain streaks, and high-speed foreground blur."""
        cabin = info.get("cabin")
        if cabin is not None:
            bob = int(round(info.get("bob_px", 0.0) * 0.7))
            if bob != 0:
                c_sh = np.roll(cabin, bob, axis=0)
                if bob > 0:
                    c_sh[:bob, :] = cabin[0:1, :]
                else:
                    c_sh[bob:, :] = cabin[-1:, :]
                frame = _blend_rgba(frame, c_sh)
            else:
                frame = _blend_rgba(frame, cabin)

        # Speed lines when moving fast outside
        vx = info.get("vx", 0.0)
        if abs(vx) >= 340 and info.get("vehicle") != "train_cabin":
            sx = self.rw / 1920.0
            sign = -1.0 if vx >= 0 else 1.0
            for k in range(5):
                yy = int((0.18 + 0.17 * k) * self.rh)
                xx = int(((k * 430 + (-vx * 2.1 * t)) % (self.rw + 240)) - 120)
                cv2.line(frame, (xx, yy), (int(xx + sign * 110 * sx), yy), (245, 248, 255), max(1, int(2 * sx)), cv2.LINE_AA)

        # Falling diagonal rain streaks
        if info.get("weather") == "rain":
            m = min(self.rw / 1920.0, self.rh / 1080.0)
            for rx0, ry0, sp in self._rain_seeds:
                ry = int((ry0 + t * 920.0 * sp) % self.rh)
                rx = int((rx0 - t * 240.0 * sp) % self.rw)
                cv2.line(frame, (rx, ry), (rx - int(8 * m), ry + int(22 * m)), (215, 228, 242), max(1, int(1.6 * m)), cv2.LINE_AA)

        # Living micro-animations ("butterflies", "birds", "fireflies", "petals", "steam", "dust_fan", etc.)
        self._draw_ambient_fx(frame, t, info)
        return frame

    def _active_fx_set(self, info):
        raw = (info.get("fx") or "auto").strip().lower()
        if raw == "none":
            return set()
        if raw != "auto":
            return {p.strip() for p in raw.split(",") if p.strip() and p.strip() != "none"}
        meta = CINEMA_SCENES.get(self.scene_name, {})
        base = {p.strip() for p in meta.get("default_fx", "").split(",") if p.strip() and p.strip() != "none"}
        if not base and self.scene_name.startswith("custom:"):
            base = {"fireflies"} if info.get("weather") == "night" else {"butterflies", "birds"}
        if info.get("weather") == "night" and "butterflies" in base:
            base.discard("butterflies")
            base.add("fireflies")
        return base

    def _draw_ambient_fx(self, frame, t, info):
        fx_set = self._active_fx_set(info)
        if not fx_set:
            return
        rw, rh = self.rw, self.rh
        sx, sy = rw / 1920.0, rh / 1080.0
        m = min(sx, sy)

        if "birds" in fx_set:
            for k in range(4):
                bx = int((0.12 * rw + k * 0.14 * rw + t * (58 + k * 9) * sx) % (rw + 120 * sx) - 60 * sx)
                by = int((0.13 + 0.04 * (k % 2)) * rh + math.sin(t * 2.2 + k) * 10 * sy)
                wing = int(round(math.sin(t * 9.0 + k * 1.4) * 7 * sy))
                sp = max(6, int(14 * m))
                pts = np.array([[bx - sp, by + wing], [bx, by], [bx + sp, by + wing]], dtype=np.int32)
                cv2.polylines(frame, [pts], False, (52, 54, 62), max(1, int(2.2 * m)), cv2.LINE_AA)

        if "butterflies" in fx_set:
            for x0, y0, ph, spd, col in self._bfly_seeds:
                cx = int((x0 + math.sin(t * 0.95 * spd + ph) * 140 * sx + t * 24 * spd * sx) % rw)
                cy = int(max(30 * sy, min(rh * 0.72, y0 + math.sin(t * 2.1 * spd + ph) * 44 * sy)))
                flap = 0.25 + 0.75 * abs(math.sin(t * 14.0 * spd + ph))
                wr = max(5, int(round(13 * m * flap)))
                hr = max(4, int(round(10 * m)))
                ang = int(math.sin(t * 2.0 + ph) * 18)
                cv2.ellipse(frame, (cx - wr, cy - int(2 * m)), (wr, hr), ang - 22, 0, 360, col, -1, cv2.LINE_AA)
                cv2.ellipse(frame, (cx + wr, cy - int(2 * m)), (wr, hr), -ang + 22, 0, 360, col, -1, cv2.LINE_AA)
                cv2.ellipse(frame, (cx - max(3, wr // 2), cy + int(5 * m)), (max(3, int(wr * 0.7)), max(3, int(hr * 0.7))), ang, 0, 360, col, -1, cv2.LINE_AA)
                cv2.ellipse(frame, (cx + max(3, wr // 2), cy + int(5 * m)), (max(3, int(wr * 0.7)), max(3, int(hr * 0.7))), -ang, 0, 360, col, -1, cv2.LINE_AA)
                cv2.line(frame, (cx, cy - int(6 * m)), (cx, cy + int(7 * m)), (28, 24, 24), max(2, int(2.4 * m)), cv2.LINE_AA)

        if "fireflies" in fx_set or "sparkles" in fx_set:
            is_ff = "fireflies" in fx_set
            for k, (dx, dy, ph) in enumerate(self._dust_seeds[:12]):
                fx = int((dx + math.sin(t * 1.1 + ph) * 55 * sx) % rw)
                fy = int((dy + math.cos(t * 0.85 + ph) * 38 * sy) % (rh * 0.78))
                pulse = 0.35 + 0.65 * max(0.0, math.sin(t * (3.2 if is_ff else 4.6) + ph))
                r_core = max(2, int(round((3.8 if is_ff else 3.0) * m * pulse)))
                col_c = (128, 248, 232) if is_ff else (188, 236, 255)
                cv2.circle(frame, (fx, fy), r_core * 3, (48, 128, 120) if is_ff else (96, 132, 168), 1, cv2.LINE_AA)
                cv2.circle(frame, (fx, fy), r_core, col_c, -1, cv2.LINE_AA)

        if "petals" in fx_set or "leaves" in fx_set:
            is_leaf = "leaves" in fx_set
            for k, (dx, dy, ph) in enumerate(self._dust_seeds[:12]):
                px = int((dx + math.sin(t * 1.8 + ph) * 48 * sx + t * 28 * sx) % rw)
                py = int((dy + t * (95 + (k % 3) * 26) * sy) % rh)
                col_p = (58, 146, 214) if is_leaf else ((92, 122, 244) if k % 2 == 0 else (72, 198, 248))
                cv2.ellipse(frame, (px, py), (max(4, int(9 * m)), max(2, int(4.5 * m))), int((t * 110 + k * 35) % 360), 0, 360, col_p, -1, cv2.LINE_AA)

        if "steam" in fx_set:
            anchors = [(0.80 * rw, 0.69 * rh)] if self.scene_name == "dhaba_roadside" else [(0.77 * rw, 0.76 * rh)]
            for ax, ay in anchors:
                for k in range(5):
                    u = (t * 0.75 + k * 0.2) % 1.0
                    st_x = int(ax + math.sin(u * 6.0 + k) * 14 * sx)
                    st_y = int(ay - u * 72 * sy)
                    rad = max(3, int((5 + u * 11) * m))
                    cv2.circle(frame, (st_x, st_y), rad, (238, 242, 246), max(1, int(2 * m)), cv2.LINE_AA)

        if "city_life" in fx_set:
            # Alternating traffic/indicator light pulse
            cyc = int(t * 0.6) % 3
            sig_col = [(64, 68, 236), (62, 194, 244), (72, 212, 92)][cyc]
            cv2.circle(frame, (int(0.92 * rw), int(0.32 * rh)), max(5, int(11 * m)), sig_col, -1, cv2.LINE_AA)

        if "dust_fan" in fx_set:
            # Spinning ceiling fan silhouette top-center + sunlit floating dust motes + live hospital ECG/clock sweep
            fcx, fcy = int(0.50 * rw), int(0.05 * rh)
            for b in range(3):
                ang = t * 8.5 + b * (2.0 * math.pi / 3.0)
                bx = int(fcx + math.cos(ang) * 95 * sx)
                by = int(fcy + math.sin(ang) * 16 * sy)
                cv2.line(frame, (fcx, fcy), (bx, by), (62, 66, 74), max(3, int(6 * m)), cv2.LINE_AA)
            cv2.circle(frame, (fcx, fcy), max(5, int(10 * m)), (48, 52, 60), -1, cv2.LINE_AA)
            if self.scene_name in ("office", "classroom", "police_station"):
                cx_clk = int((0.86 if self.scene_name != "classroom" else 0.90) * rw)
                cy_clk = int((0.20 if self.scene_name != "police_station" else 0.22) * rh)
                sec_a = t * 1.4
                cv2.line(frame, (cx_clk, cy_clk), (int(cx_clk + math.sin(sec_a) * 20 * m), int(cy_clk - math.cos(sec_a) * 20 * m)), (60, 62, 224), max(1, int(2.2 * m)), cv2.LINE_AA)
            elif self.scene_name == "hospital":
                mx0, mx1 = int(0.76 * rw), int(0.90 * rw)
                my = int(0.32 * rh)
                pts = []
                for step in range(22):
                    px_e = int(mx0 + (mx1 - mx0) * (step / 21.0))
                    phase = (step / 21.0 - (t * 0.9) % 1.0) % 1.0
                    spike = -int(18 * sy) if 0.08 < phase < 0.14 else (int(12 * sy) if 0.14 <= phase < 0.19 else 0)
                    pts.append([px_e, my + spike])
                cv2.polylines(frame, [np.array(pts, dtype=np.int32)], False, (92, 242, 122), max(2, int(2.6 * m)), cv2.LINE_AA)
            for dx, dy, ph in self._dust_seeds[:8]:
                mx = int((dx + math.sin(t * 0.5 + ph) * 22 * sx) % rw)
                my = int((dy + math.cos(t * 0.4 + ph) * 16 * sy) % (rh * 0.72))
                cv2.circle(frame, (mx, my), max(1, int(2 * m)), (236, 240, 246), -1, cv2.LINE_AA)


def _draw_wheel(img, cx, cy, rad, rot_rad, col_tire=(32, 34, 38), col_rim=(196, 202, 212)):
    cv2.circle(img, (int(cx), int(cy)), int(rad), col_tire, -1, cv2.LINE_AA)
    cv2.circle(img, (int(cx), int(cy)), int(rad * 0.56), col_rim, -1, cv2.LINE_AA)
    cv2.circle(img, (int(cx), int(cy)), int(rad * 0.16), (72, 76, 84), -1, cv2.LINE_AA)
    for k in range(4):
        a = rot_rad + k * math.pi * 0.5
        cv2.line(
            img,
            (int(cx + math.cos(a) * rad * 0.16), int(cy + math.sin(a) * rad * 0.16)),
            (int(cx + math.cos(a) * rad * 0.54), int(cy + math.sin(a) * rad * 0.54)),
            (92, 98, 108),
            max(2, int(rad * 0.1)),
            cv2.LINE_AA,
        )


def draw_vehicle_layer(frame, rw, rh, vehicle, info, layer="front"):
    """Draw side-cutaway 2D vehicle so characters visibly ride *inside* the vehicle."""
    v = (vehicle or "none").lower()
    if v in ("none", "", "train_cabin"):
        return frame

    m = min(rw / 1920.0, rh / 1080.0)
    bob = info.get("bob_px", 0.0)
    wheel_rad = info.get("wheel_rad", 0.0)
    d = 1.0 if info.get("facing_sign", 1.0) >= 0 else -1.0
    cx = rw * 0.50
    base_y = rh * 0.87 + bob
    night = info.get("weather") in ("night", "sunset")

    if v in ("car_sedan", "car_suv"):
        is_suv = v == "car_suv"
        body_w = int(780 * m)
        roof_y = int(base_y - (470 if is_suv else 440) * m)
        sill_y = int(base_y - 148 * m)
        bot_y = int(base_y - 18 * m)
        paint = (46, 118, 224) if not is_suv else (86, 150, 92)
        dark_in = (42, 46, 56)

        if layer == "back":
            D25.draw_ground_shadow(frame, cx, bot_y + 18 * m, body_w * 0.48, 22 * m, intensity=0.52)
            # Car cabin interior backdrop & headrests
            cabin_pts = np.array([
                [int(cx - body_w * 0.36), sill_y],
                [int(cx - body_w * 0.25), roof_y + int(16 * m)],
                [int(cx + body_w * 0.22), roof_y + int(16 * m)],
                [int(cx + body_w * 0.36), sill_y],
            ], np.int32)
            cv2.fillPoly(frame, [cabin_pts], dark_in, cv2.LINE_AA)
            for sx_off in (-body_w * 0.14, body_w * 0.12):
                _round_box(frame, cx + sx_off - 38 * m, sill_y - 125 * m, cx + sx_off + 38 * m, sill_y, 12 * m, (64, 70, 84))
            return frame

        # Front pass: lower car chassis, roof frame, headlights, spinning wheels!
        roof_pts = np.array([
            [int(cx - body_w * 0.35), sill_y + int(8 * m)],
            [int(cx - body_w * 0.25), roof_y],
            [int(cx + body_w * 0.23), roof_y],
            [int(cx + body_w * 0.35), sill_y + int(8 * m)],
        ], np.int32)
        cv2.polylines(frame, [roof_pts], False, paint, max(8, int(18 * m)), cv2.LINE_AA)
        # Main lower chassis body
        _round_box(frame, cx - body_w * 0.50, sill_y, cx + body_w * 0.50, bot_y, 26 * m, paint)
        cv2.line(frame, (int(cx - body_w * 0.44), int(sill_y + 16 * m)), (int(cx + body_w * 0.44), int(sill_y + 16 * m)), (26, 28, 34), max(2, int(4 * m)), cv2.LINE_AA)
        # Steering wheel silhouette inside front seat
        sw_x = int(cx + d * body_w * 0.20)
        cv2.ellipse(frame, (sw_x, int(sill_y - 32 * m)), (int(18 * m), int(26 * m)), -d * 28, 0, 360, (28, 30, 36), max(4, int(7 * m)), cv2.LINE_AA)
        # Headlight + beam cone
        hl_x = int(cx + d * body_w * 0.48)
        hl_y = int(sill_y + 34 * m)
        cv2.circle(frame, (hl_x, hl_y), int(15 * m), (190, 245, 255), -1, cv2.LINE_AA)
        if night:
            beam = np.zeros_like(frame)
            cone = np.array([[hl_x, hl_y - int(8 * m)], [hl_x + int(d * 340 * m), hl_y - int(95 * m)], [hl_x + int(d * 340 * m), hl_y + int(65 * m)]], np.int32)
            cv2.fillPoly(beam, [cone], (95, 165, 195), cv2.LINE_AA)
            frame = cv2.addWeighted(frame, 1.0, beam, 0.38, 0.0)
        # Wheels
        w_r = int(52 * m)
        _draw_wheel(frame, cx - body_w * 0.31, bot_y - 4 * m, w_r, wheel_rad)
        _draw_wheel(frame, cx + body_w * 0.31, bot_y - 4 * m, w_r, wheel_rad)
        return frame

    if v == "auto_rickshaw":
        body_w = int(420 * m)
        roof_y = int(base_y - 340 * m)
        sill_y = int(base_y - 115 * m)
        bot_y = int(base_y - 16 * m)
        if layer == "back":
            D25.draw_ground_shadow(frame, cx, bot_y + 16 * m, body_w * 0.44, 18 * m, intensity=0.50)
            _round_box(frame, cx - body_w * 0.42, roof_y + 18 * m, cx + body_w * 0.28, sill_y, 16 * m, (38, 42, 46))
            return frame
        # Canopy + classic yellow-green body
        cv2.ellipse(frame, (int(cx - body_w * 0.04), int(roof_y + 36 * m)), (int(body_w * 0.44), int(56 * m)), 0, 180, 360, (44, 48, 52), -1, cv2.LINE_AA)
        _round_box(frame, cx - body_w * 0.46, sill_y, cx + body_w * 0.44, bot_y, 20 * m, (48, 178, 72))
        _round_box(frame, cx + (body_w * 0.18 if d > 0 else -body_w * 0.46), sill_y - 12 * m, cx + (body_w * 0.46 if d > 0 else -body_w * 0.18), bot_y - 18 * m, 18 * m, (52, 208, 248))
        _draw_wheel(frame, cx - body_w * 0.30, bot_y - 4 * m, int(44 * m), wheel_rad)
        _draw_wheel(frame, cx + body_w * 0.32, bot_y - 4 * m, int(44 * m), wheel_rad)
        return frame

    if v == "bike":
        if layer == "back":
            return frame
        bx = cx
        w_r = int(48 * m)
        _draw_wheel(frame, bx - 120 * m, base_y - 16 * m, w_r, wheel_rad)
        _draw_wheel(frame, bx + 120 * m, base_y - 16 * m, w_r, wheel_rad)
        cv2.line(frame, (int(bx - 120 * m), int(base_y - 16 * m)), (int(bx), int(base_y - 102 * m)), (54, 108, 224), max(6, int(12 * m)), cv2.LINE_AA)
        cv2.line(frame, (int(bx), int(base_y - 102 * m)), (int(bx + d * 120 * m), int(base_y - 16 * m)), (54, 108, 224), max(6, int(12 * m)), cv2.LINE_AA)
        _round_box(frame, bx - 52 * m, base_y - 126 * m, bx + 28 * m, base_y - 100 * m, 10 * m, (36, 38, 44))
        return frame

    if v == "bus":
        bw = int(860 * m)
        roof_y, sill_y, bot_y = int(base_y - 380 * m), int(base_y - 140 * m), int(base_y - 18 * m)
        if layer == "back":
            _round_box(frame, cx - bw * 0.44, roof_y + 20 * m, cx + bw * 0.44, sill_y + 20 * m, 14 * m, (48, 52, 62))
            return frame
        _round_box(frame, cx - bw * 0.48, sill_y, cx + bw * 0.48, bot_y, 20 * m, (64, 148, 240))
        _rect(frame, cx - bw * 0.48, roof_y, cx + bw * 0.48, roof_y + 24 * m, (64, 148, 240))
        _draw_wheel(frame, cx - bw * 0.30, bot_y - 4 * m, int(54 * m), wheel_rad)
        _draw_wheel(frame, cx + bw * 0.30, bot_y - 4 * m, int(54 * m), wheel_rad)
        return frame

    return frame
