"""Regression tests for VoxCPM CPU optimization, emotion-tag separation, and speaker consistency."""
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
from unittest.mock import MagicMock

import numpy as np

from studio import pipeline, script_parse as SP, tts, voxcpm_bridge as VOX
from studio.config import load_tag_map
from tools import voxcpm_server as VSRV


def _wav_bytes(sr=48000, secs=0.8, freq=220.0):
    t = np.linspace(0, secs, int(sr * secs), endpoint=False)
    pcm = (np.sin(2 * math.pi * freq * t) * 14000).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class VoxcpmConsistencyAndOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="vox_cons_")
        self._orig_cfg = VOX.VOXCPM_CFG_PATH
        self._orig_ref = VOX.VOXCPM_REF_DIR
        self._orig_tts_cache = tts.TTS_CACHE_DIR
        VOX.VOXCPM_CFG_PATH = os.path.join(self.tmp, "voxcpm_config.json")
        VOX.VOXCPM_REF_DIR = os.path.join(self.tmp, "voxcpm_refs")
        tts.TTS_CACHE_DIR = os.path.join(self.tmp, "tts_cache")

    def tearDown(self):
        VOX.VOXCPM_CFG_PATH = self._orig_cfg
        VOX.VOXCPM_REF_DIR = self._orig_ref
        tts.TTS_CACHE_DIR = self._orig_tts_cache
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_emotion_tags_separated_from_spoken_text(self):
        script = (
            "[deadpan] नमस्कार दोस्तों।\n"
            "[shock] अरे! ये क्या हो गया?\n"
            "[confused] लेकिन ऐसा क्यों हुआ?\n"
            "[angry] अब तो हद हो गई!\n"
            "[smug] मैंने पहले ही कहा था!\n"
        )
        chunks = SP.parse_script(script, load_tag_map(), {"deadpan", "shocked", "confused", "angry", "smirk"}, max_chars=46, breaks=True)
        self.assertGreaterEqual(len(chunks), 5)
        for ch in chunks:
            self.assertNotIn("[", ch["text"])
            self.assertNotIn("]", ch["text"])
            self.assertNotIn("[", tts._spoken(ch["text"]))

        emo, spoken = SP.extract_emotion_and_spoken("[deadpan] December में दो चीज़ें पक्की हैं: ठंड।", load_tag_map())
        self.assertEqual(emo, "deadpan")
        self.assertEqual(spoken, "December में दो चीज़ें पक्की हैं: ठंड।")
        self.assertEqual(tts._spoken("[laugh] हाहा! बहुत बढ़िया।"), "हाहा! बहुत बढ़िया।")

    def test_hindi_sentence_chunker_preserves_punctuation_and_limits(self):
        long_hi = (
            "पहला वाक्य यहाँ पूरा होता है। दूसरा वाक्य भी सुनिए! क्या तीसरा वाक्य काम करता है? "
            "चौथा वाक्य कॉमेडी के लिए है। पाँचवाँ वाक्य अगले बैच में जाना चाहिए।"
        )
        batches = VOX.chunk_hindi_sentences(long_hi, max_sentences=3, max_chars=320)
        self.assertEqual(len(batches), 2)
        self.assertTrue(batches[0].endswith("?"))
        self.assertTrue(batches[1].endswith("।"))

    def test_zero_shot_auto_anchor_and_consistent_seed_and_retry(self):
        received = []
        fail_state = {"calls": 0}
        wav_reply = _wav_bytes(sr=48000, secs=1.0)

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok","sample_rate":48000}')

            def do_POST(self):
                fail_state["calls"] += 1
                ln = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(ln).decode("utf-8"))
                # Simulate transient failure once on chunk 2; retry must recover without regenerating chunk 1
                if fail_state["calls"] == 2:
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"Transient busy")
                    return
                received.append(body)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(wav_reply)

        srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            VOX.save_voxcpm_config(url=f"http://127.0.0.1:{port}", model="openbmb/VoxCPM2", steps=6)
            script = (
                "[deadpan] नमस्कार दोस्तों।\n"
                "[pause]\n"
                "[shock] अरे! ये क्या हो गया?\n"
                "[confused] लेकिन ऐसा क्यों हुआ?\n"
                "[angry] अब तो हद हो गई!\n"
                "[smug] मैंने पहले ही कहा था!"
            )
            out_wav = os.path.join(self.tmp, "out.wav")
            chunks, timing, _notes, dur = pipeline.speak(script, "mic_bhai", "voxcpm:default", "normal", out_wav)
            self.assertGreater(dur, 1.5)
            self.assertEqual(len(chunks), len(timing))
            # Due to [pause] between line 1 and lines 2-5, 2 batches should be sent (+1 retry = 3 POST attempts, 2 successes)
            self.assertEqual(len(received), 2)
            # Chunk 1 anchored; Chunk 2 MUST carry prompt_wav_b64 from Chunk 1, same seed & timesteps=6
            self.assertNotIn("prompt_wav_b64", received[0])
            self.assertIn("prompt_wav_b64", received[1])
            self.assertEqual(received[0]["seed"], received[1]["seed"])
            self.assertEqual(received[0]["inference_timesteps"], 6)
            self.assertEqual(received[1]["inference_timesteps"], 6)
            self.assertFalse(received[1]["use_continuation"])
            for r in received:
                self.assertNotIn("[", r["text"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_server_prompt_cache_reused_across_emotions(self):
        VSRV._PROMPT_CACHE.clear()
        fake_model = MagicMock()
        fake_model.tts_model.build_prompt_cache.return_value = {"mode": "reference", "ref_audio_feat": "cached"}
        wav_b = _wav_bytes(sr=24000, secs=0.5)
        c1 = VSRV._get_or_build_prompt_cache(fake_model, wav_b, None, "ignored", False)
        c2 = VSRV._get_or_build_prompt_cache(fake_model, wav_b, None, "ignored", False)
        self.assertIs(c1, c2)
        fake_model.tts_model.build_prompt_cache.assert_called_once()
        emo, clean = VSRV._strip_tags_and_emotion("[angry] अब तो हद हो गई!")
        self.assertEqual(emo, "angry")
        self.assertEqual(clean, "अब तो हद हो गई!")

    def test_module2_tts_disk_cache_and_partial_edit_anchor_reuse(self):
        self.assertLessEqual(tts.LEAD_IN, 0.05)
        self.assertLessEqual(tts.GAPS["turn"], 0.20)
        self.assertGreater(tts.GAPS["pause"], tts.GAPS["turn"])

        received = []
        wav_reply = _wav_bytes(sr=48000, secs=0.85)

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok","sample_rate":48000}')

            def do_POST(self):
                ln = int(self.headers.get("Content-Length", "0"))
                received.append(json.loads(self.rfile.read(ln).decode("utf-8")))
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.end_headers()
                self.wfile.write(wav_reply)

        srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            VOX.save_voxcpm_config(url=f"http://127.0.0.1:{port}", model="openbmb/VoxCPM2", steps=6)
            _, spk1 = tts.speaker("voxcpm:default", "normal")
            a1 = spk1("Line one sets the anchor.", emotion="deadpan")
            a2 = spk1("Line two original joke.", emotion="smug")
            a3 = spk1("Line three punchline.", emotion="laugh")
            self.assertEqual(len(received), 3)
            self.assertIn("prompt_wav_b64", received[1])

            # Partial edit in fresh speaker instance: Line 1 & 3 hit cache, ONLY edited Line 2 calls server
            # AND still carries prompt_wav_b64 anchored from cached Line 1!
            received.clear()
            hits_before = tts._CACHE_STATS["hits"]
            _, spk2 = tts.speaker("voxcpm:default", "normal")
            b1 = spk2("Line one sets the anchor.", emotion="deadpan")
            b2 = spk2("Line two edited joke!", emotion="smug")
            b3 = spk2("Line three punchline.", emotion="laugh")
            self.assertEqual(len(received), 1)
            self.assertEqual(received[0]["text"], "Line two edited joke!")
            self.assertIn("prompt_wav_b64", received[0])
            self.assertTrue(np.array_equal(a1, b1))
            self.assertTrue(np.array_equal(a3, b3))
            self.assertGreaterEqual(tts._CACHE_STATS["hits"], hits_before + 2)
            self.assertGreater(len(b2), 0)
        finally:
            srv.shutdown()
            srv.server_close()

        # Verify deterministic Kokoro line caching when model is installed locally
        if tts.is_ready("kokoro:am_adam"):
            _, kspk = tts.speaker("kokoro:am_adam", "normal")
            h0 = tts._CACHE_STATS["hits"]
            k1 = kspk("Short quick cache verification test.")
            k2 = kspk("Short quick cache verification test.")
            self.assertTrue(np.array_equal(k1, k2))
            self.assertGreater(tts._CACHE_STATS["hits"], h0)


if __name__ == "__main__":
    unittest.main()
