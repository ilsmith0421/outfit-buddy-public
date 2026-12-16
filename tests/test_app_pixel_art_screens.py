"""The pixel art on the iPhone screens (F61c, app/OutfitBuddy/OBPixelArt.m): the banner over the Outfit and Closet
tabs, the wood frame round the mannequin and the collage card, the hanger rail over the Outfit view, the floorboard
strip along the tab bar and the empty-state spots on empty lists; each picked for the current theme and drawn
nearest-neighbour.

The app is Objective-C built with Theos for iOS, which cannot run here, so these read the source, and check that
every picture the code asks for is in Resources/art/ for every theme at both scales."""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
ART = os.path.join(APP, "Resources", "art")
PALETTES = ("thrift", "backroom", "linen")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def manifest(piece):
    with open(os.path.join(ART, piece + ".json")) as f:
        return json.load(f)


class PixelArtModuleTest(unittest.TestCase):
    def setUp(self):
        self.art = read("OBPixelArt.m")

    def test_built(self):
        make = read("Makefile")
        self.assertIn("OBPixelArt.m", make)
        self.assertIn("QuartzCore", make)  # kCAFilterNearest

    def test_nearest_neighbour(self):
        self.assertIn("layer.magnificationFilter = kCAFilterNearest;", self.art)
        self.assertIn("layer.minificationFilter = kCAFilterNearest;", self.art)
        # every art view goes through OBArtImageView, which makes its layer sharp
        body = self.art[self.art.index("static UIImageView *OBArtImageView"):]
        self.assertIn("OBArtSharp(v.layer);", body[:body.index("\n}\n")])

    def test_picked_for_the_current_theme(self):
        self.assertIn("ob_theme_at((int)OBThemeCurrent())", self.art)
        self.assertIn("t->art_palette", self.art)
        # cached per theme, so a theme change never shows the old theme's picture
        self.assertIn('[NSString stringWithFormat:@"%@_%@", name, palette]', self.art)
        # and a new theme drops the old theme's pictures
        self.assertIn("if (!cache || ![cachedPalette isEqualToString:palette]) {", self.art)

    def test_palettes_match_the_themes(self):
        core = read("OBThemeCore.c")
        keys = re.findall(r'\{"[a-z-]+", "[^"]+", "([a-z]+)", [01],', core)
        self.assertEqual(sorted(keys), sorted(PALETTES))

    def test_loads_by_screen_scale_from_the_art_folder(self):
        self.assertIn('[NSString stringWithFormat:@"%@@%dx", key, scale]', self.art)
        self.assertIn('ofType:@"png" inDirectory:@"art"', self.art)
        self.assertIn("[UIImage imageWithData:data scale:scale]", self.art)
        self.assertIn('ofType:@"json" inDirectory:@"art"', self.art)

    def test_constants_match_the_manifests(self):
        frame = manifest("frame")
        self.assertEqual(frame["resizing"], "tile")
        self.assertIn("const CGFloat OBArtFrameInset = %d;" % frame["cap_insets_pt"]["top"], self.art)
        self.assertEqual(len(set(frame["cap_insets_pt"].values())), 1)
        self.assertIn("const CGFloat OBArtBannerHeight = %d;" % manifest("banner")["size_pt"][1], self.art)
        self.assertIn("const CGFloat OBArtRailHeight = %d;" % manifest("rail")["size_pt"][1], self.art)
        # the floor's top board is 8 art pixels
        self.assertIn("OBFloorBoardHeight = %d;" % (8 * manifest("floor")["pixel_pt"]), self.art)
        self.assertIn('[manifest[@"resizing"] isEqual:@"tile"]', self.art)
        self.assertIn("UIImageResizingModeTile", self.art)


class ArtFilesTest(unittest.TestCase):
    def names(self):
        """Every art name the screens ask for: the pieces, and the spots named anywhere in the app."""
        names = {"frame", "rail", "floor", "banner"}
        for f in os.listdir(APP):
            if f.endswith(".m"):
                text = read(f)
                names |= {"empty_" + s for s in re.findall(r'OBEmptySpotLabel\(@"[^"]*",\s*@"(\w+)"\)', text)}
                names |= {"empty_" + s for s in re.findall(r'OBEmptySpot\(@"(\w+)"', text)}
                names |= {"empty_" + s for s in re.findall(r'return @"(\w+)";', text)
                          if f == "OBClosetViewController.m"}
        return names

    def test_every_picture_is_there_in_every_theme(self):
        spots = set(manifest("empty")["spots"])
        names = self.names()
        self.assertTrue({"empty_hanger", "empty_shirts", "empty_shoebox", "empty_basket",
                         "empty_magnifier"} <= names, names)
        for name in names:
            if name.startswith("empty_"):
                self.assertIn(name[6:], spots)
            for palette in PALETTES:
                for scale in (2, 3):
                    path = os.path.join(ART, "%s_%s@%dx.png" % (name, palette, scale))
                    self.assertTrue(os.path.exists(path), path)


