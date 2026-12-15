"""F35: on the outfit card a two-way piece worn in its other slot says so after its name, "Red flannel (as the
layer)" or "Cardigan (as the shirt)", in the names line under the mannequin, the collage captions and the
mannequin's VoiceOver label. The app needs Theos and an iPhone to run, so this reads the source (bash app/build.sh
compiles it)."""
import os
import re
import unittest

from server.outfit_buddy import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    """The body of the Objective-C method or C function that starts with signature."""
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


class PieceNameInSlotTest(unittest.TestCase):
    def setUp(self):
        self.header = read("OBMannequinView.h")
        self.body = method(read("OBMannequinView.m"), "NSString *OBPieceNameInSlot(OBItem *item, int kind) {")

    def test_declared_for_the_card(self):
        self.assertIn("NSString *OBPieceNameInSlot(OBItem *item, int kind);", self.header)

    def test_own_kind_is_just_the_name(self):
        self.assertIn('NSString *name = item.name ?: @"";', self.body)
        self.assertIn("if (!slot || [item.kind isEqualToString:@(slot)]) return name;", self.body)

    def test_words_for_each_slot(self):
        self.assertIn('if (kind == OB_JACKET) return [name stringByAppendingString:@" (as the layer)"];', self.body)
        self.assertIn('if (kind == OB_SHIRT) return [name stringByAppendingString:@" (as the shirt)"];', self.body)

    def test_only_the_two_way_slots(self):
        # The server's two-way slots are exactly the shirt and the jacket, the two the words cover.
        self.assertEqual(set(db.ALSO_AS_SLOTS.items()), {("shirt", "jacket"), ("jacket", "shirt")})


class CardUsesItTest(unittest.TestCase):
    def setUp(self):
        self.view = read("OBOutfitView.m")
        self.mannequin = read("OBMannequinView.m")

    def test_names_line(self):
        line = method(self.view, "- (UILabel *)namesLine {")
        self.assertIn("OBPieceNameInSlot(item, order[i])", line)
        self.assertNotIn("item.name", line)

    def test_collage_captions(self):
        photo = method(self.view, "- (UIView *)photoFor:(int)kind wide:(BOOL)wide {")
        self.assertIn("OBPieceNameInSlot(item, kind)", photo)
        self.assertNotIn("item.name", photo)
        self.assertIn("name.numberOfLines = 2;", photo, "the words after the name are not cut off in a half tile")

    def test_voiceover_label(self):
        outfit = method(self.mannequin, "- (void)setOutfit:(OBOutfit *)outfit {")
        self.assertIn("[names addObject:OBPieceNameInSlot(item, kind)];", outfit)
        self.assertIn('self.accessibilityLabel = [@"Mannequin wearing "', outfit)


if __name__ == "__main__":
    unittest.main()
