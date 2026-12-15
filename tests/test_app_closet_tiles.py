"""Closet tiles (task F52): each item in the Closet grid shows its cut-out centred and fitted whole in a framed tile
(OBStyleTile), or its photo cropped to the same tile while it has no cut-out. The screens are Objective-C for iOS, so
the choice and the layout are checked in the source."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def source(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(text, signature):
    """The body of the Objective-C method or C function that starts with signature, up to its closing brace."""
    start = text.index(signature)
    end = text.index("\n}\n", start)
    return text[start:end]


class TileChoiceTest(unittest.TestCase):
    def setUp(self):
        self.client = source("OBClient.m")
        self.body = method(self.client, "- (void)tileForItem:(OBItem *)item done:")

    def test_declared(self):
        self.assertIn("- (void)tileForItem:(OBItem *)item done:(void (^)(UIImage *image, BOOL cutout))done;",
                      source("OBClient.h"))

    def test_cutout_when_has_cutout_else_photo(self):
        # No cut-out: straight to the photo thumbnail, said with NO.
        no_cutout = self.body.index("if (!item.hasCutout)")
        self.assertLess(no_cutout, self.body.index("cutoutForItem:item"))
        self.assertIn("photoForItem:item thumbnail:YES done:^(UIImage *image) { done(image, NO); }", self.body)
        # A cut-out: its small copy, said with YES.
        self.assertIn("done(tile, YES)", self.body)
        self.assertIn("done(cached, YES)", self.body)

    def test_photo_when_the_cutout_cannot_load(self):
        after = self.body[self.body.index("cutoutForItem:item"):]
        self.assertRegex(after, r"if \(!cutout\) \{[^}]*photo\(\);")

    def test_cutout_tile_cached_like_the_photos(self):
        self.assertIn('@"cutout#%ld#tile"', self.client)
        self.assertIn("[self.photos objectForKey:key]", self.body)
        self.assertIn("[self.photos setObject:tile forKey:key]", self.body)
        # Fitted whole (aspect fit, MIN) into the thumbnails' 240 x 320, with its clear background kept.
        small = method(self.client, "static UIImage *OBCutoutTile(")
        self.assertIn("MIN(240 / image.size.width, 320 / image.size.height)", small)
        self.assertIn("format.opaque = NO", small)

    def test_new_cutout_replaces_the_tile(self):
        add = method(self.client, "- (void)addCutout:(NSData *)png toItem:")
        self.assertIn("removeObjectForKey:OBCutoutTileKey(itemID)", add)


class TileLookTest(unittest.TestCase):
    def test_theme_tile(self):
        self.assertIn("void OBStyleTile(UIView *v);", source("OBTheme.h"))
        self.assertIn("extern const CGFloat OBTilePadding;", source("OBTheme.h"))
        tile = method(source("OBTheme.m"), "void OBStyleTile(UIView *v)")
        self.assertIn("OBCardColor()", tile)
        self.assertIn("borderWidth = 1", tile)
        self.assertRegex(tile, r"cornerRadius = [1-9]")
        self.assertIn("clipsToBounds = YES", tile)


class ClosetGridTest(unittest.TestCase):
    def setUp(self):
        self.m = source("OBClosetViewController.m")

    def test_cell_framed(self):
        init = method(self.m, "- (instancetype)initWithFrame:(CGRect)frame {\n\tif ((self = [super initWithFrame:frame])) {\n\t\tCGFloat w = frame.size.width, h")
        self.assertIn("OBStyleTile(self.tile)", init)
        self.assertIn("[self.tile addSubview:self.photo]", init)
        # The labels and the damage dot stay in the cell, not in the frame.
        self.assertIn("[self.contentView addSubview:self.badge]", init)
        self.assertIn("[self.contentView addSubview:self.subkindLabel]", init)
        self.assertIn("[self.contentView addSubview:self.damageDot]", init)

    def test_fit_with_padding_or_fill(self):
        show = method(self.m, "- (void)showCutout:(BOOL)cutout")
        self.assertIn("cutout ? OBTilePadding : 0", show)
        self.assertIn("CGRectInset(self.tile.bounds, pad, pad)", show)
        self.assertIn("cutout ? UIViewContentModeScaleAspectFit : UIViewContentModeScaleAspectFill", show)

    def test_cell_asks_for_the_tile(self):
        cell = method(self.m, "- (UICollectionViewCell *)collectionView:(UICollectionView *)cv cellForItemAtIndexPath:")
        self.assertIn("tileForItem:it done:^(UIImage *image, BOOL cutout)", cell)
        self.assertIn("[cell showCutout:cutout]", cell)
        self.assertNotIn("photoForItem:", cell)
        # Kept as they were: the status dimming, the damage dot and the subkind line.
        self.assertIn("cell.damageDot.hidden = !OBIsDamaged(it)", cell)
        self.assertIn("cell.subkindLabel.text", cell)
        self.assertIn("cell.photo.alpha", cell)

    def test_switches_when_a_cutout_is_made(self):
        changed = method(self.m, "- (void)cutoutChanged:(NSNotification *)note")
        made = changed[changed.index("if (made)"):]
        self.assertLess(made.index("[self regroup]"), made.index("if ([state isEqualToString:@\"making\"]"))


if __name__ == "__main__":
    unittest.main()
