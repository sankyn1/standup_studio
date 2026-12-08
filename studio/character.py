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

    def frame_transform(self, out_w, out_h):
        """Return (S, full_w, full_h, x_off, y_off) placing this character bottom-aligned and centered."""
        if self.src_w >= self.src_h:  # landscape character (e.g. 1376x768)
            if out_w >= out_h:       # 16:9 video (1920x1080)
                S = out_h / self.src_h
            else:                    # 9:16 video (1080x1920): scale up so character fills center frame
                S = (out_h * 0.88) / max(1, self.src_h - 60)
        else:                        # portrait character (e.g. 768x1376)
            if out_w <= out_h:       # 9:16 video (1080x1920)
                S = out_w / self.src_w
            else:                    # 16:9 video (1920x1080): fit head-to-thigh cleanly below sign
                S = out_h / max(1, self.src_h - 110)
        full_w = int(round(self.src_w * S))
        full_h = int(round(self.src_h * S))
        x_off = (out_w - full_w) // 2
        y_off = full_h - out_h       # character is bottom-aligned in the frame
        return S, full_w, full_h, x_off, y_off

    @staticmethod
    def place_on_canvas(src, out_w, out_h, x_off, y_off, fill=0):
        """Crop/pad scaled image `src` (full_h x full_w) onto `(out_h, out_w)` shifted by `(x_off, -y_off)`."""
        sh, sw = src.shape[:2]
        shape = (out_h, out_w) + src.shape[2:]
        dst = np.full(shape, fill, dtype=src.dtype)
        dx0, dy0 = max(0, x_off), max(0, -y_off)
        dx1, dy1 = min(out_w, x_off + sw), min(out_h, -y_off + sh)
        if dx1 <= dx0 or dy1 <= dy0:
            return dst
        sx0, sy0 = dx0 - x_off, dy0 + y_off
        dst[dy0:dy1, dx0:dx1] = src[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
        return dst

    def load_layers(self, out_w, out_h):
        """Returns S (scale), y_off, rgb/alpha dicts at output size (sets self.x_off)."""
        S, full_w, full_h, x_off, y_off = self.frame_transform(out_w, out_h)
        self.x_off = x_off
        rgb, alpha = {}, {}
        for n, e in self.expressions.items():
            im = np.array(Image.open(os.path.join(self.dir, e["file"])).convert("RGBA"))
            c = self.place_on_canvas(cv2.resize(im[..., :3], (full_w, full_h), interpolation=cv2.INTER_LANCZOS4),
                                     out_w, out_h, x_off, y_off)
            a = self.place_on_canvas(cv2.resize(im[..., 3], (full_w, full_h), interpolation=cv2.INTER_LINEAR),
                                     out_w, out_h, x_off, y_off)
            rgb[n] = c
            alpha[n] = a.astype(np.float32) / 255.0
        return S, y_off, rgb, alpha
