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
        """Cream paper, lighter cream cards, warm ink, one rust accent (the concept page's option B), now the
        default Thrift Shop theme (F60: its ink and muted went to a warmer walnut)."""
        theme = read("OBTheme.m")
        core = read("OBThemeCore.c")
        thrift = core[core.index('{"thrift-shop"'):core.index('{"back-room"')]
        want = {"PAPER": "f5efe6", "CARD": "fffaf3", "INK": "3a2819", "MUTED": "7d6852", "LINE": "e2d6c5",
                "ACCENT": "b4532a"}
        for name, hex_ in want.items():
            m = re.search(r'\[OB_TOKEN_%s\] = "#([0-9a-f]{6})"' % name, thrift)
            self.assertIsNotNone(m, name)
            self.assertEqual(m.group(1), hex_, name)
        self.assertIn("UIColor *OBRustColor(void) { return OBToken(OB_TOKEN_ACCENT); }", theme)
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

    # Properties the app sets through a proxy that the proxy supports: UI_APPEARANCE_SELECTOR in the iOS 12.4 SDK
    # headers, plus tintColor (a real UIView setter, unmarked there, which Apple supports on proxies). Anything
    # else (keyboardAppearance is a UITextInputTraits property) can make UIKit throw when it replays the proxy's
    # invocations on a view joining a window: bug B12, the app crashed when the keyboard came up.
    APPEARANCE_SELECTORS = {
        "UINavigationBar": {"barStyle", "barTintColor", "tintColor", "titleTextAttributes"},
        "UITabBar": {"barStyle", "barTintColor", "tintColor", "unselectedItemTintColor"},
        "UITabBarItem": {"setTitleTextAttributes"},
        "UITableView": {"backgroundColor", "separatorColor"},
        "UITableViewCell": {"backgroundColor"},
        "UISwitch": {"onTintColor"},
        "UIRefreshControl": {"tintColor"},
    }

    def proxy_uses(self):
        """(file, class, property) for every appearance proxy setter in the app: a proxy used inline
        ([X appearance].p = / [[X appearance] setP:...]) or held in a variable (X *v = [X appearance]; v.p =)."""
        uses = []
        proxy = r"\[(UI\w+) appearance(?:WhenContainedInInstancesOfClasses:[^\]]+)?\]"
        for name, text in sources().items():
            for m in re.finditer(proxy + r"\.(\w+)\s*=", text):
                uses.append((name, m.group(1), m.group(2)))
            for m in re.finditer(r"\[" + proxy + r" (set\w+):", text):
                uses.append((name, m.group(1), m.group(2)))
            for m in re.finditer(r"(UI\w+) \*(\w+) = " + proxy + ";", text):
                for p in re.finditer(r"\b%s\.(\w+)\s*=" % m.group(2), text):
                    uses.append((name, m.group(3), p.group(1)))
        return uses

    def test_appearance_proxies_set_only_appearance_selectors(self):
        uses = self.proxy_uses()
        self.assertTrue(any(c == "UINavigationBar" for _, c, _ in uses), "the proxy scan found nothing")
        for name, cls, prop in uses:
            self.assertIn(prop, self.APPEARANCE_SELECTORS.get(cls, set()),
                          "%s sets %s.%s through an appearance proxy, which is not UI_APPEARANCE_SELECTOR"
                          % (name, cls, prop))
        for name, text in sources().items():
            self.assertNotRegex(text, r"appearance\w*(:[^\]]+)?\]\.keyboardAppearance", name)

    def test_text_fields_set_their_own_keyboard(self):
        """The theme's light or dark keyboard is set on each field (B12), not through a proxy: every place that
        makes a text field, text view or search bar (alert fields too) sets it."""
        dark = "OBThemeIsDark() ? UIKeyboardAppearanceDark : UIKeyboardAppearanceLight"
        made = r"\[(UITextField|UITextView|UISearchBar) (new|alloc)\]|addTextFieldWithConfigurationHandler"
        for name, text in sources().items():
            self.assertGreaterEqual(text.count(".keyboardAppearance = " + dark), len(re.findall(made, text)),
                                    "%s makes a text field that does not set its keyboardAppearance" % name)
        self.assertIn("f.keyboardAppearance = " + dark, read("OBItemViewController.m"))
        self.assertIn("self.ownVibe.keyboardAppearance = " + dark, read("OBOutfitViewController.m"))
        self.assertIn("self.search.keyboardAppearance = " + dark, read("OBTypePickerViewController.m"))
        self.assertIn("self.text.keyboardAppearance = " + dark, read("OBDoesntWorkViewController.m"))

    def test_closet_has_friendly_empty_sections(self):
        closet = read("OBClosetViewController.m")
        self.assertIn("will hang here", closet)
        self.assertNotIn("none yet: tap +", closet)


if __name__ == "__main__":
    unittest.main()
