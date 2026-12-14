"""Tests for TTS/render chunk progress callbacks, ETA computation, and async audio job APIs."""
import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

import app as web_app
from studio import cinema as CIN
from studio import tts


def _fake_speak_fn(sr=16000, secs=0.25):
    def _speak(text):
        n = int(sr * secs)
        return (np.ones(n, dtype=np.int16) * 1000) if text else np.zeros(0, dtype=np.int16)
    return sr, _speak


class ProgressEtaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="prog_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_tts_synthesize_progress_callbacks(self):
        chunks = [
            {"text": "First joke line.", "expr": "idle"},
            {"text": "Second punchline!", "expr": "laugh"},
        ]
        events = []
        sr, say = _fake_speak_fn()
        wav = os.path.join(self.tmp, "single.wav")
        timing, dur = tts.synthesize(
            chunks, sr, say, wav,
            progress=lambda d, tot, msg="": events.append((d, tot, msg)),
        )
        self.assertEqual(len(timing), 2)
        self.assertGreater(dur, 0.3)
        self.assertEqual(events[0][0], 0)
        self.assertEqual(events[-1][0], 2)
        self.assertEqual(events[-1][1], 2)

    def test_tts_dialogue_progress_callbacks(self):
        chunks = [
            {"text": "Hello", "speaker": "mic", "expr": "idle"},
            {"text": "Hi there", "speaker": "didi", "expr": "idle"},
        ]
        events = []
        speakers = {"mic": _fake_speak_fn(), "didi": _fake_speak_fn()}
        wav = os.path.join(self.tmp, "dialogue.wav")
        timing, dur = tts.synthesize_dialogue(
            chunks, speakers, wav,
            progress=lambda d, tot, msg="": events.append((d, tot, msg)),
        )
        self.assertEqual(len(timing), 2)
        self.assertGreater(dur, 0.3)
        self.assertEqual(events[0][0], 0)
        self.assertEqual(events[-1][0], 2)
        self.assertTrue(any("mic" in e[2] for e in events))

    def test_cinema_scene_audio_progress_callbacks(self):
        chunks = [
            {"text": "Line one", "speaker": "boy", "turn_idx": 0, "expr": "idle"},
            {"text": "Line two", "speaker": "girl", "turn_idx": 1, "expr": "happy"},
        ]
        speakers = {"boy": _fake_speak_fn(24000), "girl": _fake_speak_fn(24000)}
        cast = [{"char": "boy", "voice_mode": "auto"}, {"char": "girl", "voice_mode": "auto"}]
        events = []
        wav = os.path.join(self.tmp, "cin.wav")
        timing, dur, _src = CIN.synthesize_cinema_scene_audio(
            "", 0, chunks, speakers, cast, {}, wav,
            progress=lambda d, tot, msg="": events.append((d, tot, msg)),
        )
        self.assertEqual(len(timing), 2)
        self.assertGreater(dur, 0.3)
        self.assertEqual(events[-1][0], 2)
        self.assertEqual(events[-1][1], 2)

    def test_job_view_computes_eta_and_hides_private_fields(self):
        now = time.time()
        job = {
            "id": "j1",
            "status": "running",
            "progress": 0.25,
            "message": "Rendering frames",
            "created": now - 12.0,
            "started": now - 10.0,
        }
        v1 = web_app._job_view(job)
        self.assertAlmostEqual(v1["elapsed_seconds"], 10.0, delta=0.8)
        self.assertIsNotNone(v1["eta_seconds"])
        self.assertGreaterEqual(v1["eta_seconds"], 20)
        self.assertLessEqual(v1["eta_seconds"], 40)
        self.assertFalse(any(k.startswith("_") for k in v1))

        job.update(status="done", progress=1.0, seconds=38.0)
        v2 = web_app._job_view(job)
        self.assertEqual(v2["eta_seconds"], 0)
        self.assertEqual(v2["elapsed_seconds"], 38.0)

    def test_async_audio_job_endpoints_and_active_filter(self):
        client = TestClient(web_app.app)
        chars = client.get("/api/config").json()["characters"]
        self.assertGreaterEqual(len(chars), 2)
        c1, c2 = chars[0]["id"], chars[1]["id"]

        with patch.object(tts, "speaker", side_effect=lambda v, s="normal": _fake_speak_fn()):
            # Single speaker async audio job
            r = client.post("/api/speak/job", data={
                "script": "Hello stage! Second punchline here.",
                "character": c1,
                "voice": "voxcpm:local",
                "speed": "normal",
                "max_chars": "46",
            })
            self.assertEqual(r.status_code, 200)
            job = r.json()
            self.assertEqual(job["kind"], "audio")

            # Active render endpoint should ignore audio jobs
            active = client.get("/api/jobs/active").json()
            if active["job"] is not None:
                self.assertNotEqual(active["job"]["kind"], "audio")

            for _ in range(40):
                st = client.get(f"/api/jobs/{job['id']}").json()
                if st["status"] in ("done", "error"):
                    break
                time.sleep(0.05)
            self.assertEqual(st["status"], "done", st.get("message"))
            self.assertIn("result", st)
            self.assertIn("audio_id", st["result"])
            self.assertGreaterEqual(len(st["result"]["rows"]), 1)

            # Multi-speaker async dialogue audio job
            r2 = client.post("/api/dialogue/speak/job", json={
                "cast": [
                    {"char": c1, "voice": "voxcpm:local", "speed": "normal"},
                    {"char": c2, "voice": "piper:en", "speed": "normal"},
                ],
                "script": f"{c1}: Hey!\n{c2}: Yo!",
                "max_chars": 46,
            })
            self.assertEqual(r2.status_code, 200)
            j2 = r2.json()
            for _ in range(40):
                st2 = client.get(f"/api/jobs/{j2['id']}").json()
                if st2["status"] in ("done", "error"):
                    break
                time.sleep(0.05)
            self.assertEqual(st2["status"], "done", st2.get("message"))
            self.assertEqual(len(st2["result"]["rows"]), 2)

            # Cleanup temporary generated WAVs
            for aid in (st["result"]["audio_id"], st2["result"]["audio_id"]):
                p = os.path.join(web_app.UPLOAD_DIR, aid)
                if os.path.isfile(p):
                    os.remove(p)


if __name__ == "__main__":
    unittest.main()
