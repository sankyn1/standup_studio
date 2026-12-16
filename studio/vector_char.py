"""Separate mic-free 2D vector movie character definitions stored in `movie_characters/`."""
import json
import os
from .config import ROOT

MOVIE_CHAR_DIR = os.path.join(ROOT, "movie_characters")

DEFAULT_VECTOR_CHARACTERS = {
    "vikram": {
        "id": "vikram",
        "name": "Vikram",
        "role": "Sharp, sarcastic older-brother lead in charcoal blazer",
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
        "role": "Quick-witted, expressive lead in maroon blazer",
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
        "role": "Hyped-up Gen-Z buddy in navy bomber hoodie",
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
        "role": "Deadpan toon buddy who asks painfully literal questions",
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
    "ramesh": {
        "id": "ramesh",
        "name": "Ramesh Uncle",
        "role": "Strict Indian dad, boss, or skeptical neighbor uncle in Nehru vest",
        "style": "human",
        "hair_style": "side_part_salt",
        "outfit": "kurta_vest",
        "mustache": True,
        "glasses": "round",
        "height_scale": 1.01,
        "proportions": {
            "head_rx": 49, "head_ry": 54,
            "torso_h": 146, "shoulder_w": 54, "hip_w": 41,
            "upper_arm": 64, "forearm": 60,
            "thigh": 76, "shin": 76,
        },
        "palette": {
            "skin": [132, 168, 214],
            "skin_shadow": [104, 136, 182],
            "hair": [148, 148, 154],        # salt-and-pepper
            "shirt": [226, 232, 238],       # cream kurta
            "jacket": [48, 72, 108],        # warm rust/amber Nehru vest
            "pants": [210, 214, 220],
            "shoes": [36, 44, 62],
            "ink": [20, 18, 18],
        },
    },
    "priya": {
        "id": "priya",
        "name": "Priya",
        "role": "Witty college student or startup coworker with ponytail and stylish hoodie",
        "style": "human",
        "hair_style": "high_ponytail",
        "outfit": "hoodie_jacket",
        "earrings": True,
        "glasses": "cat_eye",
        "height_scale": 0.95,
        "proportions": {
            "head_rx": 45, "head_ry": 51,
            "torso_h": 136, "shoulder_w": 45, "hip_w": 35,
            "upper_arm": 61, "forearm": 58,
            "thigh": 74, "shin": 75,
        },
        "palette": {
            "skin": [138, 174, 220],
            "skin_shadow": [108, 140, 186],
            "hair": [44, 28, 28],
            "shirt": [244, 244, 246],
            "jacket": [98, 172, 238],       # warm coral/apricot hoodie
            "pants": [78, 52, 42],
            "shoes": [232, 236, 242],
            "ink": [20, 18, 18],
        },
    },
    "dr_sharma": {
        "id": "dr_sharma",
        "name": "Dr. Sharma",
        "role": "Deadpan overworked doctor or scientist in white coat and stethoscope",
        "style": "human",
        "hair_style": "curly_crop",
        "outfit": "doctor_coat",
        "glasses": "rect",
        "mustache": True,
        "height_scale": 1.03,
        "proportions": {
            "head_rx": 47, "head_ry": 54,
            "torso_h": 148, "shoulder_w": 51, "hip_w": 37,
            "upper_arm": 66, "forearm": 62,
            "thigh": 79, "shin": 79,
        },
        "palette": {
            "skin": [136, 172, 218],
            "skin_shadow": [106, 138, 184],
            "hair": [52, 46, 48],
            "shirt": [146, 132, 54],        # teal scrubs
            "jacket": [240, 242, 246],      # white coat
            "pants": [136, 118, 46],
            "shoes": [42, 42, 48],
            "ink": [20, 18, 18],
        },
    },
    "inspector_rao": {
        "id": "inspector_rao",
        "name": "Inspector Rao",
        "role": "Dramatic traffic cop or strict inspector with peaked cap and handlebar mustache",
        "style": "human",
        "hair_style": "cop_cap",
        "outfit": "uniform_khaki",
        "mustache": True,
        "height_scale": 1.04,
        "proportions": {
            "head_rx": 49, "head_ry": 54,
            "torso_h": 148, "shoulder_w": 55, "hip_w": 39,
            "upper_arm": 66, "forearm": 62,
            "thigh": 78, "shin": 78,
        },
        "palette": {
            "skin": [122, 158, 208],
            "skin_shadow": [92, 124, 174],
            "hair": [28, 26, 28],
            "shirt": [112, 148, 172],
            "jacket": [104, 142, 168],      # classic khaki uniform
            "pants": [92, 126, 152],
            "shoes": [24, 24, 26],
            "ink": [18, 16, 16],
        },
    },
    "dadi": {
        "id": "dadi",
        "name": "Dadi Maa",
        "role": "Savage, fearless grandmother with round glasses and silk saree drape",
        "style": "human",
        "hair_style": "silver_bun",
        "outfit": "saree_shawl",
        "earrings": True,
        "glasses": "round",
        "height_scale": 0.90,
        "proportions": {
            "head_rx": 47, "head_ry": 52,
            "torso_h": 132, "shoulder_w": 46, "hip_w": 39,
            "upper_arm": 58, "forearm": 56,
            "thigh": 70, "shin": 72,
        },
        "palette": {
            "skin": [134, 168, 212],
            "skin_shadow": [104, 134, 178],
            "hair": [216, 218, 224],        # silver hair
            "shirt": [108, 198, 246],       # warm gold silk pallu sash
            "jacket": [96, 52, 168],        # rich festive magenta-crimson saree blouse
            "pants": [84, 46, 152],
            "shoes": [54, 42, 38],
            "ink": [20, 18, 18],
        },
    },
    "raju": {
        "id": "raju",
        "name": "Raju Delivery",
        "role": "Fast-talking delivery rider or street vendor with backwards cap",
        "style": "human",
        "hair_style": "cap_backwards",
        "outfit": "tee_backpack",
        "height_scale": 0.98,
        "proportions": {
            "head_rx": 46, "head_ry": 52,
            "torso_h": 140, "shoulder_w": 48, "hip_w": 35,
            "upper_arm": 64, "forearm": 61,
            "thigh": 76, "shin": 76,
        },
        "palette": {
            "skin": [128, 164, 214],
            "skin_shadow": [98, 130, 180],
            "hair": [30, 26, 28],
            "shirt": [64, 128, 242],        # bright orange delivery jersey
            "jacket": [64, 128, 242],
            "pants": [58, 48, 42],
            "shoes": [230, 234, 238],
            "ink": [20, 18, 18],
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
        else:
            # Backfill missing `role` metadata gently without overwriting user edits
            try:
                with open(p, encoding="utf-8") as f:
                    cur = json.load(f)
                if "role" not in cur and spec.get("role"):
                    cur["role"] = spec["role"]
                    with open(p, "w", encoding="utf-8") as f:
                        json.dump(cur, f, indent=2)
            except Exception:
                pass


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
