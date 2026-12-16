"""The app themes (app/OutfitBuddy/OBThemeCore.c, F60): builds and runs tests/test_themes.c with the host's cc,
which checks every theme has every colour token and an art palette, and that text on paper reads at 4.5:1 or
better. Also reads the Objective-C side: the theme is saved on the phone, Settings has a Theme row, a change
rebuilds the screens, and the theme files are built into the app. Skipped (the C part) when there is no cc."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


@unittest.skipUnless(CC, "no C compiler")
class ThemeCoreTest(unittest.TestCase):
    def test_c_checks_pass(self):
        tmp = tempfile.mkdtemp(prefix="ob-themes-")
        try:
            exe = os.path.join(tmp, "test_themes")
            subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                            os.path.join(APP, "OBThemeCore.c"), os.path.join(ROOT, "tests", "test_themes.c"),
                            "-lm", "-o", exe], check=True, capture_output=True, text=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(r.stdout.startswith("ok 3 themes"), r.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ThemeAppTest(unittest.TestCase):
    def test_built(self):
        self.assertIn("OBThemeCore.c", read("Makefile"))

    def test_saved_on_the_phone(self):
        theme = read("OBTheme.m")
        self.assertIn("NSUserDefaults", theme)
        self.assertIn("ob_theme_index(", theme)

    def test_settings_has_a_theme_row(self):
        settings = read("OBSettingsViewController.m")
        self.assertIn("OBThemeSelect(", settings)
        self.assertIn('@"Theme"', settings)

    def test_a_change_rebuilds_the_screens(self):
        """Picking a theme applies it live: the app delegate builds the tabs again with the new colours."""
        main = read("main.m")
        self.assertIn("OBThemeDidChangeNotification", main)
        self.assertIn("OBThemeDidChangeNotification", read("OBTheme.m"))

    def test_screens_use_only_theme_colours(self):
        """No screen picks a colour of its own. Kept on purpose: the camera screen (black, white words over the
        preview), the framing guide drawn over it and the tab icons (OBScreen.m, tinted by the tab bar), the
        transparency checkerboard on the item screen and the mannequin's soft drop shadow."""
        allowed = {"OBAddItemViewController.m", "OBScreen.m", "OBOutfitView.m", "OBTheme.m"}
        kept = {"OBItemViewController.m": ["[UIColor.whiteColor setFill];", "[[UIColor colorWithWhite:0.86 alpha:1] setFill];"],
                "OBMannequinView.m": ["UIColor *dark = [UIColor colorWithRed:0.23 green:0.18 blue:0.14 alpha:1];"]}
        pattern = re.compile(r"UIColor\.\w+Color\b|\[UIColor \w+Color\]|colorWith(Red|White|Hue):")
        for name in sorted(os.listdir(APP)):
            if not name.endswith(".m") or name in allowed:
                continue
            text = read(name)
            for line in kept.get(name, []):
                self.assertIn(line, text, name)
                text = text.replace(line, "")
            self.assertIsNone(pattern.search(text), "%s: %s" % (name, pattern.search(text)))
        self.assertNotIn("UIColor.blackColor set", read("OBOutfitView.m").replace(
            "UIImage *OBOutfitTabIcon(NSString *name) {\n\tUIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] "
            "initWithSize:CGSizeMake(26, 26)];\n\tUIImage *image = [r imageWithActions:^(UIGraphicsImageRendererContext *ctx) "
            "{\n\t\t[UIColor.blackColor set];", ""))

    def test_colours_come_from_the_tokens(self):
        """OBTheme.m holds no colour of its own: every one comes from OBThemeCore's tokens."""
        theme = read("OBTheme.m")
        self.assertNotRegex(theme, r"OBHex\(0x[0-9a-fA-F]{6}\)")


if __name__ == "__main__":
    unittest.main()
