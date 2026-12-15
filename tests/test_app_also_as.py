"""F34: the item screen of a shirt or a jacket has a switch, "Also works as a layer" (shirt) or "Also works as a
shirt" (jacket), saved by Save tags as the hand-set also_as tag (F33). On the outfit card a two-way piece in its
other slot is kept in that slot (a shirt worn as the layer in the jacket's place), so the mannequin draws it there
and Hide jacket hides it too. The app needs Theos and an iPhone to run, so this reads the source (bash app/build.sh
compiles it) and checks the server side the app relies on."""
import os
import re
import unittest

from server.outfit_buddy import db
from tests import test_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    """The body of the Objective-C method or C function that starts with signature."""
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


class ItemScreenSwitchTest(unittest.TestCase):
    def setUp(self):
        self.item = read("OBItemViewController.m")

    def test_slots_are_the_servers(self):
        body = method(self.item, "static NSString *OBAlsoAsSlot(NSString *kind) {")
        for kind, slot in db.ALSO_AS_SLOTS.items():
            self.assertIn('[kind isEqualToString:@"%s"] ? @"%s"' % (kind, slot), body)
        self.assertEqual(db.ALSO_AS, "also_as")

    def test_words_on_a_shirt_and_a_jacket(self):
        text = method(self.item, "static NSString *OBAlsoAsText(NSString *kind) {")
        self.assertIn('@"jacket"] ? @"Also works as a layer" : @"Also works as a shirt"', text)

    def test_switch_under_the_damage_before_save(self):
        add = method(self.item, "- (void)addAlsoAs {")
        self.assertIn("[UISwitch new]", add)
        self.assertIn('self.alsoAs.accessibilityIdentifier = @"also_as";', add)
        self.assertIn("@selector(edited:)", add)
        self.assertIn("UIControlEventValueChanged", add)
        load = method(self.item, "- (void)viewDidLoad {")
        self.assertLess(load.index("[self addDamage]"), load.index("[self addAlsoAs]"))
        self.assertLess(load.index("[self addAlsoAs]"), load.index("self.save = "))

    def test_shown_on_shirts_and_jackets_only(self):
        show = method(self.item, "- (void)show {")
        self.assertIn("self.alsoAsRow.hidden = alsoSlot == nil;", show)
        self.assertIn("self.alsoAsLabel.text = OBAlsoAsText(it.kind);", show)
        self.assertIn('[self.touched containsObject:@"also_as"]', show, "an unsaved flip is not overwritten")
        self.assertIn('[t[@"also_as"] isEqual:alsoSlot]', show)

    def test_flip_marks_the_key_touched(self):
        edited = method(self.item, "- (void)edited:(id)sender {")
        self.assertIn("accessibilityIdentifier", edited)
        self.assertIn("[self.touched addObject:named]", edited)

    def test_saved_by_patch_as_a_hand_set_tag(self):
        edited = method(self.item, "- (NSDictionary *)editedTags {")
        self.assertIn('[key isEqualToString:@"also_as"]', edited)
        self.assertIn("t[key] = self.alsoAs.on && slot ? slot : NSNull.null;", edited)
        save = method(self.item, "- (void)saveTags {")
        self.assertIn('@{@"tags": tags, @"hand_tags": self.touched.allObjects}', save)


class OutfitCardTest(unittest.TestCase):
    def setUp(self):
        self.outfit = read("OBOutfit.m")
        self.view = read("OBOutfitView.m")

    def test_a_two_way_piece_keeps_its_slot(self):
        fits = method(self.outfit, "static BOOL OBFitsSlot(OBItem *item, NSString *slot) {")
        self.assertIn("[item.kind isEqualToString:slot]", fits)
        self.assertIn('[item.tags[@"also_as"] isEqual:slot]', fits)
        for kind, slot in db.ALSO_AS_SLOTS.items():
            self.assertIn('[item.kind isEqualToString:@"%s"] ? @"%s"' % (kind, slot), fits)
        parse = method(self.outfit, "+ (instancetype)outfitWithJSON:(id)json")
        self.assertIn("OBFitsSlot(it, key)", parse)
        self.assertNotIn("[it.kind isEqualToString:key]", parse)
        favorite = method(self.outfit, "+ (OBOutfit *)outfitFrom:(NSDictionary *)favorite")
        self.assertIn("OBFitsSavedSlot(it, kind)", favorite)

    def test_a_saved_favorite_keeps_its_layer_after_the_switch_goes_off(self):
        saved = method(self.outfit, "static BOOL OBFitsSavedSlot(OBItem *item, NSString *slot) {")
        self.assertIn("if (OBFitsSlot(item, slot)) return YES;", saved)
        self.assertIn('@[@"shirt", @"jacket"]', saved)
        self.assertIn("[twoWay containsObject:item.kind] && [twoWay containsObject:slot]", saved)

    def test_jacket_toggle_goes_by_the_slot(self):
        self.assertIn('- (BOOL)hasJacket { return self.ids[@"jacket"] != nil; }', self.outfit)
        row = method(self.view, "- (UIView *)switchesRow:(BOOL)collage {")
        self.assertIn("if (self.outfit.hasJacket)", row)
        self.assertIn('@"Hide jacket"', row)
        # The card draws each slot's piece from pieceOfKind:, which reads the slot-keyed pieces OBFitsSlot fills.
        self.assertIn("[self.outfit pieceOfKind:kind]", self.view)


class AlsoAsServerTest(unittest.TestCase):
    """What the switch relies on, against a real server process (tests/test_server.py starts it)."""
    setUpClass = classmethod(test_server.ServerTest.setUpClass.__func__)
    tearDownClass = classmethod(test_server.ServerTest.tearDownClass.__func__)

    def flip(self, kind, slot):
        status, item = self.client.upload_raw(kind)
        self.assertEqual(status, 201, item)
        path = "/items/%d" % item["id"]
        tags = dict(item.get("tags") or {}, also_as=slot)
        status, saved = self.client.call("PATCH", path, {"tags": tags, "hand_tags": ["also_as"]})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["tags"]["also_as"], slot)
        self.assertIn("also_as", saved["hand_tags"])
        tags["also_as"] = None
        status, saved = self.client.call("PATCH", path, {"tags": tags, "hand_tags": ["also_as"]})
        self.assertEqual(status, 200, saved)
        self.assertIsNone(saved["tags"]["also_as"])
        self.assertIn("also_as", saved["hand_tags"])
        return saved

    def test_shirt_switch_on_and_off(self):
        self.flip("shirt", "jacket")

    def test_jacket_switch_on_and_off(self):
        self.flip("jacket", "shirt")

    def test_shirt_worn_as_the_layer_is_a_wear(self):
        c = self.client
        ids = {}
        for kind in ("shirt", "pants", "shoes"):
            status, item = c.upload_raw(kind)
            self.assertEqual(status, 201, item)
            ids[kind] = item["id"]
        status, layer = c.upload_raw("shirt")
        self.assertEqual(status, 201, layer)
        tags = dict(layer.get("tags") or {}, also_as="jacket")
        status, saved = c.call("PATCH", "/items/%d" % layer["id"], {"tags": tags, "hand_tags": ["also_as"]})
        self.assertEqual(status, 200, saved)
        status, wear = c.call("POST", "/wears", dict(ids, jacket=layer["id"]))
        self.assertEqual(status, 201, wear)


if __name__ == "__main__":
    unittest.main()
