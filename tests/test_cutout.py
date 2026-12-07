import unittest

import numpy as np

from studio import cutout as C
from tests.figures import figure

HEAD = [180, 220, 408, 520]


def head_centre(canvas):
    """Centre of the two dark pupils / white eyes: bounding box of near-white opaque pixels."""
    white = (canvas[..., 3] > 200) & (canvas[..., :3].min(axis=2) > 235)
    ys, xs = np.nonzero(white)
    return np.array([(xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2])


class CutOut(unittest.TestCase):
    def test_chroma_background_removed_including_enclosed_gap(self):
        for bg in ((0, 255, 0), (255, 0, 255)):
            cut = C.remove_background(figure(bg=bg))
            self.assertEqual(cut[5, 5, 3], 0)
            self.assertEqual(cut[1000, 150, 3], 0, "gap inside the arm loop")
            self.assertEqual(cut[900, 384, 3], 255)

    def test_existing_transparency_is_kept(self):
        im = figure()
        im[..., 3] = 0
        im[200:1376, 200:560, 3] = 255
        np.testing.assert_array_equal(C.remove_background(im), im)

    def test_white_background_keeps_enclosed_white(self):
        cut = C.remove_background(figure(bg=(255, 255, 255)))
        self.assertEqual(cut[5, 5, 3], 0)
        self.assertEqual(cut[490, 280, 3], 255, "white of the eye must stay")

    def test_busy_background_is_refused(self):
        im = figure()
        noise = np.random.RandomState(1).randint(0, 255, im.shape[:2] + (3,), np.uint8)
        im[:300, :, :3] = noise[:300]
        im[:, :150, :3] = noise[:, :150]
        with self.assertRaisesRegex(ValueError, "background"):
            C.remove_background(im)

    def test_any_shape_becomes_the_character_canvas(self):
        for size in ((1024, 1024), (1600, 900), (500, 1500)):
            canvas, scale = C.place_base(C.remove_background(figure(size=size)))
            self.assertEqual(canvas.shape, (1376, 768, 4), size)
            self.assertGreater(canvas[-1, :, 3].max(), 200, "figure touches the bottom")
            self.assertGreater(scale, 0)

    def test_align_lines_up_a_shifted_and_scaled_head(self):
        base, k = C.place_base(C.remove_background(figure()))
        moved = C.remove_background(figure(shift=(40, -20), scale=1.06, mood=8))
        out, score = C.align(base, HEAD, moved, k)
        self.assertEqual(out.shape, (1376, 768, 4))
        self.assertGreater(score, C.WEAK_MATCH)
        self.assertLess(np.abs(head_centre(out) - head_centre(base)).max(), 5)


if __name__ == "__main__":
    unittest.main()
