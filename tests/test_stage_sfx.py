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


if __name__ == "__main__":
    unittest.main()
