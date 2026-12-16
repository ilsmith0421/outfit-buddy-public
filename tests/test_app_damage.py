"""F23b: the item screen shows the item's damage under its tags ("Damage: stain, hole") and the user ticks or clears
each damage word from the fixed list; Save tags sends it by PATCH as a hand-set tag. The closet grid marks a
damaged item's photo with a small red dot. The app needs Theos and an iPhone to run, so this reads the source
(bash app/build.sh compiles it) and checks the server side the app relies on."""
import os
import re
import unittest

from server.outfit_buddy import tagging
from tests import test_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    """The body of the Objective-C method that starts with signature."""
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


class DamageSourceTest(unittest.TestCase):
    def setUp(self):
        self.item = read("OBItemViewController.m")
        self.closet = read("OBClosetViewController.m")

    def test_damage_list_is_the_servers(self):
        body = method(self.item, "static NSArray<NSString *> *OBDamages(void)")
        self.assertEqual(tuple(re.findall(r'@"([^"]+)"', body)), tagging.DAMAGES)

    def test_damage_shows_under_the_tags(self):
        self.assertIn('@"Damage: none"', self.item)
        self.assertIn('[@"Damage: " stringByAppendingString:', self.item)
        load = method(self.item, "- (void)viewDidLoad {")
        self.assertLess(load.index('@"My notes"'), load.index("[self addDamage]"))
        self.assertLess(load.index("[self addDamage]"), load.index("self.save = "))
        show = method(self.item, "- (void)show {")
        self.assertIn('t[@"damage"]', show)
        self.assertIn('[self.touched containsObject:@"damage"]', show, "an unsaved tick is not overwritten")

    def test_tick_or_clear_each_word(self):
        add = method(self.item, "- (void)addDamage {")
        self.assertIn("for (NSString *word in words)", add)
        self.assertIn("@selector(damageTapped:)", add)
        tap = method(self.item, "- (void)damageTapped:(UIButton *)b {")
        self.assertIn("on:!b.selected", tap)
        self.assertIn('[self.touched addObject:@"damage"]', tap)
        self.assertIn("OBDamageText([self tickedDamage])", tap)

    def test_saved_by_patch_as_a_hand_set_tag(self):
        edited = method(self.item, "- (NSDictionary *)editedTags {")
        self.assertIn('[key isEqualToString:@"damage"]', edited)
        self.assertIn("t[key] = [self tickedDamage]", edited)
        save = method(self.item, "- (void)saveTags {")
        self.assertIn('@{@"tags": tags, @"hand_tags": self.touched.allObjects}', save)
        self.assertIn("changeItem:self.item.itemID fields:fields", save)

    def test_grid_marks_a_damaged_photo(self):
        self.assertIn("@property (nonatomic, strong) UIView *damageDot;", self.closet)
        self.assertIn("self.damageDot.backgroundColor = OBWarningColor();", self.closet)  # F60: the theme's warning
        damaged = method(self.closet, "static BOOL OBIsDamaged(OBItem *it) {")
        self.assertIn('it.tags[@"damage"]', damaged)
        self.assertIn("count] > 0", damaged)
        cell = method(self.closet, "- (UICollectionViewCell *)collectionView:(UICollectionView *)cv cellForItemAtIndexPath:")
        self.assertIn("cell.damageDot.hidden = !OBIsDamaged(it);", cell)


class DamageServerTest(unittest.TestCase):
    """What the app's damage ticks rely on, against a real server process (tests/test_server.py starts it)."""
    setUpClass = classmethod(test_server.ServerTest.setUpClass.__func__)
    tearDownClass = classmethod(test_server.ServerTest.tearDownClass.__func__)

    def test_ticked_damage_is_saved_as_ians_and_cleared(self):
        c = self.client
        status, item = c.upload_raw("shirt")
        self.assertEqual(status, 201, item)
        path = "/items/%d" % item["id"]
        tags = dict(item.get("tags") or {}, damage=["missing-button", "stain"])
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["damage"]})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["tags"]["damage"], ["missing-button", "stain"])
        self.assertIn("damage", saved["hand_tags"])
        tags["damage"] = []
        status, saved = c.call("PATCH", path, {"tags": tags, "hand_tags": ["damage"]})
        self.assertEqual(status, 200, saved)
        self.assertEqual(saved["tags"]["damage"], [])
        self.assertIn("damage", saved["hand_tags"])

    def test_a_word_off_the_list_is_refused(self):
        status, item = self.client.upload_raw("pants")
        self.assertEqual(status, 201, item)
        status, reply = self.client.call("PATCH", "/items/%d" % item["id"],
                                         {"tags": {"damage": ["ripped-to-bits"]}, "hand_tags": ["damage"]})
        self.assertEqual(status, 400, reply)


if __name__ == "__main__":
    unittest.main()