class ScreensTest(unittest.TestCase):
    def test_banner_over_outfit_and_closet(self):
        outfit = read("OBOutfitViewController.m")
        picker = outfit[outfit.index("- (void)buildPicker {"):outfit.index("#pragma mark The chosen piece")]
        self.assertIn("OBArtBanner()", picker)
        self.assertLess(picker.index("OBArtBanner()"), picker.index("What's the vibe today?"))
        closet = read("OBClosetViewController.m")
        self.assertIn("OBArtBanner()", closet)
        self.assertIn("self.grid.contentInset = UIEdgeInsetsMake(OBArtBannerHeight, 0, 0, 0);", closet)
        self.assertIn("[self.grid addSubview:banner];", closet)

    def test_rail_over_the_outfit_view(self):
        outfit = read("OBOutfitViewController.m")
        body = outfit[outfit.index("- (void)buildOutfit {"):outfit.index("- (void)showOutfits {")]
        self.assertIn("OBArtRail()", body)
        self.assertIn("[all.topAnchor constraintEqualToAnchor:rail.bottomAnchor", body)

    def test_rail_shows_whole_hangers(self):
        art = read("OBPixelArt.m")
        body = art[art.index("@implementation OBArtRailView"):]
        self.assertIn("floor((self.bounds.size.width - ends) / tile)", body)

    def test_frame_round_the_mannequin_and_the_collage_card(self):
        mannequin = read("OBMannequinView.m")
        self.assertIn("OBArtFrameAround(self, 0);", mannequin)
        # the pieces are drawn inside the wood, on screen
        self.assertIn("CGFloat inset = OBArtFrameInset + 6;", mannequin)
        view = read("OBOutfitView.m")
        self.assertIn("if (collage) OBArtFrameAround(card, 12);", view)

    def test_floor_along_the_tab_bar(self):
        main = read("main.m")
        tabs = main[main.index("- (UITabBarController *)tabs {"):]
        self.assertIn("OBArtFloorOverTabBar(tabs);", tabs[:tabs.index("return tabs;")])
        art = read("OBPixelArt.m")
        self.assertIn("vc.additionalSafeAreaInsets = more;", art)

    def test_theme_change_builds_the_art_again(self):
        """A new theme builds every screen and the tab bar again (main.m themeChanged calls tabs), so the new
        screens load the new theme's pictures."""
        main = read("main.m")
        changed = main[main.index("- (void)themeChanged {"):main.index("- (UITabBarController *)tabs {")]
        self.assertIn("[self tabs]", changed)

    def test_empty_lists_show_spots(self):
        self.assertIn('OBEmptySpotLabel(@"No favorites yet.', read("OBFavoritesViewController.m"))
        self.assertIn('OBEmptySpotLabel(@"No rules yet.', read("OBRulesViewController.m"))
        self.assertIn('OBEmptySpotLabel(@"No wears yet", @"basket")', read("OBPastWearsViewController.m"))
        closet = read("OBClosetViewController.m")
        self.assertIn("h.emptyBox.hidden = !empty;", closet)
        self.assertIn('OBArtImage([@"empty_" stringByAppendingString:OBEmptySpotForKind(sectionKind)])', closet)
        for kind in ("OB_JACKET", "OB_SHIRT", "OB_SHOES", "OB_WATCH"):
            self.assertIn("case %s:" % kind, closet)

    def test_spot_shrinks_by_a_whole_factor(self):
        """The Closet's spots show at 64 points, half the art's 128: every art pixel stays whole device pixels."""
        closet = read("OBClosetViewController.m")
        size = int(re.search(r"OBEmptySpotSize = (\d+)", closet).group(1))
        self.assertEqual(manifest("empty")["size_pt"][0] % size, 0)


if __name__ == "__main__":
    unittest.main()
