import copy, unittest

import numpy as np

from studio import marks as M
from tests.figures import figure


class Marks(unittest.TestCase):
    def test_mouth_curve_goes_through_the_three_points(self):
        pts = [[329, 620], [384, 630], [446, 600]]
        c = M.mouth_curve(pts)
        self.assertEqual((c["xl"], c["xr"]), (329, 446))
        self.assertEqual(len(c["cy"]), 446 - 329 + 1)
        for x, y in pts:
            self.assertAlmostEqual(c["cy"][x - 329], y, delta=0.6)

    def test_bad_marks_are_refused(self):
        for mouth in ([[440, 620], [384, 625], [330, 620]],      # out of order
                      [[330, 620], [384, 625], [900, 620]],      # off the canvas
                      [[330, 10], [384, 5], [438, 10]],          # too close to the edge to draw
                      [[383, 620], [384, 625], [385, 620]],      # far too narrow
                      [[330, 620], [331, 900], [700, 620]]):     # curve shoots far off
            bad = copy.deepcopy(M.DEFAULT_MARKS)
            bad["mouth"] = mouth
            with self.assertRaises(ValueError, msg=mouth):
                M.check_marks(bad)
        with self.assertRaises(ValueError):
            M.check_head([700, 100, 400, 500])
        M.check_marks(M.DEFAULT_MARKS)
        M.check_head(M.DEFAULT_HEAD)

    def test_head_config_matches_mic_bhai(self):
        pivot, mask = M.head_config([150, 230, 475, 508])
        self.assertEqual(pivot, [388, 745])
        self.assertEqual(mask, {"y_max": 738, "x_min": 150, "x_max": 625})

    def test_preview_shows_closed_open_and_blink(self):
        im = np.array(M.preview(figure(), M.DEFAULT_MARKS, M.DEFAULT_HEAD, 24).convert("RGB")).astype(int)
        w = im.shape[1] // 3
        closed, opened, blink = (im[:, i * w:(i + 1) * w] for i in range(3))
        self.assertGreater(np.abs(closed - opened).sum(), 0)
        self.assertGreater(np.abs(closed - blink).sum(), 0)


if __name__ == "__main__":
    unittest.main()
