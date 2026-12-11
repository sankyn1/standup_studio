"""Unit tests for shared 2.5D depth engine (`studio.depth25d`)."""
import unittest
import numpy as np

from studio import depth25d as D25


class Depth25dTests(unittest.TestCase):
    def test_perspective_plane_matrix_scales_by_depth(self):
        m_far, z_far = D25.perspective_plane_matrix(1280, 720, 900, 300, 1.4, depth=0.35)
        m_cast, z_cast = D25.perspective_plane_matrix(1280, 720, 900, 300, 1.4, depth=1.0)
        self.assertEqual(m_far.shape, (2, 3))
        self.assertAlmostEqual(z_cast, 1.4, places=3)
        self.assertLess(z_far, z_cast)

    def test_rim_light_warp_and_ground_shadow(self):
        layer = np.zeros((160, 160, 4), dtype=np.float32)
        layer[40:120, 50:110, :3] = 100.0
        layer[40:120, 50:110, 3] = 1.0
        lit = D25.apply_rim_light_and_ao(layer, key_dir=1.0, strength=0.4)
        self.assertGreater(float(lit[40:120, 50:55, :3].mean()), 100.0)

        hm = np.zeros((160, 160, 1), dtype=np.float32)
        hm[35:80, 45:115] = 1.0
        warped = D25.warp_25d_card(lit, 80, 80, yaw_deg=6.0, pitch_deg=3.0, head_shift_px=3.0, head_mask=hm)
        self.assertEqual(warped.shape, layer.shape)

        floor = np.full((180, 320, 3), 180, dtype=np.uint8)
        D25.draw_ground_shadow(floor, 160, 150, 40, 10, intensity=0.5, lift_px=0.0)
        self.assertLess(int(floor[150, 160].mean()), 140)

    def test_perspective_floor_and_sunbeams(self):
        room = np.full((240, 400, 3), 60, dtype=np.uint8)
        D25.add_perspective_floor(room, 160, (70, 90, 120), (40, 50, 70), n_planks=10)
        self.assertGreater(int(room[210, 200].mean()), int(room[162, 10].mean()))
        D25.add_sunbeams(room, [(240, 30, 140, 240, 80)], intensity=0.2)
        self.assertEqual(room.shape, (240, 400, 3))


if __name__ == "__main__":
    unittest.main()
