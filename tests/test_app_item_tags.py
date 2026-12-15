"""The item screen (app/OutfitBuddy/OBItemViewController.m) shows and edits F19's tags. The app needs Theos and an
iPhone to run, so this reads the source: every new tag has a control, a save sends the touched keys as hand_tags
(the user's, kept by Retag), and a bad fit shows the hint to retire the item. bash app/build.sh compiles it."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))

from outfit_buddy import tagging  # noqa: E402

SOURCE = os.path.join(ROOT, "app", "OutfitBuddy", "OBItemViewController.m")


class ItemScreenTagsTest(unittest.TestCase):
    def setUp(self):
        with open(SOURCE) as f:
            self.src = f.read()

    def test_every_new_tag_and_flags_can_be_set(self):
        for key in tagging.NEW_KEYS + (tagging.FLAGS,):
            self.assertIn('@"%s"' % key, self.src, key)

    def test_choices_match_the_server(self):
        for key, allowed in (("fit", tagging.FITS), ("print", tagging.PRINTS), ("sleeves", tagging.SLEEVES),
                             ("collar", tagging.COLLARS)):
            line = re.search(r'@\[@"%s", @"\w+", @\[(.*?)\]\]' % key, self.src)
            self.assertIsNotNone(line, key)
            self.assertEqual(tuple(re.findall(r'@"([^"]+)"', line.group(1))), allowed, key)

    def test_save_marks_touched_tags_as_ians(self):
        self.assertIn('@"hand_tags": self.touched.allObjects', self.src)
        self.assertIn("NSNull.null", self.src, "Not set clears a tag (null)")

    def test_bad_fit_hint(self):
        bad = re.search(r"OBBadFit\(id fit\) \{\s*return .*?@\[(.*?)\]", self.src, re.S)
        self.assertEqual(tuple(re.findall(r'@"([^"]+)"', bad.group(1))), tagging.BAD_FITS)
        self.assertIn("set its status to Retired", self.src)


if __name__ == "__main__":
    unittest.main()
