"""The iPhone app's look (app/OutfitBuddy/OBTheme.m): the Lookbook direction approved on concept K1, option B.

The app is Objective-C built with Theos for iOS, which cannot run here, so these read the source: the palette is
the approved one, the theme is applied at launch, screens use it instead of stock white, and nothing newer than
the iOS 12.4 SDK (iOS 13 dark mode, SF Symbols, the rounded system font) slipped in."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def sources():
    return {n: read(n) for n in sorted(os.listdir(APP)) if n.endswith((".m", ".h"))}


class AppThemeTest(unittest.TestCase):
    def test_palette_is_the_approved_lookbook(self):
        """Cream paper, lighter cream cards, warm ink, one rust accent (the concept page's option B)."""
        theme = read("OBTheme.m")
        want = {"OBPaperColor": "f5efe6", "OBCardColor": "fffaf3", "OBInkColor": "2a2420",
                "OBMutedColor": "8a7c6c", "OBLineColor": "e2d6c5", "OBRustColor": "b4532a"}
        for name, hex_ in want.items():
            m = re.search(r"UIColor \*%s\(void\) \{ return OBHex\(0x([0-9a-f]{6})\); \}" % name, theme)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.group(1), hex_, name)
        self.assertIn('@"Georgia"', theme)
        self.assertIn('@"Georgia-Italic"', theme)

    def test_accent_is_the_rust(self):
        self.assertIn("UIColor *OBAccentColor(void) { return OBRustColor(); }", read("OBScreen.m"))

    def test_theme_applied_at_launch(self):
        main = read("main.m")
        self.assertIn("OBThemeApply();", main)
        self.assertLess(main.index("OBThemeApply();"), main.index("makeKeyAndVisible"))

    def test_built(self):
        self.assertIn("OBTheme.m", read("Makefile"))

    def test_no_stock_white_or_grey_screens(self):
        """Backgrounds come from the theme: no screen is plain white or the old 0.92 grey any more (the camera
        screen stays black on purpose)."""
        for name, text in sources().items():
            self.assertNotRegex(text, r"backgroundColor = (UIColor\.whiteColor|\[UIColor whiteColor\]"
                                      r"|\[UIColor colorWithWhite:1(\.0)? )", name)
            self.assertNotIn("colorWithWhite:0.92", text, name)

    def test_only_ios12_sdk_apis(self):
        """The app builds with the iOS 12.4 SDK: none of the iOS 13 look APIs."""
        newer = ["systemImageNamed", "systemBackgroundColor", "labelColor", "UIFontDescriptorSystemDesign",
                 "userInterfaceStyle", "colorWithDynamicProvider", "UIColor.systemGray"]
        for name, text in sources().items():
            for api in newer:
                self.assertNotIn(api, text, "%s uses %s" % (name, api))

    def test_outfit_card_is_a_collage(self):
        """The outfit card lays photos two to a row on a lookbook card, names in captions under them."""
        view = read("OBOutfitView.m")
        self.assertIn("OBStyleCard(card)", view)
        self.assertIn("photoFor:order[i + 1] wide:NO", view)
        self.assertIn("OBCaption(", view)

    def test_closet_has_friendly_empty_sections(self):
        closet = read("OBClosetViewController.m")
        self.assertIn("will hang here", closet)
        self.assertNotIn("none yet: tap +", closet)


if __name__ == "__main__":
    unittest.main()
