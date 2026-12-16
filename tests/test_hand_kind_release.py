"""F62: a kind the user set by hand can be given back to Claude: PATCH /items/ID {"kind": null} takes "kind" out of
hand_tags, so a later Retag may move the item again. Runs on an in-process server with tests/fake_claude.py."""

import json
import unittest

from tests import test_tagging  # first: it puts server/ on sys.path; the module, so its tests run once
from tests import test_hand_kind

SWEATSHIRT = test_hand_kind.SWEATSHIRT


class HandKindReleaseTest(unittest.TestCase):
    setUp = test_tagging.TaggingTest.setUp
    steps = test_tagging.TaggingTest.steps
    runs = test_tagging.TaggingTest.runs
    wait_idle = test_tagging.TaggingTest.wait_idle
    upload = test_tagging.TaggingTest.upload
    settled = test_tagging.TaggingTest.settled
    patch = test_hand_kind.HandKindTest.patch
    retag = test_hand_kind.HandKindTest.retag
    sweatshirt_set_to_shirt = test_hand_kind.HandKindTest.sweatshirt_set_to_shirt

    def test_let_go_then_a_retag_moves_it(self):
        item = self.sweatshirt_set_to_shirt()
        self.assertEqual(self.retag(item["id"])["kind"], "shirt", "held by hand: the Retag keeps it")
        out = self.patch(item["id"], {"kind": None})
        self.assertNotIn("kind", out["hand_tags"])
        self.assertEqual(out["kind"], "shirt", "letting go does not change the kind by itself")
        before = len(self.runs())
        got = self.retag(item["id"])  # Claude still says sweatshirt: B9 moves it to jacket again
        self.assertEqual((got["kind"], got["tags"]["subkind"]), ("jacket", "sweatshirt"))
        self.assertNotIn("The user set its kind by hand", self.runs()[before]["argv"][1])

    def test_let_go_keeps_his_other_tags(self):
        item = self.sweatshirt_set_to_shirt()
        item = self.patch(item["id"], {"tags": dict(item["tags"], warmth=2)})
        self.assertEqual(item["hand_tags"], ["kind", "warmth"])
        out = self.patch(item["id"], {"kind": None})
        self.assertEqual(out["hand_tags"], ["warmth"])
        self.assertEqual(out["tags"]["warmth"], 2)

    def test_let_go_beside_tags(self):
        item = self.sweatshirt_set_to_shirt()
        out = self.patch(item["id"], {"kind": None, "tags": dict(item["tags"], kind="jacket", warmth=2)})
        self.assertEqual(out["hand_tags"], ["warmth"], "kind null wins over a kind tag sent beside it")
        self.assertEqual((out["kind"], out["tags"]["kind"]), ("shirt", "shirt"), "the kind tag says the item's kind")

    def test_let_go_of_a_kind_claude_named_changes_nothing(self):
        self.steps({"reply": json.dumps(SWEATSHIRT)})
        item = self.settled(self.upload()["id"])
        out = self.patch(item["id"], {"kind": None})
        self.assertEqual((out["kind"], out["hand_tags"]), (item["kind"], item["hand_tags"]))

    def test_a_word_that_is_no_kind_is_still_refused(self):
        item = self.sweatshirt_set_to_shirt()
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "hat"})
        self.assertEqual(status, 400, out)


if __name__ == "__main__":
    unittest.main()
