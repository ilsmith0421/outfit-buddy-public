"""The iPhone app's mannequin view: the outfit card dresses the pieces on a drawn dress form.

The figure's outline, the body zones by kind, the placement of a cut-out, the layer order and the tap test are
plain C (app/OutfitBuddy/OBMannequinCore.c), built and run here with the host's cc through
app/tests/mannequin_core_test.c. The UIKit side cannot run here, so its wiring is checked in the source."""
import os
import plistlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


def read(name):
    with open(os.path.join(APP, name), encoding="utf-8") as f:
        return f.read()


@unittest.skipUnless(CC, "no C compiler")
class MannequinCoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ob-mannequin-")
        cls.exe = os.path.join(cls.tmp, "mannequin_core_test")
        subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                        os.path.join(APP, "OBCore.c"), os.path.join(APP, "OBMannequinCore.c"),
                        os.path.join(ROOT, "app", "tests", "mannequin_core_test.c"),
                        "-o", cls.exe], check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_core_checks_pass(self):
        r = subprocess.run([self.exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)

    def test_svg_preview(self):
        """The preview prints one SVG with the figure three times (worn, bare, flat-lay)."""
        r = subprocess.run([self.exe, "svg"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("<svg"), r.stdout[:80])
        self.assertEqual(r.stdout.count("url(#form)"), 3)


class MannequinViewTest(unittest.TestCase):
    def test_built(self):
        makefile = read("Makefile")
        self.assertIn("OBMannequinCore.c", makefile)
        self.assertIn("OBMannequinView.m", makefile)

    def test_drawn_from_the_core_as_one_picture(self):
        view = read("OBMannequinView.m")
        # F43b: the pieces are laid out by the worn chain on the cream page, with no figure drawn under them.
        for call in ("ob_mannequin_chain(", "ob_mannequin_opaque_bounds("):
            self.assertIn(call, view)
        for gone in ("ob_mannequin_part(", "OB_PART_BODY", "ob_mannequin_place(", "ob_mannequin_fit("):
            self.assertNotIn(gone, view)
        # Back to front: shoes under the pants hem, the shirt over the pants top, the jacket over the shirt.
        self.assertIn("{OB_SHOES, OB_PANTS, OB_SHIRT, OB_JACKET}", view)
        self.assertIn("UIGraphicsImageRenderer", view)
        self.assertIn("UIViewAnimationOptionTransitionCrossDissolve", view)  # pieces fade in, the jacket out
        self.assertIn("CGContextSetShadowWithColor", view)
        self.assertIn("cutoutForItem:", view)
        self.assertIn("photoForItem:", view)  # the fallback card
        self.assertIn("OBCutoutChangedNotification", view)

    def test_card_uses_the_mannequin_with_switches(self):
        card = read("OBOutfitView.m")
        self.assertIn("[OBMannequinView new]", card)
        for words in ('@"Collage"', '@"Mannequin"', '@"Hide jacket"', '@"Show jacket"', '@"Save picture"'):
            self.assertIn(words, card)
        self.assertIn("UIActivityViewController", card)
        self.assertIn("UIImagePNGRepresentation", card)
        self.assertIn("onShowJacket", read("OBOutfitScreens.h"))
        # Both screens keep their With jacket / Without jacket switch in step with Hide jacket on the card.
        self.assertIn("onShowJacket", read("OBOutfitViewController.m"))
        self.assertIn("onShowJacket", read("OBFavoritesViewController.m"))

    def test_saving_to_photos_is_explained(self):
        with open(os.path.join(APP, "Resources", "Info.plist"), "rb") as f:
            info = plistlib.load(f)
        self.assertTrue(info.get("NSPhotoLibraryAddUsageDescription", "").strip())

    def test_form_colours_in_the_theme(self):
        theme = read("OBTheme.m")
        for name in ("OBFormColor", "OBFormLightColor", "OBFormShadeColor", "OBStandColor"):
            self.assertIn("UIColor *%s(void) { return OBToken(OB_TOKEN_" % name, theme)  # F60: from the theme


if __name__ == "__main__":
    unittest.main()
