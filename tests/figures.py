"""Drawn stand-ins for AI generated character images."""
import io

import cv2
import numpy as np
from PIL import Image

GREEN = (0, 255, 0)


def figure(size=(768, 1376), bg=GREEN, shift=(0, 0), scale=1.0, mood=0):
    """A cartoon-like figure: head, face detail, body with a gap between arm and body."""
    w, h = 768, 1376
    im = np.zeros((h, w, 3), np.uint8)
    im[:] = bg
    cv2.rectangle(im, (200, 760), (570, h), (30, 30, 34), -1)          # body
    cv2.circle(im, (215, 1000), 110, (30, 30, 34), 40)                  # arm loop (encloses background)
    cv2.ellipse(im, (384, 500), (190, 260), 0, 0, 360, (240, 186, 150), -1)
    cv2.ellipse(im, (384, 500), (190, 260), 0, 0, 360, (10, 10, 10), 9)
    cv2.ellipse(im, (384, 300), (180, 80), 0, 0, 360, (25, 25, 28), -1)  # hair
    for x in (309, 459):
        cv2.ellipse(im, (x, 500), (45, 22 - mood), 0, 0, 360, (255, 255, 255), -1)
        cv2.circle(im, (x + mood, 500), 11, (10, 10, 10), -1)
    cv2.line(im, (264, 450 - mood), (354, 462 + mood), (10, 10, 10), 10)
    cv2.line(im, (414, 462 + mood), (504, 450 - mood), (10, 10, 10), 10)
    cv2.ellipse(im, (384, 575), (28, 14), 0, 0, 180, (10, 10, 10), 6)   # nose
    m = np.float32([[scale, 0, 384 * (1 - scale) + shift[0]], [0, scale, 700 * (1 - scale) + shift[1]]])
    im = cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=tuple(int(v) for v in bg))
    if size != (w, h):                                                  # same figure on another shaped canvas
        canvas = np.zeros((size[1], size[0], 3), np.uint8)
        canvas[:] = bg
        k = min(size[0] / w, size[1] / h)
        small = cv2.resize(im, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
        x = (size[0] - small.shape[1]) // 2
        canvas[size[1] - small.shape[0]:, x:x + small.shape[1]] = small
        im = canvas
    return np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])


def png(rgba):
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG")
    return buf.getvalue()
