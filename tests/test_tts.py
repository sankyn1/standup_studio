import os, tempfile, unittest, wave
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

import app as web_app
from studio import tts
from studio.config import load_tag_map
from studio.script_parse import parse_script

MIC = {"deadpan", "smirk", "wink", "point", "shrug"}
RATE = 22050


def fake_speak(text):
    """Half a second of tone per call with silence around it; nothing for text with no letters."""
    if not any(c.isalnum() for c in text):
        return np.zeros(0, dtype=np.int16)
    pad = np.zeros(RATE // 5, dtype=np.int16)
    return np.concatenate([pad, np.full(RATE // 2, 8000, dtype=np.int16), pad])


def make(chunks):
    path = os.path.join(tempfile.mkdtemp(), "a.wav")
    timing, duration = tts.synthesize(chunks, RATE, fake_speak, path)
    with wave.open(path) as w:
        seconds = w.getnframes() / w.getframerate()
    return timing, duration, seconds


class Breaks(unittest.TestCase):
    def test_pause_tags_and_paragraphs_are_marked_only_when_asked(self):
        script = "[deadpan] Pehli line yahan hai. [pause] Doosri line yahan hai.\nTeesri line yahan hai."
        chunks = parse_script(script, load_tag_map(), MIC, breaks=True)
        self.assertEqual([c.get("gap") for c in chunks], ["pause", "para", "para"])
        self.assertTrue(all("gap" not in c for c in parse_script(script, load_tag_map(), MIC)))


class Synthesize(unittest.TestCase):
    def test_timing_follows_the_audio(self):
        chunks = [{"text": "एक लाइन।"}, {"text": "दूसरी लाइन,", "gap": "pause"}, {"text": "तीसरी लाइन"}]
        timing, duration, seconds = make(chunks)
        self.assertAlmostEqual(duration, seconds, places=3)
        self.assertEqual(timing[0][0], 0)
        self.assertEqual([timing[0][1], timing[1][1]], [timing[1][0], timing[2][0]])
        self.assertAlmostEqual(timing[-1][1], duration, places=2)
        first, second = (e - s for s, e in timing[:2])
        self.assertGreater(second, first + 0.25)         # the [pause] is audible (first also has the lead-in)
        self.assertLess(first, 1.2)                      # the voice's own silence is trimmed

    def test_a_line_with_nothing_to_say_still_gets_time(self):
        timing, _, _ = make([{"text": "..."}, {"text": "हाँ"}])
        self.assertGreater(timing[0][1] - timing[0][0], 0.2)

    def test_bad_choices_are_explained(self):
        with self.assertRaisesRegex(ValueError, "voice"):
            tts.speaker("../../etc", "normal")
        with self.assertRaisesRegex(ValueError, "speed"):
            tts.speaker(tts.VOICES[0]["id"], "warp")

    @unittest.skipUnless(all(tts.is_ready(v["id"]) for v in tts.VOICES), "voices not downloaded")
    def test_real_voices_speak(self):
        for voice in tts.VOICES:
            rate, speak = tts.speaker(voice["id"], "normal")
            sample_text = "Wait, did you push directly to main?" if voice["lang"].startswith("en") else "देख रहा है बिनोद?"
            samples = speak(sample_text)
            self.assertGreater(len(samples), rate // 2, voice["id"])
            self.assertGreater(np.abs(samples).max(), 3000, voice["id"])

    @unittest.skipUnless(tts.is_ready("kokoro:am_adam"), "kokoro model not downloaded")
    def test_kokoro_hindi_and_english_voices(self):
        for vid, text in (("kokoro:hm_omega", "देख रहा है बिनोद?"), ("kokoro:am_adam", "Hello from Standup Studio!")):
            rate, speak = tts.speaker(vid, "fast")
            self.assertEqual(rate, 24000)
            samples = speak(text)
            self.assertEqual(samples.dtype, np.int16)
            self.assertGreater(len(samples), rate // 2)
            self.assertGreater(np.abs(samples).max(), 3000)
            self.assertEqual(len(speak("...")), 0)


class SpeakApi(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web_app.app)
        patcher = mock.patch.object(tts, "speaker", lambda voice, speed: (RATE, fake_speak))
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, script):
        return self.client.post("/api/speak", data={"script": script, "character": "mic_bhai",
                                                    "voice": tts.VOICES[0]["id"]})

    def test_script_only_gives_audio_and_timed_captions(self):
        data = self.post("[deadpan] पंचायत का नया सीज़न देखा? [pause] सचिव जी फिर आ गए!").json()
        self.addCleanup(os.remove, os.path.join(web_app.UPLOAD_DIR, data["audio_id"]))
        self.assertEqual(len(data["rows"]), 2)
        self.assertEqual(data["rows"][0]["end"], data["rows"][1]["start"])
        self.assertEqual(data["notes"], [])
        audio = self.client.get("/api/audio/" + data["audio_id"])
        self.assertEqual(audio.status_code, 200)
        self.assertEqual(audio.content[:4], b"RIFF")

    def test_roman_letters_get_a_warning(self):
        data = self.post("Bhai, aap logon ne dekha?").json()
        self.addCleanup(os.remove, os.path.join(web_app.UPLOAD_DIR, data["audio_id"]))
        self.assertIn("देवनागरी", data["notes"][0])

    def test_english_kokoro_voice_gets_no_hindi_warning(self):
        res = self.client.post("/api/speak", data={"script": "Hello everyone, welcome to the show!",
                                                  "character": "mic_bhai", "voice": "kokoro:am_adam"}).json()
        self.addCleanup(os.remove, os.path.join(web_app.UPLOAD_DIR, res["audio_id"]))
        self.assertEqual(res["notes"], [])

    def test_empty_script_and_unknown_audio(self):
        self.assertEqual(self.post("  [pause] ").status_code, 400)
        self.assertEqual(self.client.get("/api/audio/..%2Fapp.py").status_code, 404)


if __name__ == "__main__":
    unittest.main()
