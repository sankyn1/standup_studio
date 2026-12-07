import os, json
import numpy as np
import cv2
from PIL import Image
from .config import CHAR_DIR


def list_characters():
    if not os.path.isdir(CHAR_DIR):
        return []
    return sorted(d for d in os.listdir(CHAR_DIR) if os.path.exists(os.path.join(CHAR_DIR, d, "character.json")))


class Character:
    def __init__(self, name):
        self.dir = os.path.join(CHAR_DIR, name)
        with open(os.path.join(self.dir, "character.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.name = self.cfg.get("name", name)
        self.src_w, self.src_h = self.cfg["size"]
        self.expressions = self.cfg["expressions"]

    def names(self):
        return list(self.expressions.keys())

    def load_layers(self, out_w, out_h):
        """Returns S (scale), y_off, rgb/alpha dicts at output size."""
        S = out_w / self.src_w
        full_h = int(round(self.src_h * S))
        y_off = full_h - out_h                      # character is bottom-aligned in the frame
        rgb, alpha = {}, {}
        for n, e in self.expressions.items():
            im = np.array(Image.open(os.path.join(self.dir, e["file"])).convert("RGBA"))
            c = cv2.resize(im[..., :3], (out_w, full_h), interpolation=cv2.INTER_LANCZOS4)[y_off:y_off + out_h]
            a = cv2.resize(im[..., 3], (out_w, full_h), interpolation=cv2.INTER_LINEAR)[y_off:y_off + out_h]
            rgb[n] = c
            alpha[n] = a.astype(np.float32) / 255.0
        return S, y_off, rgb, alpha
