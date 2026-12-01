"""Dependency manifest: the pins match what is installed, every pinned package has a licence entry, and GPL components are flagged.
Run: python3 -m unittest tests.test_manifest -v"""
import importlib.metadata as md
import json
import os
import re
import unittest

HERE = os.path.join(os.path.dirname(__file__), "..")


class ManifestTests(unittest.TestCase):
    def pins(self):
        out = {}
        for line in open(os.path.join(HERE, "requirements.txt")):
            m = re.match(r"^([A-Za-z0-9_.-]+)==([^\s#]+)", line.strip())
            if m:
                out[m.group(1)] = m.group(2)
        return out

    def test_pins_match_the_installed_versions(self):
        for name, ver in self.pins().items():
            self.assertEqual(md.version(name), ver, name)

    def test_every_pin_has_a_licence_entry_with_a_value(self):
        manifest = json.load(open(os.path.join(HERE, "licenses.json")))
        names = {d["name"]: d for d in manifest["dependencies"]}
        for name in self.pins():
            self.assertIn(name, names)
            self.assertTrue(names[name]["license"], name)
            self.assertIn(names[name]["commercial_use"].split(" ")[0], ("yes", "check"), name)

    def test_gpl_components_are_flagged_not_hidden(self):
        manifest = json.load(open(os.path.join(HERE, "licenses.json")))
        ff = next(d for d in manifest["dependencies"] if d["name"] == "ffmpeg")
        self.assertIn("GPL", ff["license"])
        self.assertIn("LGPL", ff["commercial_use"])


if __name__ == "__main__":
    unittest.main()
