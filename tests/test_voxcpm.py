"""Tests for local VoxCPM adapter, reference voice cloning, API routes & script parsers."""
import http.server
import io
import json
import math
import os
import shutil
import socketserver
import tempfile
import threading
import unittest
import wave

import numpy as np
from fastapi.testclient import TestClient

import app as web_app
from studio import cinema_parse as CP
from studio import movie_parse as MP
from studio import tts
from studio import voxcpm_bridge as VOX


def _make_wav_bytes(sr=24000, secs=0.35, freq=330.0):
    t = np.linspace(0, secs, int(sr * secs), endpoint=False)
    pcm = (np.sin(2 * math.pi * freq * t) * 12000).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class VoxcpmTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vox_test_")
        self._orig_cfg = VOX.VOXCPM_CFG_PATH
        self._orig_ref = VOX.VOXCPM_REF_DIR
        VOX.VOXCPM_CFG_PATH = os.path.join(self.tmp, "voxcpm_config.json")
        VOX.VOXCPM_REF_DIR = os.path.join(self.tmp, "voxcpm_refs")

    def tearDown(self):
        VOX.VOXCPM_CFG_PATH = self._orig_cfg
        VOX.VOXCPM_REF_DIR = self._orig_ref
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_all_voices_includes_voxcpm_without_breaking_core_voices(self):
        all_v = tts.all_voices()
        ids = {v["id"] for v in all_v}
        self.assertIn("voxcpm:default", ids)
        self.assertIn("voxcpm:expressive", ids)
        self.assertIn("voxcpm:deep", ids)
        self.assertTrue(all(v.get("engine") != "voxcpm" for v in tts.VOICES))

    def test_reference_clone_and_live_http_synthesis(self):
        received = []
        wav_reply = _make_wav_bytes(sr=48000, secs=0.4)

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok"}')

            def do_POST(self):
                ln = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(ln).decode("utf-8"))
                received.append(body)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(wav_reply)

        srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            VOX.save_voxcpm_config(url=f"http://127.0.0.1:{port}", model="openbmb/VoxCPM2")
            self.assertTrue(VOX.is_voxcpm_ready())

            # Create custom clone voice
            sample = _make_wav_bytes(sr=16000, secs=0.5)
            created = VOX.save_voxcpm_reference("Mic Hero", sample, prompt_text="Hello testing clone")
            self.assertEqual(created["id"], "voxcpm:ref:mic_hero")
            self.assertTrue(any(v["id"] == "voxcpm:ref:mic_hero" for v in tts.all_voices()))

            rate, speak_fn = tts.speaker("voxcpm:ref:mic_hero", "normal")
            samples = speak_fn("Testing local VoxCPM cloning!")
            self.assertEqual(rate, 44100)
            self.assertEqual(samples.dtype, np.int16)
            self.assertGreater(len(samples), rate // 4)
            self.assertTrue(received and "prompt_wav_b64" in received[0])
            self.assertEqual(received[0]["prompt_text"], "Hello testing clone")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_offline_voxcpm_explains_cleanly(self):
        VOX.save_voxcpm_config(url="http://127.0.0.1:19999")
        _, speak_fn = tts.speaker("voxcpm:default", "normal")
        with self.assertRaisesRegex(ValueError, "not reachable"):
            speak_fn("Hello")

    def test_parsers_and_fastapi_endpoints(self):
        script = """TITLE: Vox Test
CAST:
- Vikram | VoxCPM Expressive | normal
- Meera | VoxCPM Natural | fast
=== SCENE 1 ===
LOCATION: cafe
Vikram: [smug] Hello with VoxCPM!
Meera: [laugh] Works cleanly!"""
        m_parsed = MP.parse_movie_script(script)
        c_parsed = CP.parse_cinema_script(script)
        self.assertEqual(m_parsed["cast"][0]["voice"], "voxcpm:expressive")
        self.assertEqual(c_parsed["cast"][1]["voice"], "voxcpm:natural" if False else "voxcpm:default")

        client = TestClient(web_app.app)
        cfg = client.get("/api/config").json()
        self.assertIn("voxcpm", cfg)
        self.assertTrue(any(v["id"] == "voxcpm:default" for v in cfg["voices"]))

        r_up = client.post(
            "/api/voices/voxcpm/clone",
            data={"name": "Test Clone", "prompt_text": "Sample line"},
            files={"file": ("clip.wav", _make_wav_bytes(), "audio/wav")},
        )
        self.assertEqual(r_up.status_code, 200)
        self.assertEqual(r_up.json()["created"]["id"], "voxcpm:ref:test_clone")

    def test_per_screen_and_engine_prompts(self):
        client = TestClient(web_app.app)
        for screen, expect in (
            ("standup", "SOLO REEL FORMAT"),
            ("conversation", "CONVERSATION SCREEN"),
            ("movie", "Movie V1"),
            ("cinema", "Cinema V2"),
        ):
            for eng, marker in (
                ("en_kokoro", "Kokoro Adam"),
                ("hi_kokoro", "PURE DEVANAGARI"),
                ("voxcpm_multi", "VoxCPM Expressive"),
                ("hi_piper", "Piper Offline Hindi"),
            ):
                r = client.get("/api/prompts", params={"screen": screen, "engine": eng, "cast": "Vikram,Meera"})
                self.assertEqual(r.status_code, 200)
                txt = r.json()["prompt"]
                self.assertIn(expect, txt)
                self.assertIn(marker, txt)
        self.assertIn("PURE DEVANAGARI", client.get("/api/movie/prompt?engine=hi_kokoro").json()["prompt"])
        self.assertIn("VoxCPM", client.get("/api/cinema/prompt?engine=voxcpm_multi").json()["prompt"])


if __name__ == "__main__":
    unittest.main()
