import copy, json, os, shutil, tempfile, unittest

from studio import config, maker
from studio import marks as M
from tests.figures import figure, png

REAL_MIC = os.path.join(config.CHAR_DIR, "mic_bhai")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = maker.DRAFT_DIR, maker.CHAR_DIR
        maker.DRAFT_DIR = os.path.join(self.tmp, "drafts")
        maker.CHAR_DIR = os.path.join(self.tmp, "characters")
        os.makedirs(maker.CHAR_DIR)

    def tearDown(self):
        maker.DRAFT_DIR, maker.CHAR_DIR = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def new_draft(self, name="Uncle"):
        d = maker.create(name)
        return maker.add_image(d["id"], "deadpan", png(figure()))

    def read(self, folder, name="character.json"):
        with open(os.path.join(maker.CHAR_DIR, folder, name), encoding="utf-8") as f:
            return json.load(f)


class Drafts(Base):
    def test_base_comes_first(self):
        d = maker.create("x")
        with self.assertRaisesRegex(ValueError, "base"):
            maker.add_image(d["id"], "angry", png(figure(mood=8)))
        with self.assertRaisesRegex(ValueError, "base"):
            maker.save(d["id"])

    def test_refused_image_leaves_no_slot(self):
        d = self.new_draft()
        with self.assertRaises(ValueError):
            maker.add_image(d["id"], "angry", b"not a picture")
        self.assertNotIn("angry", maker.load(d["id"])["images"])

    def test_replacing_the_base_flags_the_others(self):
        d = self.new_draft()
        d = maker.add_image(d["id"], "angry", png(figure(mood=8)))
        self.assertFalse(d["images"]["angry"]["flag"])
        d = maker.add_image(d["id"], "deadpan", png(figure(scale=0.95)))
        self.assertTrue(d["images"]["angry"]["flag"])
        d = maker.update(d["id"], {"checked": "angry"})
        self.assertFalse(d["images"]["angry"]["flag"])

    def test_base_marks_reach_only_unadjusted_expressions(self):
        d = self.new_draft()
        for e in ("angry", "wink"):
            d = maker.add_image(d["id"], e, png(figure(mood=6)))
        own = copy.deepcopy(M.DEFAULT_MARKS)
        own["mouth"] = [[340, 640], [384, 646], [430, 640]]
        maker.set_marks(d["id"], "angry", own)
        base = copy.deepcopy(M.DEFAULT_MARKS)
        base["mouth"] = [[320, 610], [384, 618], [448, 610]]
        d = maker.set_marks(d["id"], "deadpan", base)
        self.assertEqual(maker.effective_marks(d, "angry")["mouth"], own["mouth"])
        self.assertEqual(maker.effective_marks(d, "wink")["mouth"], base["mouth"])
        self.assertFalse(maker.effective_marks(d, "wink")["blink"])
        d = maker.set_marks(d["id"], "angry", None)
        self.assertEqual(maker.effective_marks(d, "angry")["mouth"], base["mouth"])

    def test_save_never_overwrites_and_handles_hindi_names(self):
        self.assertEqual(maker.save(self.new_draft("Uncle")["id"]), "uncle")
        self.assertEqual(maker.save(self.new_draft("Uncle")["id"]), "uncle_2")
        self.assertEqual(self.read("uncle_2")["name"], "Uncle 2")
        self.assertEqual(maker.save(self.new_draft("चाचा")["id"]), "character")
        self.assertEqual(self.read("character")["name"], "चाचा")
        cfg = self.read("uncle")
        self.assertEqual(cfg["size"], [768, 1376])
        self.assertEqual(list(cfg["expressions"]), ["deadpan"])
        self.assertEqual(maker.list_drafts(), [])

    def test_editing_mic_bhai_without_changes_keeps_him_as_he_was(self):
        shutil.copytree(REAL_MIC, os.path.join(maker.CHAR_DIR, "mic_bhai"))
        before = self.read("mic_bhai")
        d = maker.open_character("mic_bhai")
        self.assertEqual(maker.open_character("mic_bhai")["id"], d["id"])
        maker.save(d["id"])
        self.assertEqual(self.read("mic_bhai"), before)
        self.assertEqual(self.read("mic_bhai", "character.json.bak"), before)
        for e in before["expressions"].values():
            with open(os.path.join(REAL_MIC, e["file"]), "rb") as a, \
                    open(os.path.join(maker.CHAR_DIR, "mic_bhai", e["file"]), "rb") as b:
                self.assertEqual(a.read(), b.read(), e["file"])

    def test_changing_blink_keeps_mic_bhais_own_mouth_curve(self):
        shutil.copytree(REAL_MIC, os.path.join(maker.CHAR_DIR, "mic_bhai"))
        before = self.read("mic_bhai")
        d = maker.open_character("mic_bhai")
        self.assertFalse(d["changed"])
        marks = dict(maker.effective_marks(d, "smirk"), blink=False)
        self.assertTrue(maker.set_marks(d["id"], "smirk", marks)["changed"])
        maker.save(d["id"])
        after = self.read("mic_bhai")["expressions"]["smirk"]
        self.assertEqual(after["mouth"], before["expressions"]["smirk"]["mouth"])
        self.assertFalse(after["blink"])

    def test_adding_an_expression_to_mic_bhai(self):
        shutil.copytree(REAL_MIC, os.path.join(maker.CHAR_DIR, "mic_bhai"))
        before = self.read("mic_bhai")
        d = maker.open_character("mic_bhai")
        with open(os.path.join(REAL_MIC, "smirk.png"), "rb") as f:
            maker.add_image(d["id"], "angry", f.read())
        maker.save(d["id"])
        after = self.read("mic_bhai")
        self.assertEqual({k: v for k, v in after["expressions"].items() if k != "angry"},
                         {k: v for k, v in before["expressions"].items() if k != "angry"})
        self.assertEqual(after["head_mask"], before["head_mask"])
        self.assertIn("angry", after["expressions"])


if __name__ == "__main__":
    unittest.main()
