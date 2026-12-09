"""Separate mic-free 2D vector movie character definitions stored in `movie_characters/`."""
import json
import os
from .config import ROOT

MOVIE_CHAR_DIR = os.path.join(ROOT, "movie_characters")

DEFAULT_VECTOR_CHARACTERS = {
    "vikram": {
        "id": "vikram",
        "name": "Vikram",
        "style": "human",
        "hair_style": "short_fade",
        "outfit": "blazer_tee",
        "beard": True,
        "height_scale": 1.02,
        "proportions": {
            "head_rx": 48, "head_ry": 54,
            "torso_h": 146, "shoulder_w": 52, "hip_w": 36,
            "upper_arm": 66, "forearm": 62,
            "thigh": 78, "shin": 78,
        },
        "palette": {
            "skin": [146, 178, 224],         # BGR
            "skin_shadow": [114, 144, 192],
            "hair": [34, 30, 32],
            "shirt": [58, 54, 52],
            "jacket": [36, 36, 38],
            "pants": [44, 40, 38],
            "shoes": [24, 22, 24],
            "ink": [20, 18, 18],
        },
    },
    "meera": {
        "id": "meera",
        "name": "Meera",
        "style": "human",
        "hair_style": "wavy_long",
        "outfit": "blazer_tee",
        "earrings": True,
        "height_scale": 0.96,
        "proportions": {
            "head_rx": 46, "head_ry": 52,
            "torso_h": 138, "shoulder_w": 46, "hip_w": 36,
            "upper_arm": 62, "forearm": 58,
            "thigh": 74, "shin": 76,
        },
        "palette": {
            "skin": [126, 162, 212],
            "skin_shadow": [98, 130, 178],
            "hair": [38, 30, 28],
            "shirt": [44, 42, 42],
            "jacket": [62, 34, 114],        # deep maroon blazer
            "pants": [58, 42, 34],
            "shoes": [28, 24, 28],
            "ink": [20, 18, 18],
        },
    },
    "kabir": {
        "id": "kabir",
        "name": "Kabir",
        "style": "human",
        "hair_style": "spiky_quiff",
        "outfit": "hoodie_jacket",
        "height_scale": 1.0,
        "proportions": {
            "head_rx": 46, "head_ry": 52,
            "torso_h": 144, "shoulder_w": 50, "hip_w": 35,
            "upper_arm": 65, "forearm": 62,
            "thigh": 78, "shin": 78,
        },
        "palette": {
            "skin": [140, 182, 232],
            "skin_shadow": [110, 146, 198],
            "hair": [32, 26, 36],
            "shirt": [238, 238, 242],
            "jacket": [98, 52, 34],         # navy bomber
            "pants": [54, 42, 36],
            "shoes": [220, 224, 230],
            "ink": [20, 18, 18],
        },
    },
    "chintu": {
        "id": "chintu",
        "name": "Chintu",
        "style": "toon",
        "hair_style": "bald_tuft",
        "outfit": "minimal_tee",
        "height_scale": 0.94,
        "proportions": {
            "head_rx": 52, "head_ry": 52,
            "torso_h": 134, "shoulder_w": 42, "hip_w": 34,
            "upper_arm": 60, "forearm": 58,
            "thigh": 72, "shin": 72,
        },
        "palette": {
            "skin": [146, 186, 226],
            "skin_shadow": [122, 158, 198],
            "hair": [30, 28, 30],
            "shirt": [244, 244, 246],
            "jacket": [244, 244, 246],
            "pants": [36, 36, 40],
            "shoes": [22, 22, 24],
            "ink": [16, 16, 18],
        },
    },
}


def ensure_movie_characters():
    os.makedirs(MOVIE_CHAR_DIR, exist_ok=True)
    for cid, spec in DEFAULT_VECTOR_CHARACTERS.items():
        d = os.path.join(MOVIE_CHAR_DIR, cid)
        p = os.path.join(d, "vector.json")
        if not os.path.isfile(p):
            os.makedirs(d, exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(spec, f, indent=2)


def list_movie_characters():
    ensure_movie_characters()
    out = []
    for cid in sorted(os.listdir(MOVIE_CHAR_DIR)):
        p = os.path.join(MOVIE_CHAR_DIR, cid, "vector.json")
        if os.path.isfile(p):
            out.append(cid)
    return out


def load_movie_character(cid):
    ensure_movie_characters()
    p = os.path.join(MOVIE_CHAR_DIR, cid, "vector.json")
    if not os.path.isfile(p):
        raise FileNotFoundError(f"Movie vector character '{cid}' not found.")
    with open(p, encoding="utf-8") as f:
        return json.load(f)
