"""B11: the Outfit view's piece sizes stay one body's on real cut-outs (tests/test_mannequin_sizes.c).

Builds the C check with the host's cc against app/OutfitBuddy/OBMannequinCore.c and runs it."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


@unittest.skipUnless(CC, "no C compiler")
class MannequinSizesTest(unittest.TestCase):
    def test_real_cutouts_keep_one_body(self):
        with tempfile.TemporaryDirectory(prefix="ob-sizes-") as tmp:
            exe = os.path.join(tmp, "test_mannequin_sizes")
            subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP, "-I", os.path.join(ROOT, "tests"),
                            os.path.join(APP, "OBCore.c"), os.path.join(APP, "OBMannequinCore.c"),
                            os.path.join(ROOT, "tests", "test_mannequin_sizes.c"), "-o", exe],
                           check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)


if __name__ == "__main__":
    unittest.main()
