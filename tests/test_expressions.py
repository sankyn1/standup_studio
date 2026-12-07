import json, os, unittest

from studio import expressions as E
from studio.config import ROOT, load_tag_map
from studio.script_parse import parse_script

MIC = {"deadpan", "smirk", "wink", "point", "shrug"}


class Expressions(unittest.TestCase):
    def test_fallback_chain(self):
        self.assertEqual(E.NAMES[0], "deadpan")
        self.assertEqual(len(E.NAMES), 11)
        self.assertEqual(E.resolve("angry", MIC), "smirk")
        self.assertEqual(E.resolve("laughing", MIC), "wink")
        self.assertEqual(E.resolve("angry", {"deadpan"}), "deadpan")
        self.assertEqual(E.resolve("nonsense", MIC), "deadpan")
        self.assertEqual(E.resolve("angry", E.NAMES), "angry")

    def test_mic_bhai_captions_unchanged(self):
        with open(os.path.join(ROOT, "tests", "baseline.json"), encoding="utf-8") as f:
            baseline = json.load(f)
        for name, expected in baseline.items():
            with open(os.path.join(ROOT, "examples", name + ".txt"), encoding="utf-8") as f:
                self.assertEqual(parse_script(f.read(), load_tag_map(), MIC), expected, name)

    def test_new_expressions_used_when_available(self):
        def exprs(script, have):
            return [c["expr"] for c in parse_script(script, load_tag_map(), set(have))]
        self.assertEqual(exprs("[annoyed] Main bilkul khush nahi hoon.", E.NAMES), ["angry"])
        self.assertEqual(exprs("[annoyed] Main bilkul khush nahi hoon.", MIC), ["smirk"])
        self.assertEqual(exprs("[thinking] Kya sach mein aisa hai?", E.NAMES), ["thinking"])
        self.assertEqual(exprs("[thinking] Kya sach mein aisa hai?", MIC), ["point"])


if __name__ == "__main__":
    unittest.main()
