"""The iPhone app's core rules (app/OutfitBuddy/OBCore.c): kinds and statuses, dates, the /items path, the
forgotten list (30+ days), which network errors mean "can't reach your computer", and the framing guides.

The app is Objective-C built with Theos for iOS, which cannot run here; its rules are plain C so the host's
cc builds and runs app/tests/core_test.c. Skipped when there is no cc."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

from outfit_buddy import db  # noqa: E402

APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


@unittest.skipUnless(CC, "no C compiler")
class AppCoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ob-core-")
        cls.exe = os.path.join(cls.tmp, "core_test")
        subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                        os.path.join(APP, "OBCore.c"), os.path.join(ROOT, "app", "tests", "core_test.c"),
                        "-o", cls.exe], check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_core_checks_pass(self):
        r = subprocess.run([self.exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)

    def test_guides_draw_for_every_kind(self):
        for kind in ("shirt", "jacket", "pants", "shoes", "belt", "watch"):
            r = subprocess.run([self.exe, "svg", kind], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("<svg", r.stdout)
            self.assertIn(kind, r.stdout)
        r = subprocess.run([self.exe, "svg", "hat"], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0)

    def belt_watch(self, *optional):
        r = subprocess.run([self.exe, "belt-watch", *optional], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_outfit_with_and_without_belt_and_watch(self):
        """The outfit, favorites and forgotten screens show a belt and a watch under the clothes when the
        outfit has them; with neither nothing is added and the layout stays as before."""
        self.assertEqual(self.belt_watch(), [])
        self.assertEqual(self.belt_watch("jacket"), [])
        self.assertEqual(self.belt_watch("belt"), ["belt"])
        self.assertEqual(self.belt_watch("watch"), ["watch"])
        self.assertEqual(self.belt_watch("watch", "jacket", "belt"), ["belt", "watch"])
        r = subprocess.run([self.exe, "belt-watch", "shirt"], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(r.returncode, 0)  # shirt, pants and shoes are always in an outfit

    def test_optional_kinds_match_the_server(self):
        """The app's optional kinds are the server's OPTIONAL_WEAR_KINDS."""
        for kind in db.KINDS:
            r = subprocess.run([self.exe, "belt-watch", kind], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode == 0, kind in db.OPTIONAL_WEAR_KINDS, kind)

    def test_kinds_match_the_server(self):
        """The app's kinds and statuses are the server's (server/outfit_buddy/db.py)."""
        with open(os.path.join(APP, "OBCore.c")) as f:
            core = f.read()
        names = re.findall(r'(kind|status)_names\[[A-Z_]+\] = \{([^}]*)\}', core)
        found = {which: set(re.findall(r'"([a-z]+)"', words)) for which, words in names}
        self.assertEqual(found.get("kind"), set(db.KINDS))
        self.assertEqual(found.get("status"), set(db.STATUSES))


if __name__ == "__main__":
    unittest.main()
