"""Tests for Cinema V2 Director improvements: viseme lip-sync, foreground props, shots, prompt & scene audit."""
import math
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np
from fastapi.testclient import TestClient

import app as web_app
from studio import ai_prompts as AP
from studio import audio as A
from studio import captions as CAP
from studio import cinema as CIN
from studio import cinema_audit as CA
from studio import cinema_parse as CP
from studio import cinema_render as CRD
from studio import cinema_rig as CR
from studio import cinema_scenes as CS
from studio.vector_char import load_movie_character


class CinemaDirectorTests(unittest.TestCase):
    def test_viseme_envelope_closes_on_silence_and_separates_f1_f2(self):
        sr, fps, dur = 16000, 30, 1.5
        t = np.linspace(0, dur, int(sr * dur), endpoint=False)
        x = np.zeros_like(t, dtype=np.float32)
        # First 0.5s: low F1 vowel-like tone (400 Hz -> rounded)
        m1 = (t >= 0.05) & (t <= 0.45)
        x[m1] = 0.45 * np.sin(2 * math.pi * 400.0 * t[m1])
        # Middle 0.4s: silence (must snap shut!)
        # Last 0.5s: high F2 fricative/wide tone (2800 Hz -> wide)
        m2 = (t >= 0.95) & (t <= 1.35)
        x[m2] = 0.45 * np.sin(2 * math.pi * 2800.0 * t[m2])

        env, hopen, _envs, shape = A.viseme_envelope(x, fps, int(round(dur * fps)), dur)
        # Middle silence region (frame 16..26) should close cleanly
        self.assertLess(float(np.max(hopen[17:25])), 0.05)
        # Rounded F1 region < -0.15, wide F2 region > +0.15
        self.assertLess(float(np.mean(shape[4:11])), -0.15)
        self.assertGreater(float(np.mean(shape[31:38])), 0.15)

    def test_indoor_foreground_props_and_viseme_mouth_shapes(self):
        for loc in ("office", "living_room", "cafe", "classroom"):
            w = CS.ParallaxWorld(loc, 640, 360)
            fg = w.foreground_layer(0.0)
            self.assertIsNotNone(fg, f"Expected foreground props layer for {loc}")
            self.assertGreater(int(np.sum(fg[:, :, 3] > 20)), 2000)

        vikram = load_movie_character("vikram")
        pose = CR.pose_at("thinking", 0.3, e=0.4, facing=0.2, angle="three_quarter_right")
        img_oh = CR.render_cinema_actor(vikram, 320, 360, 160, 310, 240, pose, expr="thinking", mouth_h=0.35, mouth_w=-0.5)
        img_wi = CR.render_cinema_actor(vikram, 320, 360, 160, 310, 240, pose, expr="thinking", mouth_h=0.35, mouth_w=0.6)
        self.assertGreater(float(np.abs(img_oh[..., :3] - img_wi[..., :3]).mean()), 0.02)

    def test_cinema_audit_catches_critical_warnings_and_suggestions(self):
        proj = {
            "id": "audit_test",
            "title": "Audit Sample",
            "aspect": "9:16",
            "cinema_cam": False,
            "cast": [
                {"char": "vikram", "voice": "kokoro:am_adam", "speed": "normal", "vector": True, "voice_mode": "auto"},
                {"char": "mic_bhai", "voice": "kokoro:hm_omega", "speed": "normal", "vector": False, "voice_mode": "auto"},
                {"char": "meera", "voice": "kokoro:af_heart", "speed": "normal", "vector": True, "voice_mode": "auto"},
            ],
            "scenes": [
                {
                    "name": "Bad Office",
                    "location": "office",
                    "motion": "static",
                    "vehicle": "car_sedan",
                    "transition": "crossfade",
                    "script": "Vikram: [unknown_expr] [cam: drone_shot] [action: fly_away] [sfx: laser_gun] Line one.\nStranger: Unmatched speaker!",
                },
                {
                    "name": "Missing Custom BG",
                    "location": "custom:nonexistent_bg_xyz",
                    "motion": "static",
                    "vehicle": "none",
                    "transition": "crossfade",
                    "script": "",
                },
            ],
        }
        rep = CA.audit_cinema_project(proj)
        self.assertGreaterEqual(rep["summary"]["critical"], 2)
        self.assertGreaterEqual(rep["summary"]["warning"], 5)
        self.assertEqual(len(rep["checks"]), 15)
        self.assertFalse(rep["summary"]["passed"])
        cats = {it["category"] for it in rep["issues"]}
        self.assertIn("background", cats)
        self.assertIn("camera_composition", cats)
        self.assertIn("character_movement", cats)
        self.assertIn("dialogue_mapping", cats)

    def test_dynamic_director_prompt_and_audit_endpoints(self):
        client = TestClient(web_app.app)
        rp = client.get("/api/cinema/prompt", params={"engine": "hi_kokoro", "cast": "vikram,meera", "aspect": "9:16"})
        self.assertEqual(rp.status_code, 200)
        prompt = rp.json()["prompt"]
        self.assertIn("9:16", prompt)
        self.assertIn("Vikram", prompt)
        self.assertIn("[cam:", prompt)
        self.assertIn("reaction", prompt)
        self.assertIn("PURE DEVANAGARI", prompt)

        valid_proj = {
            "id": "good_ep",
            "title": "Good Office Episode",
            "aspect": "16:9",
            "cast": [
                {"char": "vikram", "voice": "kokoro:am_adam", "speed": "normal", "vector": True},
                {"char": "meera", "voice": "kokoro:af_heart", "speed": "normal", "vector": True},
            ],
            "scenes": [
                {
                    "name": "Office Hook",
                    "location": "office",
                    "motion": "static",
                    "vehicle": "none",
                    "transition": "whip_pan",
                    "script": (
                        "Vikram: [smug] [cam: wide] Nobody finishes work before five in this office.\n"
                        "Meera: [shock] [cam: closeup] Look behind you, the boss already left at three!\n"
                        "Vikram: [confused] [cam: medium] Wait, what?\n"
                        "Meera: [laugh] [cam: reaction] Check your calendar!"
                    ),
                }
            ],
        }
        ra = client.post("/api/cinema/audit", json=valid_proj)
        self.assertEqual(ra.status_code, 200)
        data = ra.json()
        self.assertTrue(data["summary"]["passed"])
        self.assertEqual(data["summary"]["critical"], 0)
        self.assertGreaterEqual(data["summary"]["score"], 90)

    def test_end_to_end_director_render_and_frame_inspection(self):
        tmp = tempfile.mkdtemp(prefix="cin_dir_e2e_")
        try:
            proj = {
                "id": "dir_e2e",
                "title": "Director Audit E2E",
                "aspect": "16:9",
                "draft": True,
                "workers": 1,
                "cinema_cam": True,
                "cast": [
                    {"char": "vikram", "voice": "kokoro:am_adam", "speed": "normal", "vector": True, "voice_mode": "auto"},
                    {"char": "meera", "voice": "kokoro:af_heart", "speed": "normal", "vector": True, "voice_mode": "auto"},
                ],
                "scenes": [
                    {
                        "name": "Office Intro",
                        "location": "office",
                        "motion": "static",
                        "vehicle": "none",
                        "transition": "whip_pan",
                        "bgm": "quirky",
                        "script": (
                            "Vikram: [thinking] [cam: wide] Let us test office desk depth!\n"
                            "Meera: [laugh] [cam: reaction] The laptop and coffee mug are in front!"
                        ),
                    }
                ],
            }
            out_mp4 = os.path.join(tmp, "director_e2e.mp4")
            CIN.render_cinema_movie(proj, out_mp4, draft=True, workers=1, cache_dir=os.path.join(tmp, "cache"))
            self.assertTrue(os.path.isfile(out_mp4))
            self.assertGreater(os.path.getsize(out_mp4), 25_000)

            # Inspect decoded video frames (Frame 0 + Frame 10) cleanly with OpenCV
            cap = cv2.VideoCapture(out_mp4)
            ok, frame = cap.read()
            frame10 = None
            for _ in range(10):
                ok_n, fn = cap.read()
                if ok_n:
                    frame10 = fn
            cap.release()
            self.assertTrue(ok)
            self.assertIsNotNone(frame10)
            self.assertGreater(float(np.mean(np.abs(frame.astype(np.float32) - frame10.astype(np.float32)))), 0.5)
            self.assertEqual(frame.shape[0], 720)
            self.assertEqual(frame.shape[1], 1280)
            cv2.imwrite(
                r"C:\Users\MTPC-384\.gemini\antigravity\brain\49439c88-300c-45ea-8b9c-12ac5bcd308b\scratch\director_e2e_frame.png",
                frame,
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_content_skills_audit_prompts_hook_captions_and_frame0_motion(self):
        # 1. All 4 AI prompt builders include humanizer + 3s hook rules + IG kit outside code block
        for fn in (
            lambda: AP.build_standup_prompt("en_kokoro"),
            lambda: AP.build_conversation_prompt("en_kokoro", ["Mic Bhai", "Mic Didi"]),
            lambda: AP.build_movie_prompt("en_kokoro"),
            lambda: AP.build_cinema_prompt("en_kokoro", ["vikram", "meera"], "9:16"),
        ):
            p = fn()
            self.assertIn("FIRST 3 SECONDS HOOK", p)
            self.assertIn("3 A/B Hook", p)

        # 2. Checks 13-15 catch filler opener, AI tells, and empty end CTA
        proj = {
            "id": "content_audit",
            "aspect": "16:9",
            "end_text": "",
            "cast": [{"char": "vikram", "voice": "kokoro:am_adam", "speed": "normal", "vector": True}],
            "scenes": [{
                "name": "Filler Open",
                "location": "office",
                "motion": "static",
                "vehicle": "none",
                "transition": "whip_pan",
                "script": (
                    "Vikram: [deadpan] [cam: wide] Hi guys welcome back to another episode.\n"
                    "Vikram: [smug] [cam: closeup] Let's dive in! It wasn't just traffic, it was chaos."
                ),
            }],
        }
        rep = CA.audit_cinema_project(proj)
        self.assertEqual(len(rep["checks"]), 15)
        cats = {it["category"] for it in rep["issues"]}
        self.assertIn("hook_virality", cats)
        self.assertIn("humanizer_voice", cats)
        self.assertIn("mute_readability", cats)

        # 3. Captions render_images hook_emphasis produces amber border/color highlight on c0.png
        tmp = tempfile.mkdtemp(prefix="cap_hook_")
        try:
            CAP.render_images(tmp, ["STOP SCROLLING NOW", "Next line normal white"], hook_emphasis=True)
            p0 = os.path.join(tmp, "c0.png")
            p1 = os.path.join(tmp, "c1.png")
            self.assertTrue(os.path.isfile(p0))
            self.assertTrue(os.path.isfile(p1))
            img0 = cv2.imread(p0, cv2.IMREAD_UNCHANGED)
            img1 = cv2.imread(p1, cv2.IMREAD_UNCHANGED)
            self.assertIsNotNone(img0)
            self.assertIsNotNone(img1)
            # BGR channels: c0 amber (#ffd24c / #ffcc33) has higher R than B on opaque pixels
            vis0 = img0[img0[:, :, 3] > 20]
            vis1 = img1[img1[:, :, 3] > 20]
            self.assertGreater(float(vis0[:, 2].mean() - vis0[:, 0].mean()), float(vis1[:, 2].mean() - vis1[:, 0].mean()))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_module1_roi_compositing_static_cache_and_encoder_selection(self):
        vikram = load_movie_character("vikram")
        pose = CR.pose_at("talk", 0.35, e=0.4, facing=0.4)
        full = CR.render_cinema_actor(vikram, 640, 360, 220, 330, 250, pose, expr="smug", mouth_h=0.3, return_roi=False)
        roi, rx0, ry0 = CR.render_cinema_actor(vikram, 640, 360, 220, 330, 250, pose, expr="smug", mouth_h=0.3, return_roi=True)
        self.assertLess(roi.shape[0] * roi.shape[1], full.shape[0] * full.shape[1])

        bg_a = np.full((360, 640, 3), 120, dtype=np.uint8)
        bg_b = bg_a.copy()
        CRD._overlay_rgba_f32(bg_a, full)
        CRD._overlay_roi_cam(bg_b, roi, rx0, ry0)
        self.assertTrue(np.array_equal(bg_a, bg_b))

        w = CS.ParallaxWorld("office", 640, 360)
        f1, _ = w.compose(0.1, motion="static", weather="clear")
        f2, _ = w.compose(1.8, motion="static", weather="clear")
        self.assertIn("clear", w._static_cache)
        self.assertTrue(np.array_equal(f1, f2))
        fg_roi = w.foreground_roi()
        self.assertIsNotNone(fg_roi)
        self.assertLess(fg_roi[0].shape[0], 360)

        prev_env = os.environ.get("STANDUP_CPU_ENCODE")
        try:
            os.environ["STANDUP_CPU_ENCODE"] = "1"
            args_cpu = CRD._cinema_encoder_args(A.ffmpeg_exe(), "hd")
            self.assertIn("libx264", args_cpu)
        finally:
            if prev_env is None:
                os.environ.pop("STANDUP_CPU_ENCODE", None)
            else:
                os.environ["STANDUP_CPU_ENCODE"] = prev_env

    def test_module3_word_pop_captions_and_9_16_safe_zone(self):
        import wave
        tmp = tempfile.mkdtemp(prefix="cap_m3_t_")
        try:
            text = "My manager called Friday sync!"
            CAP.render_images(tmp, [text], subtitle_style="cinema", word_pop=True)
            self.assertTrue(os.path.isfile(os.path.join(tmp, "c0.png")))
            self.assertTrue(os.path.isfile(os.path.join(tmp, "c0_pop.png")))
            self.assertTrue(os.path.isfile(os.path.join(tmp, "word_boxes.json")))

            sched = CAP.word_schedule(text, 0.0, 2.0)
            self.assertEqual(len(sched), 5)
            self.assertAlmostEqual(sched[0][0], 0.0)
            self.assertAlmostEqual(sched[-1][1], 2.0)

            variants = CAP.load_word_variants(tmp, 0, text, 0.0, 2.0)
            self.assertEqual(len(variants), 5)
            self.assertFalse(np.array_equal(variants[0][1], variants[3][1]))

            # Verify CinemaRenderer places 9:16 captions above bottom UI danger zone (~0.73*H vs 0.81*H)
            wav = os.path.join(tmp, "a.wav")
            sr = 16000
            t = np.linspace(0, 1.0, sr, endpoint=False)
            with wave.open(wav, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
                w.writeframes((np.sin(2 * np.pi * 220 * t) * 7000).astype(np.int16).tobytes())
            x = A.decode_mono16k(wav)
            env, hopen, envs, mshape = A.viseme_envelope(x, 24, 30, 1.0)
            env_p = os.path.join(tmp, "env.npz")
            np.savez(env_p, env=env, hopen=hopen, envs=envs, mshape=mshape)
            spec = {
                "width": 720, "height": 1280, "fps": 24, "dur": 1.0, "total": 1.1,
                "env_path": env_p, "caps_dir": tmp, "n_chunks": 1, "timing": [[0.0, 1.0]],
                "chunk_texts": [text], "exprs": ["smug"], "speakers": ["vikram"],
                "reactions": [{"meera": "thinking"}], "cams": ["wide"], "actor_motions": [None],
                "actions": ["talk"], "facings": [None], "angles": [None],
                "chunk_world_motions": [None], "chunk_vehicles": [None],
                "chunk_weathers": [None], "chunk_scenes": [None],
                "cast": [{"char": "vikram", "vector": True, "name": "Vikram"}, {"char": "meera", "vector": True, "name": "Meera"}],
                "layout": "stage", "cinema_cam": True, "face_each_other": True,
                "scene": "office", "world_motion": "static", "vehicle": "none", "weather": "clear", "bg_speed": 1.0,
                "watermark_pos": "top-right", "watermark_opacity": 0.78,
            }
            ren = CRD.CinemaRenderer(spec)
            self.assertEqual(len(ren.word_caps[0]), 5)
            f_early = ren.render_frame(1)
            f_late = ren.render_frame(16)
            self.assertFalse(np.array_equal(f_early, f_late))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_module5_cover_thumbnail_and_ab_hook_replacement(self):
        raw_sc = (
            "LOCATION: office\n"
            "MOTION: static\n"
            "Vikram: [smug] [cam: wide] Old opening line.\n"
            "Meera: [laugh] [cam: closeup] Second line stays intact!"
        )
        swapped = CIN.replace_opening_hook(raw_sc, "Stop scrolling before five PM!")
        self.assertIn("LOCATION: office", swapped)
        self.assertIn("Vikram: [smug] [cam: wide] Stop scrolling before five PM!", swapped)
        self.assertIn("Meera: [laugh] [cam: closeup] Second line stays intact!", swapped)

        tmp = tempfile.mkdtemp(prefix="cin_m5_")
        try:
            # Build a tiny 10-frame 9:16 MP4 and render a real grid cover banner over it
            mp4 = os.path.join(tmp, "tiny.mp4")
            cover_jpg = os.path.join(tmp, "tiny_cover.jpg")
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            vw = cv2.VideoWriter(mp4, fourcc, 24.0, (720, 1280))
            bg = np.full((1280, 720, 3), 48, dtype=np.uint8)
            cv2.circle(bg, (360, 720), 160, (180, 140, 220), -1)
            for _ in range(12):
                vw.write(bg)
            vw.release()

            CIN.generate_cover_thumbnail(mp4, "Friday 5 PM Trap", cover_jpg, hook_line="Vikram: [shock] Why nobody leaves at five!")
            self.assertTrue(os.path.isfile(cover_jpg))
            self.assertGreater(os.path.getsize(cover_jpg), 10_000)
            shutil.copyfile(
                cover_jpg,
                r"C:\Users\MTPC-384\.gemini\antigravity\brain\49439c88-300c-45ea-8b9c-12ac5bcd308b\scratch\module5_cover.jpg",
            )

            client = TestClient(web_app.app)
            bad_ab = client.post("/api/cinema/ab-hook", json={
                "proj": {
                    "title": "Test Ep",
                    "cast": [{"char": "vikram", "voice": "kokoro:am_adam"}, {"char": "meera", "voice": "kokoro:af_heart"}],
                    "scenes": [{"name": "S1", "location": "office", "script": raw_sc}],
                },
                "hook_b": "   ",
            })
            self.assertEqual(bad_ab.status_code, 400)
            self.assertEqual(client.get("/covers/nonexistent_cover_999.jpg").status_code, 404)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_expanded_cast_backgrounds_ambient_fx_and_live_prompts(self):
        from studio import vector_char as VC
        chars = VC.list_movie_characters()
        for cid in ("vikram", "meera", "kabir", "chintu", "ramesh", "priya", "dr_sharma", "inspector_rao", "dadi", "raju"):
            self.assertIn(cid, chars)
            spec = VC.load_movie_character(cid)
            pose = CR.pose_at("talk", 0.3, e=0.3, facing=0.4)
            roi, _, _ = CR.render_cinema_actor(spec, 640, 360, 320, 320, 220, pose, expr="smirk", mouth_h=0.3, return_roi=True)
            self.assertGreater(float(roi[:, :, 3].max()), 0.5)

        bgs = {b["id"] for b in CS.list_cinema_backgrounds()}
        self.assertGreaterEqual(len(bgs), 30)
        for loc in ("hospital", "courtroom", "garden_patio", "wedding_mandap", "dhaba_roadside", "police_station", "podcast_studio", "elevator"):
            self.assertIn(loc, bgs)

        # Ensure broken hospital/courtroom bug is fixed (distinct from city_street)
        w_hosp = CS.ParallaxWorld("hospital", 384, 216)
        w_city = CS.ParallaxWorld("city_street", 384, 216)
        f_hosp, _ = w_hosp.compose(0.1)
        f_city, _ = w_city.compose(0.1)
        self.assertFalse(np.array_equal(f_hosp, f_city))

        # Verify living FX ("butterflies", "fireflies", "none") visibly animate frame & parse `[fx:]`
        w_gard = CS.ParallaxWorld("garden_patio", 640, 360)
        base, info_off = w_gard.compose(0.5, fx="none")
        f_none = w_gard.draw_foreground_fx(base.copy(), 0.5, info_off)
        _, info_bf = w_gard.compose(0.5, fx="butterflies,petals")
        f_bf = w_gard.draw_foreground_fx(base.copy(), 0.5, info_bf)
        self.assertGreater(float(np.abs(f_bf.astype(np.float32) - f_none.astype(np.float32)).mean()), 0.05)

        parsed = CP.parse_cinema_script(
            "=== SCENE 1: Garden Catchup ===\nLOCATION: garden\nFX: butterflies,birds\n"
            "Dadi Maa: [laugh] [fx: petals] Look at the butterflies!\n"
            "Ramesh Uncle: [smug] Classic garden morning!"
        )
        self.assertEqual(parsed["scenes"][0]["location"], "garden_patio")
        self.assertEqual(parsed["scenes"][0]["fx"], "butterflies,birds")

        # Verify live AI prompts surface all new cast, backgrounds, and living FX
        cin_p = AP.build_cinema_prompt("en_kokoro", ["dadi", "inspector_rao"], "9:16")
        mov_p = AP.build_movie_prompt("en_kokoro")
        for expected in ("Dadi Maa", "Ramesh Uncle", "Dr. Sharma", "Inspector Rao", "Raju Delivery"):
            self.assertIn(expected, cin_p)
            self.assertIn(expected, mov_p)
        for token in ("garden_patio", "wedding_mandap", "police_station", "butterflies", "[fx:"):
            self.assertIn(token, cin_p)


if __name__ == "__main__":
    unittest.main()
