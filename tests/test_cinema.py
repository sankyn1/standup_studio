"""Tests for Cinema V2: parallax backgrounds, custom AI BGs, multi-angle rig, voice recording & full render."""
import math
import os
import shutil
import tempfile
import unittest
import wave

import cv2
import numpy as np

from studio import cinema as CIN
from studio import cinema_parse as CP
from studio import cinema_rig as CR
from studio import cinema_scenes as CS
from studio import config as CFG
from studio.vector_char import load_movie_character


class CinemaV2Tests(unittest.TestCase):
    def test_parallax_scenes_scroll_and_vehicles(self):
        for loc in ("highway_drive", "highway_night", "train_window", "park_jog", "bedroom", "city_street"):
            w = CS.ParallaxWorld(loc, 640, 360)
            f0, info0 = w.compose(0.0, motion="drive_right" if "highway" in loc else "jog_scroll", vehicle="car_sedan")
            f1, info1 = w.compose(0.5, motion="drive_right" if "highway" in loc else "jog_scroll", vehicle="car_sedan")
            self.assertEqual(f0.shape, (360, 640, 3))
            diff = float(np.mean(np.abs(f0.astype(np.float32) - f1.astype(np.float32))))
            self.assertGreater(diff, 2.5, f"Expected scrolling motion difference in {loc}")
            out = CS.draw_vehicle_layer(f1.copy(), 640, 360, "auto_rickshaw", info1, layer="front")
            out = w.draw_foreground_fx(out, 0.5, info1)
            self.assertEqual(out.shape, (360, 640, 3))

    def test_custom_background_upload_and_ai_prompt_injection(self):
        # Create fake PNG image and verify list_cinema_backgrounds + get_ai_cinema_prompt pick it up
        img = np.full((180, 320, 3), (40, 120, 200), dtype=np.uint8)
        ok, buf = cv2.imencode(".png", img)
        self.assertTrue(ok)
        orig_bg = CFG.BG_DIR
        tmp = tempfile.mkdtemp(prefix="cin_bg_")
        try:
            CFG.BG_DIR = tmp
            CS.BG_DIR = tmp
            saved = CS.save_custom_background("Tea Stall Rain", buf.tobytes(), seamless=True, prompt="rainy tea stall", default_motion="walk_scroll")
            self.assertEqual(saved["id"], "custom:tea_stall_rain")
            bgs = CS.list_cinema_backgrounds()
            self.assertTrue(any(b["id"] == "custom:tea_stall_rain" for b in bgs))
            prompt = CP.get_ai_cinema_prompt()
            self.assertIn("custom:tea_stall_rain", prompt)
            self.assertIn("BG_PROMPT:", prompt)
        finally:
            CFG.BG_DIR = orig_bg
            CS.BG_DIR = orig_bg
            shutil.rmtree(tmp, ignore_errors=True)

    def test_multi_angle_vector_actions(self):
        vikram = load_movie_character("vikram")
        meera = load_movie_character("meera")
        for spec, act, ang in (
            (vikram, "sleep", "side_right"),
            (meera, "run", "side_right"),
            (vikram, "jog", "side_left"),
            (meera, "sit_talk", "three_quarter_left"),
            (vikram, "drive", "side_right"),
            (meera, "idle", "back"),
        ):
            pose = CR.pose_at(act, 0.35, e=0.6, facing=0.5, angle=ang)
            rgba = CR.render_cinema_actor(spec, 320, 360, 160, 310, 240, pose, expr="smirk", mouth_h=0.5, t=0.35)
            self.assertEqual(rgba.shape, (360, 320, 4))
            self.assertGreater(int(np.sum(rgba[:, :, 3] > 0.2)), 900, f"Empty render for {act}/{ang}")

    def test_parse_cinema_script_with_motion_vehicle_bgprompt(self):
        raw = """```text
TITLE: Auto Chase Test
ASPECT: 16:9
SUBTITLES: cinema
END: Watch Part 2

CAST:
- Vikram | Kokoro Adam | normal
- Meera | Kokoro Heart | fast

=== SCENE 1: Night Auto ===
LOCATION: highway_night
MOTION: drive_right
VEHICLE: auto_rickshaw
WEATHER: rain
BG_SPEED: 1.5
BG_PROMPT: Rainy highway night flat 2D empty set
Vikram: [shock] [angle: side_right] [action: drive] [sfx: ping] Hold on tight!
Meera: [angry] [angle: back] [cam: ots_right] Slow down right now!
```"""
        parsed = CP.parse_cinema_script(raw)
        self.assertEqual(parsed["title"], "Auto Chase Test")
        self.assertEqual(len(parsed["scenes"]), 1)
        sc = parsed["scenes"][0]
        self.assertEqual(sc["location"], "highway_night")
        self.assertEqual(sc["motion"], "drive_right")
        self.assertEqual(sc["vehicle"], "auto_rickshaw")
        self.assertEqual(sc["weather"], "rain")
        self.assertAlmostEqual(sc["bg_speed"], 1.5)
        self.assertIn("Rainy highway night", sc["bg_prompt"])

    def test_voice_recording_hybrid_render_end_to_end(self):
        tmp = tempfile.mkdtemp(prefix="cin_e2e_")
        orig_proj_dir = CIN.CINEMA_PROJECT_DIR
        orig_cache_dir = CIN.CINEMA_CACHE_DIR
        try:
            CIN.CINEMA_PROJECT_DIR = os.path.join(tmp, "projects")
            CIN.CINEMA_CACHE_DIR = os.path.join(tmp, "cache")
            # Build fake microphone recording (0.6s tone bursts with middle pause)
            sr = 24000
            t = np.linspace(0, 0.7, int(sr * 0.7), endpoint=False)
            sig = (np.sin(2 * math.pi * 240 * t) * 9000).astype(np.int16)
            sig[int(sr * 0.30):int(sr * 0.42)] = 0
            wav_in = os.path.join(tmp, "mic.wav")
            with wave.open(wav_in, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(sig.tobytes())
            with open(wav_in, "rb") as f:
                rec_meta = CIN.save_recording("demo_ep", 0, 0, f.read())
            self.assertEqual(rec_meta["key"], "s0_t0")
            self.assertGreater(rec_meta["duration"], 0.3)

            proj = {
                "id": "demo_ep",
                "title": "Demo Episode",
                "aspect": "16:9",
                "quality": "draft",
                "fps": 24,
                "subtitle_style": "cinema",
                "cast": [
                    {"char": "vikram", "voice": "kokoro:am_adam", "speed": "normal", "voice_mode": "auto", "vector": True},
                    {"char": "meera", "voice": "kokoro:af_heart", "speed": "normal", "voice_mode": "auto", "vector": True},
                ],
                "scenes": [
                    {
                        "name": "Highway Auto",
                        "location": "highway_drive",
                        "motion": "drive_right",
                        "vehicle": "auto_rickshaw",
                        "weather": "clear",
                        "bg_speed": 1.4,
                        "transition": "cut",
                        "bgm": "quirky",
                        "layout": "stage",
                        "voice_overrides": {"0": "recorded"},
                        "script": "Vikram: [shock] [action: drive] [angle: side_right] Watch the road!\nMeera: [smug] [action: sit_talk] You watch it!",
                    },
                    {
                        "name": "Bedroom Sleep",
                        "location": "bedroom",
                        "motion": "static",
                        "vehicle": "none",
                        "weather": "night",
                        "transition": "fade_black",
                        "bgm": "none",
                        "layout": "stage",
                        "script": "Vikram: [deadpan] [action: sleep] Five more minutes.\nMeera: [laugh] [action: wave] Wake up!",
                    },
                ],
            }
            out_mp4 = os.path.join(tmp, "cinema_demo.mp4")
            CIN.render_cinema_movie(proj, out_mp4, draft=True, workers=1, cache_dir=CIN.CINEMA_CACHE_DIR)
            self.assertTrue(os.path.isfile(out_mp4))
            self.assertGreater(os.path.getsize(out_mp4), 30_000)
        finally:
            CIN.CINEMA_PROJECT_DIR = orig_proj_dir
            CIN.CINEMA_CACHE_DIR = orig_cache_dir
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
