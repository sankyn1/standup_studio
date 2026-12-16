import os
import tempfile
import unittest
import wave

import numpy as np

from studio import audio as A, captions as C, render, sfx


def _write_tone_wav(path, dur=6.0, sr=16000):
    t = np.arange(int(dur * sr), dtype=np.float32) / sr
    # Speech-like bursts at 0.3..1.8s and 2.5..4.2s, quiet pauses after each
    env = np.zeros_like(t)
    env[(t >= 0.3) & (t <= 1.8)] = 0.25
    env[(t >= 2.5) & (t <= 4.2)] = 0.25
    sig = env * np.sin(2 * np.pi * 220 * t)
    pcm = np.clip(sig * 32767, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


class StageAndSfxTests(unittest.TestCase):
    def test_builtin_sfx_clips_present(self):
        durs = sfx.clip_durations()
        for kind in ("laugh", "chuckle", "applause"):
            self.assertIn(kind, durs)
            self.assertGreater(durs[kind], 1.5)

    def test_plan_and_mix_reactions(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "speech.wav")
            _write_tone_wav(wav, dur=6.0)
            x = A.decode_mono16k(wav)
            chunks = [
                {"text": "First setup line", "expr": "deadpan"},
                {"text": "Wait for the punchline!", "expr": "laughing"},
            ]
            timing = [[0.0, 2.2], [2.2, 5.2]]
            reactions, windows = sfx.plan_reactions(x, chunks, timing, 6.0, tail=2.4)
            kinds = [k for _, k in reactions]
            self.assertIn("laugh", kinds)
            self.assertIn("applause", kinds)
            self.assertEqual(len(reactions), len(windows))

            out = os.path.join(tmp, "mixed.wav")
            sfx.mix_sfx(wav, out, reactions, 8.4, volume=0.45)
            with wave.open(out, "rb") as w:
                self.assertEqual(w.getnchannels(), 2)
                self.assertEqual(w.getframerate(), sfx.SR)
                frames = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            self.assertGreater(float(np.sqrt(np.mean(frames ** 2))), 0.01)
            self.assertLessEqual(float(np.max(np.abs(frames))), 0.96)

    def test_stage_fx_frame_differs_during_cheer(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "speech.wav")
            _write_tone_wav(wav, dur=4.0)
            x = A.decode_mono16k(wav)
            env = A.envelope(x, 30, 180, 4.0)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=env, hopen=env * 0.5, envs=env)
            caps_dir = os.path.join(tmp, "caps")
            C.render_images(caps_dir, ["Hello"], "", "ROAST NIGHT", "")

            base_spec = {
                "char": "mic_didi", "caps_dir": caps_dir, "timing": [[0.0, 4.0]], "exprs": ["laughing"],
                "n_chunks": 1, "dur": 4.0, "total": 6.0, "env_path": env_path, "caption_y": 1380,
                "punch": True, "spoiler_secs": 4.2, "stage_fx": True, "laugh_windows": [[1.5, 3.8, "laugh"]],
            }
            r_fx = render.Renderer(base_spec)
            f_idle = r_fx.frame(15)
            f_cheer = r_fx.frame(65)
            self.assertEqual(f_idle.shape, (1920, 1080, 3))
            # Audience hand-raising & moving lights visibly change the lower crowd zone & upper stage
            self.assertGreater(float(np.abs(f_cheer[1560:1760].astype(np.float32) - f_idle[1560:1760].astype(np.float32)).mean()), 0.5)

            r_plain = render.Renderer({**base_spec, "stage_fx": False, "laugh_windows": []})
            f_plain = r_plain.frame(65)
            self.assertGreater(float(np.abs(f_cheer[:200].astype(np.float32) - f_plain[:200].astype(np.float32)).mean()), 1.0)

    def test_end_to_end_preview_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "speech.wav")
            _write_tone_wav(wav, dur=4.0)
            out_mp4 = os.path.join(tmp, "preview.mp4")
            chunks = [{"text": "Pehla joke", "expr": "smirk"}, {"text": "Punchline!", "expr": "laughing"}]
            timing = [[0.0, 2.0], [2.0, 4.0]]
            render.render_video(wav, chunks, timing, "mic_didi", out_mp4, preview_seconds=2.5,
                                workers=1, stage_fx=True, auto_laugh=True, laugh_volume=0.45)
            self.assertTrue(os.path.isfile(out_mp4))
            self.assertGreater(os.path.getsize(out_mp4), 50_000)

    def test_16_9_landscape_render_and_framing(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "speech.wav")
            _write_tone_wav(wav, dur=4.0)
            out_mp4 = os.path.join(tmp, "preview_16_9.mp4")
            chunks = [{"text": "Wide stage test!", "expr": "laughing"}]
            timing = [[0.0, 4.0]]
            render.render_video(wav, chunks, timing, "mic_didi", out_mp4, preview_seconds=2.0,
                                workers=1, stage_fx=True, auto_laugh=True, aspect="16:9")
            self.assertTrue(os.path.isfile(out_mp4))
            self.assertGreater(os.path.getsize(out_mp4), 50_000)

    def test_custom_stage_styles_and_watermark(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "speech.wav")
            _write_tone_wav(wav, dur=3.0)
            x = A.decode_mono16k(wav)
            env = A.envelope(x, 30, 120, 3.0)
            env_path = os.path.join(tmp, "env.npz")
            np.savez(env_path, env=env, hopen=env * 0.5, envs=env)
            caps_dir = os.path.join(tmp, "caps")
            C.render_images(caps_dir, ["Hello"], "", "ROAST NIGHT", "",
                            watermark_name="Mic Down", watermark_handle="micd.own")
            self.assertTrue(os.path.isfile(os.path.join(caps_dir, "watermark.png")))

            base_spec = {
                "char": "new_character", "caps_dir": caps_dir, "timing": [[0.0, 3.0]], "exprs": ["laughing"],
                "n_chunks": 1, "dur": 3.0, "total": 4.0, "env_path": env_path, "caption_y": 720,
                "punch": True, "spoiler_secs": 4.2, "width": 1920, "height": 1080,
                "bg_style": "curtain", "lighting": "neon", "audience_type": "subtle",
                "audience_pos": "sides", "watermark_pos": "top-right", "watermark_opacity": 0.85,
                "laugh_windows": [[0.5, 2.8, "laugh"]],
            }
            f_curtain = render.Renderer(base_spec).frame(30)
            f_minimal = render.Renderer({**base_spec, "bg_style": "minimal", "lighting": "warm",
                                         "audience_type": "none", "watermark_pos": "bottom-left"}).frame(30)
            self.assertEqual(f_curtain.shape, (1080, 1920, 3))
            self.assertGreater(float(np.abs(f_curtain.astype(np.float32) - f_minimal.astype(np.float32)).mean()), 4.0)

    def test_module4_retention_sfx_planner_and_weighted_mix(self):
        sfx.ensure_movie_audio_assets()
        durs = sfx.clip_durations()
        self.assertIn("pop", durs)
        self.assertGreater(durs["pop"], 0.05)

        chunks = [
            {"text": "Wait before you scroll!", "expr": "deadpan", "cam": "wide", "sfx": []},
            {"text": "Close line throttled", "expr": "shocked", "cam": "shake", "sfx": []},
            {"text": "Explicit user cue", "expr": "smirk", "cam": "closeup", "sfx": ["ping"]},
            {"text": "Big twist payoff!", "expr": "shocked", "cam": "closeup", "sfx": []},
            {"text": "Pan exit joke!", "expr": "smirk", "cam": "pan_right", "sfx": []},
        ]
        timing = [[0.0, 0.9], [0.9, 1.8], [2.4, 3.6], [4.2, 5.4], [6.8, 7.9]]
        cues = sfx.plan_retention_sfx(chunks, timing, 8.0, scene_transition="whip_pan", is_first_scene=True, cooldown=2.2)
        self.assertEqual(cues[0][1], "pop")
        # Turn 1 (0.9s) skipped due to cooldown after Frame-0 pop; Turn 2 (2.4s) skipped because explicit sfx exists
        times = [round(c[0], 2) for c in cues]
        self.assertNotIn(0.9, times)
        self.assertNotIn(2.4, times)
        kinds = [c[1] for c in cues]
        self.assertIn("vine_boom", kinds)
        self.assertIn("whoosh", kinds)

        sc2_cues = sfx.plan_retention_sfx(chunks[:1], timing[:1], 1.2, scene_transition="whip_pan", is_first_scene=False)
        self.assertEqual(sc2_cues[0][1], "whoosh")

        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "speech.wav")
            _write_tone_wav(wav, dur=8.2)
            out = os.path.join(tmp, "ret_mix.wav")
            sfx.mix_movie_audio(wav, out, [], cues, [[0.0, 8.2, "quirky"]], 8.2, sfx_volume=0.45, bgm_volume=0.22)
            with wave.open(out, "rb") as w:
                self.assertEqual(w.getnchannels(), 2)
                frames = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
            self.assertLessEqual(float(np.max(np.abs(frames))), 0.96)
            self.assertGreater(float(np.abs(frames[:int(0.1 * sfx.SR)]).max()), 0.01)


if __name__ == "__main__":
    unittest.main()
