"""The iPhone app's outfit rules (app/OutfitBuddy/OBOutfitCore.c): the vibe picker's presets, the stacking order
with the jacket toggle, the weather line, the Doesn't work reasons and checks, and the tag change words.

The app is Objective-C built with Theos for iOS, which cannot run here; its rules are plain C so the host's
cc builds and runs app/tests/outfit_core_test.c. Skipped when there is no cc."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

from outfit_buddy import feedback, picker  # noqa: E402

APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


@unittest.skipUnless(CC, "no C compiler")
class AppOutfitCoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ob-outfit-core-")
        cls.exe = os.path.join(cls.tmp, "outfit_core_test")
        subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                        os.path.join(APP, "OBCore.c"), os.path.join(APP, "OBOutfitCore.c"),
                        os.path.join(ROOT, "app", "tests", "outfit_core_test.c"),
                        "-o", cls.exe], check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_outfit_core_checks_pass(self):
        r = subprocess.run([self.exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)

    def test_reasons_match_the_server(self):
        """The Doesn't work chips are the server's reasons (server/outfit_buddy/feedback.py), in its order."""
        r = subprocess.run([self.exe, "reasons"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tuple(r.stdout.split()), tuple(feedback.REASONS))

    def test_vibes_match_the_server(self):
        """The vibe picker's presets are the server's (server/outfit_buddy/picker.py VIBES)."""
        with open(os.path.join(APP, "OBOutfitCore.c")) as f:
            core = f.read()
        words = re.search(r'vibe_names\[[A-Z_]+\] = \{([^}]*)\}', core).group(1)
        self.assertEqual(tuple(re.findall(r'"([a-z -]+)"', words)), tuple(picker.VIBES))

    def test_new_files_are_built(self):
        """Every app source file is in the Makefile, so the .ipa holds the outfit screens."""
        with open(os.path.join(APP, "Makefile")) as f:
            makefile = f.read()
        for name in sorted(os.listdir(APP)):
            if name.endswith((".m", ".c")):
                self.assertIn(name, makefile)


if __name__ == "__main__":
    unittest.main()
