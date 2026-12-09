import os
import tempfile
import unittest
import wave
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

import app as web_app
from studio import audio as A, captions as C, dialogue, render, tts
from studio.config import load_tag_map


def _write_tone_wav(path, dur=4.0, sr=16000):
    t = np.arange(int(dur * sr), dtype=np.float32) / sr
    env = np.zeros_like(t)
    env[(t >= 0.2) & (t <= 1.7)] = 0.28
    env[(t >= 2.0) & (t <= 3.6)] = 0.28
    sig = env * np.sin(2 * np.pi * 240 * t)
    pcm = np.clip(sig * 32767, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


class DialogueTests(unittest.TestCase):
    def test_parse_dialogue_turns_tags_and_reactions(self):
        tag_map = load_tag_map()
        cast = [
            {"char": "mic_bhai"},
            {"char": "mic_didi"},
            {"char": "new_character"},
            {"char": "stick_bhai"},
        ]
        script = (
            "Mic Bhai: [smug] Hello dosto!\n"
            "Mic Didi: [shock] Arre wait what?\n"
            "Aryan: [laugh] Bro that escalated fast!\n"
            "Speaker 4: [angry] Let me finish!"
        )
        chunks = dialogue.parse_dialogue(script, cast, tag_map, max_chars=46)
        speakers = [c["speaker"] for c in chunks]
        self.assertEqual(speakers, ["mic_bhai", "mic_didi", "new_character", "stick_bhai"])
        self.assertEqual([c["expr"] for c in chunks], ["smirk", "shocked", "laughing", "angry"])
        self.assertEqual(chunks[0]["gap"], "turn")
        self.assertEqual(chunks[1]["gap"], "turn")
        for c in chunks:
            self.assertNotIn(c["speaker"], c["reactions"])
            self.assertEqual(set(c["reactions"].keys()), {m["char"] for m in cast} - {c["speaker"]})

    def test_parse_dialogue_validation(self):
        tag_map = load_tag_map()
        with self.assertRaises(ValueError):
            dialogue.parse_dialogue("Mic Bhai: Hi", [{"char": "mic_bhai"}], tag_map)
        with self.assertRaises(ValueError):
            dialogue.parse_dialogue(
                "Mic Bhai: Hi",
                [{"char": "mic_bhai"}, {"char": "mic_bhai"}],
                tag_map,
            )
        with self.assertRaises(ValueError):
            dialogue.parse_dialogue(
                "   ",
                [{"char": "mic_bhai"}, {"char": "mic_didi"}],
                tag_map,
            )

    def test_synthesize_dialogue_resamples_mixed_voices(self):
        def make_say(sr, freq):
            def _say(text):
                t = np.arange(int(0.6 * sr), dtype=np.float32) / sr
                return (0.35 * np.sin(2 * np.pi * freq * t) * 32767).astype(np.int16)
            return _say

        chunks = [
            {"speaker": "mic_bhai", "text": "Line one", "expr": "deadpan", "gap": "turn"},
            {"speaker": "mic_didi", "text": "Line two", "expr": "laughing"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out_wav = os.path.join(tmp, "conv.wav")
            timing, dur = tts.synthesize_dialogue(
                chunks,
                {
                    "mic_bhai": (22050, make_say(22050, 220)),
                    "mic_didi": (24000, make_say(24000, 440)),
                },
                out_wav,
            )
            with wave.open(out_wav, "rb") as w:
                self.assertEqual(w.getframerate(), 24000)
                wav_dur = w.getnframes() / float(w.getframerate())
            self.assertEqual(len(timing), 2)
            self.assertAlmostEqual(timing[1][0], timing[0][1], places=4)
            # 0.6s first line + 0.32s turn gap (+ 0.25s lead-in from start=0)
            self.assertGreaterEqual(timing[1][0], 0.85)
            self.assertGreater(dur, 1.45)
            self.assertAlmostEqual(dur, wav_dur, places=2)

    def test_stage_2_3_4_and_cutaway_rendering(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "conv.wav")
            _write_tone_wav(wav, dur=4.0)
            x = A.decode_mono16k(wav)
            env = A.envelope(x, 30, 120, 4.0)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=env, hopen=env * 0.6, envs=env)

            caps_dir = os.path.join(tmp, "caps")
            cast4 = ["mic_bhai", "mic_didi", "new_character", "stick_bhai"]
            C.render_images(
                caps_dir,
                ["Setup line!", "Big reaction!"],
                "",
                "ROAST NIGHT",
                "",
                chunk_speakers=[("Mic Bhai", "#ff4fa3"), ("Mic Didi", "#3dd7ff")],
            )
            self.assertTrue(os.path.isfile(os.path.join(caps_dir, "c0.png")))

            reactions = [
                {"mic_didi": "shocked", "new_character": "thinking", "stick_bhai": "smirk"},
                {"mic_bhai": "laughing", "new_character": "shocked", "stick_bhai": "confused"},
            ]

            for aspect, w, h, cap_y in [("9:16", 1080, 1920, 1380), ("16:9", 1920, 1080, 720)]:
                for n in (2, 3, 4):
                    cast_n = cast4[:n]
                    spec = {
                        "char": cast_n[0],
                        "cast": cast_n,
                        "layout": "stage",
                        "caps_dir": caps_dir,
                        "timing": [[0.0, 2.0], [2.0, 4.0]],
                        "exprs": ["smirk", "laughing"],
                        "speakers": [cast_n[0], cast_n[1]],
                        "reactions": reactions,
                        "n_chunks": 2,
                        "dur": 4.0,
                        "total": 4.5,
                        "env_path": env_path,
                        "caption_y": cap_y,
                        "punch": True,
                        "spoiler_secs": 4.2,
                        "width": w,
                        "height": h,
                        "stage_fx": True,
                        "laugh_windows": [[2.0, 3.8, "laugh"]],
                    }
                    r_stage = render.Renderer(spec)
                    f0 = r_stage.frame(20)
                    f1 = r_stage.frame(75)
                    self.assertEqual(f0.shape, (h, w, 3), f"aspect={aspect} n={n}")
                    self.assertGreater(
                        float(np.abs(f1.astype(np.float32) - f0.astype(np.float32)).mean()),
                        1.0,
                    )

            # Cutaway switches center actor between turns
            cut_spec = {
                "char": "mic_bhai",
                "cast": cast4[:2],
                "layout": "cutaway",
                "caps_dir": caps_dir,
                "timing": [[0.0, 2.0], [2.0, 4.0]],
                "exprs": ["smirk", "laughing"],
                "speakers": ["mic_bhai", "mic_didi"],
                "reactions": reactions,
                "n_chunks": 2,
                "dur": 4.0,
                "total": 4.5,
                "env_path": env_path,
                "caption_y": 1380,
                "punch": True,
                "spoiler_secs": 4.2,
                "width": 1080,
                "height": 1920,
            }
            r_cut = render.Renderer(cut_spec)
            fc0 = r_cut.frame(20)
            fc1 = r_cut.frame(75)
            self.assertEqual(fc0.shape, (1920, 1080, 3))
            self.assertGreater(
                float(np.abs(fc1[500:1300].astype(np.float32) - fc0[500:1300].astype(np.float32)).mean()),
                5.0,
            )

    def test_dialogue_api_validation_and_speak(self):
        client = TestClient(web_app.app)
        bad = client.post(
            "/api/dialogue/speak",
            json={"cast": [{"char": "mic_bhai", "voice": "hi_m_rohan"}], "script": "Hi"},
        )
        self.assertEqual(bad.status_code, 400)

        fake_ret = (
            [
                {
                    "text": "Yo!",
                    "expr": "smirk",
                    "speaker": "mic_bhai",
                    "reactions": {"mic_didi": "thinking"},
                }
            ],
            [[0.0, 1.1]],
            [],
            1.1,
        )
        with mock.patch("app.speak_dialogue", return_value=fake_ret):
            res = client.post(
                "/api/dialogue/speak",
                json={
                    "cast": [
                        {"char": "mic_bhai", "voice": "hi_m_rohan", "speed": "normal"},
                        {"char": "mic_didi", "voice": "kokoro_hf_alpha", "speed": "fast"},
                    ],
                    "script": "Mic Bhai: [smirk] Yo!",
                },
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertIn("audio_id", body)
        self.assertEqual(body["rows"][0]["speaker"], "mic_bhai")
        self.assertEqual(body["rows"][0]["reactions"], {"mic_didi": "thinking"})

    def test_m1_cues_facing_walkin_cinema_cam_720p_60fps(self):
        tag_map = load_tag_map()
        cast = [{"char": "mic_bhai"}, {"char": "mic_didi"}]
        script = (
            "Mic Bhai: [cam: wide] Starting on stage!\n"
            "Mic Didi: [shock] [cam: closeup] [enter: right] Surprise walk-in!"
        )
        chunks = dialogue.parse_dialogue(script, cast, tag_map, max_chars=46)
        self.assertEqual(chunks[0]["cam"], "wide")
        self.assertEqual(chunks[1]["cam"], "closeup")
        self.assertEqual(chunks[1]["motion"], "enter_right")
        self.assertNotIn("[cam:", chunks[1]["text"])
        self.assertNotIn("[enter:", chunks[1]["text"])

        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "m1.wav")
            _write_tone_wav(wav, dur=4.0)
            x = A.decode_mono16k(wav)
            fps = 60
            n_f = int(round(4.5 * fps))
            env = A.envelope(x, fps, n_f + 6, 4.0)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=env, hopen=env * 0.6, envs=env)
            caps_dir = os.path.join(tmp, "caps")
            C.render_images(
                caps_dir,
                [c["text"] for c in chunks],
                "",
                "ROAST NIGHT",
                "",
                chunk_speakers=[("Mic Bhai", "#ff4fa3"), ("Mic Didi", "#3dd7ff")],
            )
            spec = {
                "char": "mic_bhai",
                "cast": ["mic_bhai", "mic_didi"],
                "layout": "stage",
                "caps_dir": caps_dir,
                "timing": [[0.0, 2.0], [2.0, 4.0]],
                "exprs": [c["expr"] for c in chunks],
                "speakers": [c["speaker"] for c in chunks],
                "reactions": [c["reactions"] for c in chunks],
                "cams": [c.get("cam") for c in chunks],
                "motions": [c.get("motion") for c in chunks],
                "cinema_cam": True,
                "face_each_other": True,
                "fps": fps,
                "n_chunks": 2,
                "dur": 4.0,
                "total": 4.5,
                "env_path": env_path,
                "caption_y": 480,
                "width": 1280,
                "height": 720,
                "stage_fx": True,
                "laugh_windows": [],
            }
            r = render.Renderer(spec)
            self.assertFalse(r.actors["mic_bhai"].flip_x)
            self.assertTrue(r.actors["mic_didi"].flip_x)
            vis0, _, _ = r._actor_motion("mic_didi", 0.5)
            vis_enter, dx_enter, _ = r._actor_motion("mic_didi", 2.2)
            vis_done, dx_done, _ = r._actor_motion("mic_didi", 3.5)
            self.assertFalse(vis0)
            self.assertTrue(vis_enter)
            self.assertGreater(dx_enter, 50.0)
            self.assertEqual(dx_done, 0.0)

            f_wide = r.frame(30)
            f_close = r.frame(195)
            self.assertEqual(f_wide.shape, (720, 1280, 3))
            self.assertEqual(f_close.shape, (720, 1280, 3))
            self.assertGreater(
                float(np.abs(f_close.astype(np.float32) - f_wide.astype(np.float32)).mean()),
                5.0,
            )

    def test_m2_scenes_transitions_bgm_and_foley(self):
        from studio import scenes, sfx
        tag_map = load_tag_map()
        cast = [{"char": "mic_bhai"}, {"char": "mic_didi"}]
        script = (
            "Mic Bhai: [scene: living_room] [bgm: quirky] [sfx: ping] Got a message!\n"
            "Mic Didi: [shock] [scene: office] [transition: fade_black] [sfx: door_slam] Boss called us!"
        )
        chunks = dialogue.parse_dialogue(script, cast, tag_map, max_chars=46)
        self.assertEqual(chunks[0]["scene"], "living_room")
        self.assertEqual(chunks[0]["bgm"], "quirky")
        self.assertEqual(chunks[0]["sfx"], ["ping"])
        self.assertEqual(chunks[1]["scene"], "office")
        self.assertEqual(chunks[1]["transition"], "fade_black")
        self.assertEqual(chunks[1]["sfx"], ["door_slam"])

        # Scene layers build cleanly in HD 16:9
        for sc in ("living_room", "office", "cafe", "street", "phone_call"):
            b, l, mid, fg = scenes.build_scene(sc, 1280, 720)
            self.assertEqual(b.shape, (720, 1280, 3))
            self.assertEqual(fg.shape, (720, 1280, 4))

        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "m2.wav")
            _write_tone_wav(wav, dur=4.0)
            mixed = os.path.join(tmp, "mixed_m2.wav")
            sfx.mix_movie_audio(
                wav,
                mixed,
                [],
                [(0.2, "ping"), (2.0, "door_slam")],
                [(0.0, 4.0, "quirky")],
                4.5,
                sfx_volume=0.5,
                bgm_volume=0.25,
            )
            with wave.open(mixed, "rb") as w:
                self.assertEqual(w.getnchannels(), 2)
                self.assertEqual(w.getframerate(), sfx.SR)
                self.assertGreater(w.getnframes(), int(4.4 * sfx.SR))

            x = A.decode_mono16k(wav)
            env = A.envelope(x, 30, 140, 4.0)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=env, hopen=env * 0.6, envs=env)
            caps_dir = os.path.join(tmp, "caps")
            C.render_images(
                caps_dir,
                [c["text"] for c in chunks],
                "",
                "",
                "",
                chunk_speakers=[("Mic Bhai", "#ff4fa3"), ("Mic Didi", "#3dd7ff")],
                subtitle_style="cinema",
            )
            spec = {
                "char": "mic_bhai",
                "cast": ["mic_bhai", "mic_didi"],
                "layout": "stage",
                "caps_dir": caps_dir,
                "timing": [[0.0, 2.0], [2.0, 4.0]],
                "exprs": [c["expr"] for c in chunks],
                "speakers": [c["speaker"] for c in chunks],
                "reactions": [c["reactions"] for c in chunks],
                "scenes": [c["scene"] for c in chunks],
                "transitions": [c.get("transition") for c in chunks],
                "n_chunks": 2,
                "dur": 4.0,
                "total": 4.5,
                "env_path": env_path,
                "caption_y": 540,
                "width": 1280,
                "height": 720,
                "stage_fx": True,
                "laugh_windows": [],
            }
            r = render.Renderer(spec)
            f0 = r.frame(15)
            f_fade = r.frame(67)  # 2.23s mid fade_black transition
            f1 = r.frame(90)      # 3.0s office scene
            self.assertLess(float(f_fade.mean()), float(f0.mean()))
            self.assertGreater(float(np.abs(f1.astype(np.float32) - f0.astype(np.float32)).mean()), 8.0)

    def test_m3_puppet_rig_fk_and_visemes(self):
        import json
        from PIL import Image
        from studio import character, rig

        p_wave = rig.gesture_pose("wave", 0.5, e=0.6)
        p_shrug = rig.gesture_pose("shrug", 0.5, e=0.6)
        p_walk = rig.gesture_pose("talk", 0.5, walking=True)
        self.assertLess(p_wave["arm_r_up"], -80.0)
        self.assertGreater(p_shrug["arm_l_up"], 30.0)
        self.assertNotEqual(p_walk["leg_l"], 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            # Build a minimal modular puppet character in a temp chars dir
            cdir = os.path.join(tmp, "chars", "rig_bot")
            rdir = os.path.join(cdir, "rig")
            os.makedirs(rdir, exist_ok=True)
            W, H = 400, 600

            def save_part(path, rect, col):
                im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                arr = np.array(im)
                x0, y0, x1, y1 = rect
                arr[y0:y1, x0:x1] = col
                Image.fromarray(arr).save(path)

            save_part(os.path.join(cdir, "deadpan.png"), (140, 60, 260, 180), (235, 195, 155, 255))
            save_part(os.path.join(rdir, "torso.png"), (145, 180, 255, 360), (60, 110, 210, 255))
            save_part(os.path.join(rdir, "arm_l_upper.png"), (105, 185, 145, 275), (80, 130, 230, 255))
            save_part(os.path.join(rdir, "arm_l_forearm.png"), (105, 270, 145, 355), (235, 195, 155, 255))
            save_part(os.path.join(rdir, "arm_r_upper.png"), (255, 185, 295, 275), (80, 130, 230, 255))
            save_part(os.path.join(rdir, "arm_r_forearm.png"), (255, 270, 295, 355), (235, 195, 155, 255))
            save_part(os.path.join(rdir, "leg_l.png"), (150, 355, 192, 560), (40, 46, 60, 255))
            save_part(os.path.join(rdir, "leg_r.png"), (208, 355, 250, 560), (40, 46, 60, 255))

            cfg = {
                "name": "Rig Bot",
                "size": [W, H],
                "head_pivot": [200, 175],
                "head_mask": {"y_max": 182, "x_min": 130, "x_max": 270},
                "mouth_open_max": 22,
                "expressions": {
                    "deadpan": {
                        "file": "deadpan.png",
                        "skin": [235, 195, 155],
                        "eyes": [[165, 95, 20, 18], [215, 95, 20, 18]],
                        "mouth": {"xl": 170, "xr": 230, "cy": [145.0] * 60},
                    }
                },
                "rig": {
                    "parts": {
                        "torso": "rig/torso.png",
                        "arm_l_upper": "rig/arm_l_upper.png",
                        "arm_l_forearm": "rig/arm_l_forearm.png",
                        "arm_r_upper": "rig/arm_r_upper.png",
                        "arm_r_forearm": "rig/arm_r_forearm.png",
                        "leg_l": "rig/leg_l.png",
                        "leg_r": "rig/leg_r.png",
                    },
                    "joints": {
                        "hip_center": [200, 355],
                        "leg_l": [171, 355],
                        "leg_r": [229, 355],
                        "shoulder_l": [135, 195],
                        "elbow_l": [125, 272],
                        "shoulder_r": [265, 195],
                        "elbow_r": [275, 272],
                        "neck": [200, 178],
                    },
                },
            }
            with open(os.path.join(cdir, "character.json"), "w", encoding="utf-8") as f:
                json.dump(cfg, f)

            wav = os.path.join(tmp, "rig.wav")
            _write_tone_wav(wav, dur=3.0)
            x = A.decode_mono16k(wav)
            env = A.envelope(x, 30, 100, 3.0)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=env, hopen=env * 0.65, envs=env)
            caps_dir = os.path.join(tmp, "caps")
            C.render_images(caps_dir, ["Wave hello!", "Big shrug!"], "", "", "")

            with mock.patch("studio.character.CHAR_DIR", os.path.join(tmp, "chars")):
                spec = {
                    "char": "rig_bot",
                    "caps_dir": caps_dir,
                    "timing": [[0.0, 1.5], [1.5, 3.0]],
                    "exprs": ["deadpan", "deadpan"],
                    "gestures": ["wave", "shrug"],
                    "n_chunks": 2,
                    "dur": 3.0,
                    "total": 3.2,
                    "env_path": env_path,
                    "caption_y": 520,
                    "width": 1280,
                    "height": 720,
                    "stage_fx": False,
                }
                r = render.Renderer(spec)
                self.assertIsNotNone(r.rig)
                f_wave = r.frame(15)
                f_shrug = r.frame(65)
                self.assertEqual(f_wave.shape, (720, 1280, 3))
                self.assertGreater(
                    float(np.abs(f_wave[:420].astype(np.float32) - f_shrug[:420].astype(np.float32)).mean()),
                    1.5,
                )
                # 4-shape viseme differentiation ("O" vs wide open)
                oh_im = r.make_chara("deadpan", 0.28, 0.0, dh=0.0)
                wide_im = r.make_chara("deadpan", 0.78, 0.0, dh=0.12)
                self.assertGreater(
                    float(np.abs(oh_im[..., :3] - wide_im[..., :3]).mean()),
                    0.05,
                )

    def test_m4_movie_projects_cache_and_api(self):
        from studio import movie

        with tempfile.TemporaryDirectory() as tmp:
            pdir = os.path.join(tmp, "projects")
            cdir = os.path.join(tmp, "cache")

            def fake_synth(chunks, speakers_by_char, out_path, target_rate=24000):
                t = np.arange(int(1.2 * target_rate), dtype=np.float32) / target_rate
                pcm = (0.25 * np.sin(2 * np.pi * 300 * t) * 32767).astype(np.int16)
                with wave.open(out_path, "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(target_rate)
                    w.writeframes(pcm.tobytes())
                step = 1.2 / max(1, len(chunks))
                return [[i * step, (i + 1) * step] for i in range(len(chunks))], 1.2

            proj = {
                "id": "unit_test_ep",
                "title": "Unit Test Episode",
                "cast": [
                    {"char": "mic_bhai", "voice": "kokoro:am_adam", "speed": "normal"},
                    {"char": "mic_didi", "voice": "kokoro:af_heart", "speed": "normal"},
                ],
                "scenes": [
                    {
                        "name": "Intro Room",
                        "location": "living_room",
                        "transition": "crossfade",
                        "bgm": "quirky",
                        "script": "Mic Bhai: [smug] Hello living room!",
                    },
                    {
                        "name": "Office Punch",
                        "location": "office",
                        "transition": "fade_black",
                        "bgm": "tense",
                        "script": "Mic Didi: [shock] Back at the office!",
                    },
                ],
                "aspect": "16:9",
                "subtitle_style": "cinema",
            }
            out1 = os.path.join(tmp, "movie1.mp4")
            out2 = os.path.join(tmp, "movie2.mp4")
            msgs2 = []

            with mock.patch("studio.movie.PROJECT_DIR", pdir), \
                 mock.patch("studio.tts.speaker", return_value=(24000, lambda s: np.zeros(2400, np.int16))), \
                 mock.patch("studio.tts.synthesize_dialogue", side_effect=fake_synth):
                saved = movie.save_project(proj)
                self.assertEqual(saved["id"], "unit_test_ep")
                self.assertEqual(len(movie.list_projects()), 1)
                loaded = movie.load_project("unit_test_ep")
                self.assertEqual(loaded["title"], "Unit Test Episode")

                movie.render_movie(proj, out1, draft=True, workers=1, cache_dir=cdir)
                self.assertTrue(os.path.isfile(out1))
                self.assertGreater(os.path.getsize(out1), 40_000)

                # Second run must hit cached scenes cleanly
                movie.render_movie(
                    proj,
                    out2,
                    draft=True,
                    workers=1,
                    cache_dir=cdir,
                    progress=lambda f, m="": msgs2.append(m),
                )
                self.assertTrue(os.path.isfile(out2))
                self.assertTrue(any("scene cache" in m.lower() for m in msgs2))

    def test_movie_script_auto_import(self):
        from studio.movie_parse import parse_movie_script

        raw = """```text
TITLE: Sick Leave Gone Wrong
ASPECT: 16:9
SUBTITLES: cinema
END: Subscribe @micd.own!

CAST:
- Mic Bhai | Kokoro Adam | fast
- Mic Didi | Kokoro Heart | normal
- Aryan | Kokoro Puck | normal

=== SCENE 1: Morning Excuse ===
LOCATION: Living Room
TRANSITION: crossfade
BGM: Quirky Comedy
LAYOUT: stage
Mic Bhai: [smug] I called in sick today!
Mic Didi: [shock] Bro, the boss saw your cafe selfie!

=== SCENE 2: Caught Red Handed ===
LOCATION: Office Desk
TRANSITION: fade to black
BGM: Tense
LAYOUT: cutaway
Aryan: [laugh] Even the intern knows you are lying!
```"""
        parsed = parse_movie_script(raw)
        self.assertEqual(parsed["title"], "Sick Leave Gone Wrong")
        self.assertEqual(parsed["aspect"], "16:9")
        self.assertEqual(parsed["subtitle_style"], "cinema")
        self.assertEqual([c["char"] for c in parsed["cast"]], ["mic_bhai", "mic_didi", "new_character"])
        self.assertEqual([c["voice"] for c in parsed["cast"]], ["kokoro:am_adam", "kokoro:af_heart", "kokoro:am_puck"])
        self.assertEqual(parsed["cast"][0]["speed"], "fast")
        self.assertEqual(len(parsed["scenes"]), 2)
        self.assertEqual(parsed["scenes"][0]["location"], "living_room")
        self.assertEqual(parsed["scenes"][0]["bgm"], "quirky")
        self.assertEqual(parsed["scenes"][1]["location"], "office")
        self.assertEqual(parsed["scenes"][1]["transition"], "fade_black")
        self.assertEqual(parsed["scenes"][1]["bgm"], "tense")
        self.assertEqual(parsed["scenes"][1]["layout"], "cutaway")

        # Fallback auto-detection without explicit CAST block
        hindi_raw = """=== SCENE 1 ===
LOCATION: Cafe
Mic Bhai: [smug] आज कॉफ़ी मेरी तरफ से है!
Stick Bhai: [shock] सच में भाई?"""
        p2 = parse_movie_script(hindi_raw)
        self.assertEqual([c["char"] for c in p2["cast"]], ["mic_bhai", "stick_bhai"])
        self.assertTrue(p2["cast"][0]["voice"].startswith("kokoro:h"))

        # API route check
        client = TestClient(web_app.app)
        res = client.post("/api/movie/import", json={"script": raw})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["scenes"][0]["location"], "living_room")
        pr = client.get("/api/movie/prompt")
        self.assertEqual(pr.status_code, 200)
        self.assertIn("REQUIRED OUTPUT FORMAT", pr.json()["prompt"])

    def test_vector_movie_characters_and_actions(self):
        from studio.vector_char import list_movie_characters, load_movie_character
        from studio import vector_rig as VR

        ids = list_movie_characters()
        self.assertEqual(set(ids), {"vikram", "meera", "kabir", "chintu"})
        vs = load_movie_character("kabir")

        # Verify distinct open action poses (idle vs walk vs run vs clap vs point)
        p_idle = VR.pose_at("idle", 0.5)
        p_run = VR.pose_at("run", 0.5, facing=-0.8)
        p_clap = VR.pose_at("clap", 0.5)
        p_point = VR.pose_at("point", 0.5, facing=0.5)
        self.assertGreater(abs(p_run["torso_deg"]), 10.0)
        self.assertGreater(p_clap["l_elbow"], 60.0)
        self.assertGreater(p_point["r_shldr"], 70.0)

        # Verify Movie API serves vector chars and thumbnails cleanly
        client = TestClient(web_app.app)
        mc = client.get("/api/movie/characters")
        self.assertEqual(mc.status_code, 200)
        self.assertEqual(len(mc.json()["characters"]), 4)
        th = client.get("/api/movie/characters/vikram/thumb")
        self.assertEqual(th.status_code, 200)
        self.assertEqual(th.headers["content-type"], "image/png")

        # Render vector cast with [action:] and [facing:] cues across scenes
        tag_map = load_tag_map()
        cast = [{"char": c, "vector": True} for c in ids]
        script = (
            "Vikram: [smug] [scene: street] [action: point] Look!\n"
            "Kabir: [shock] [scene: street] [enter: right] [action: run] Running!\n"
            "Meera: [laugh] [scene: office] [action: clap] Awesome!"
        )
        chunks = dialogue.parse_dialogue(script, cast, tag_map, max_chars=46)
        self.assertEqual(chunks[0]["action"], "point")
        self.assertEqual(chunks[1]["action"], "run")
        self.assertEqual(chunks[2]["action"], "clap")

        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "v.wav")
            _write_tone_wav(wav, dur=3.5)
            x = A.decode_mono16k(wav)
            ev = A.envelope(x, 30, 120, 3.5)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=ev, hopen=ev * 0.7, envs=ev)
            caps_dir = os.path.join(tmp, "caps")
            C.render_images(caps_dir, [c["text"] for c in chunks], "", "", "", subtitle_style="cinema")
            spec = {
                "char": "vikram",
                "cast": cast,
                "layout": "stage",
                "caps_dir": caps_dir,
                "timing": [[0.0, 1.2], [1.2, 2.4], [2.4, 3.5]],
                "exprs": [c["expr"] for c in chunks],
                "speakers": [c["speaker"] for c in chunks],
                "reactions": [c["reactions"] for c in chunks],
                "scenes": [c["scene"] for c in chunks],
                "motions": [c.get("motion") for c in chunks],
                "actions": [c.get("action") for c in chunks],
                "face_each_other": True,
                "n_chunks": 3,
                "dur": 3.5,
                "total": 3.8,
                "env_path": env_path,
                "caption_y": 540,
                "width": 1280,
                "height": 720,
                "stage_fx": False,
            }
            r = render.Renderer(spec)
            f0 = r.frame(10)
            f1 = r.frame(45)
            f2 = r.frame(85)
            self.assertEqual(f0.shape, (720, 1280, 3))
            self.assertGreater(float(np.abs(f1.astype(np.float32) - f0.astype(np.float32)).mean()), 4.0)
            self.assertGreater(float(np.abs(f2.astype(np.float32) - f1.astype(np.float32)).mean()), 6.0)


if __name__ == "__main__":
    unittest.main()
