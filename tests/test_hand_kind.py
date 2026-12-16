"""F56: a kind the user sets by hand (PATCH /items/ID {"kind": ...}) sticks. It joins hand_tags; a Retag, a Regrade
(POST /items/retag) and the B9 sweatshirt/hoodie move never change it, and Claude is told the kind is fixed,
so the subkind it names is one of that kind's words. Runs on an in-process server with tests/fake_claude.py."""

import json
import os
import tempfile
import unittest

from tests import test_tagging  # first: it puts server/ on sys.path; the module, so its tests run once
from tests.test_tagging import GOOD

from outfit_buddy import db, tagging  # noqa: E402

SWEATSHIRT = dict(GOOD, kind="jacket", subkind="sweatshirt", collar="crew", also_as=None, material="cotton")
SHIRT_WORDS = tagging.SUBKINDS["shirt"] + (tagging.OTHER_SUBKIND,)


class HandKindTest(unittest.TestCase):
    # TaggingTest's server and helpers, without running its tests a second time.
    setUp = test_tagging.TaggingTest.setUp
    steps = test_tagging.TaggingTest.steps
    runs = test_tagging.TaggingTest.runs
    wait_idle = test_tagging.TaggingTest.wait_idle
    upload = test_tagging.TaggingTest.upload
    settled = test_tagging.TaggingTest.settled

    def patch(self, item_id, body):
        status, out = self.c.call("PATCH", "/items/%d" % item_id, body)
        self.assertEqual(status, 200, out)
        return out

    def retag(self, item_id):
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item_id)[0], 202)
        return self.settled(item_id)

    def sweatshirt_set_to_shirt(self):
        """A crewneck shirt Claude calls a sweatshirt (so B9 moved it to jacket), then PATCHed back to shirt."""
        self.steps({"reply": json.dumps(SWEATSHIRT)})
        item = self.settled(self.upload()["id"])
        self.assertEqual((item["kind"], item["tags"]["subkind"]), ("jacket", "sweatshirt"), "the bug's start")
        out = self.patch(item["id"], {"kind": "shirt"})
        self.assertEqual(out["kind"], "shirt")
        self.assertIn("kind", out["hand_tags"], "a PATCH of kind alone marks the kind as the user's")
        self.assertEqual(out["tags"]["kind"], "shirt", "the kind tag says his kind")
        self.assertIsNone(out["tags"]["subkind"], "sweatshirt is no shirt word")
        return out

    def test_stays_a_shirt_after_a_retag(self):
        item = self.sweatshirt_set_to_shirt()
        before = len(self.runs())
        got = self.retag(item["id"])  # Claude still says jacket / sweatshirt
        self.assertEqual((got["kind"], got["tags"]["kind"]), ("shirt", "shirt"))
        self.assertEqual(got["tags"]["subkind"], "other", "a jacket word reads as the shirt list's other")
        self.assertIn("kind", got["hand_tags"])
        prompt = self.runs()[before]["argv"][1]
        self.assertIn("The user set its kind by hand: it is a shirt", prompt)
        self.assertIn('always "shirt"', prompt)
        self.assertNotIn("He uploaded it as a", prompt)

        self.steps({"reply": json.dumps(dict(SWEATSHIRT, kind="shirt", subkind="sweater"))})
        got = self.retag(item["id"])  # told the kind is fixed, Claude names a shirt word
        self.assertEqual((got["kind"], got["tags"]["subkind"]), ("shirt", "sweater"))

    def test_stays_a_shirt_after_a_regrade(self):
        item = self.sweatshirt_set_to_shirt()
        for reply, subkind in ((SWEATSHIRT, "other"), (dict(SWEATSHIRT, kind="shirt", subkind="T Shirt"), "t-shirt")):
            self.steps({"reply": json.dumps(reply)})
            status, out = self.c.call("POST", "/items/retag", {"kind": "shirt"})
            self.assertEqual(status, 202, out)
            self.assertEqual(out["queued"], [item["id"]])
            got = self.settled(item["id"])
            self.assertEqual((got["kind"], got["tags"]["kind"], got["tag_status"]), ("shirt", "shirt", "tagged"))
            self.assertEqual(got["tags"]["subkind"], subkind)
            self.assertIn(subkind, SHIRT_WORDS)
            self.assertEqual(self.c.call("GET", "/items?kind=jacket")[1], [], "nothing moved to jacket")

    def test_kind_stays_his_after_a_tags_patch(self):
        item = self.sweatshirt_set_to_shirt()
        out = self.patch(item["id"], {"tags": dict(item["tags"], warmth=2)})
        self.assertEqual(out["hand_tags"], ["kind", "warmth"])
        self.assertEqual(self.retag(item["id"])["kind"], "shirt")

    def test_kind_and_tags_in_one_patch(self):
        self.steps({"reply": json.dumps(SWEATSHIRT)})
        item = self.settled(self.upload()["id"])
        out = self.patch(item["id"], {"kind": "shirt", "tags": dict(item["tags"], subkind="t-shirt")})
        self.assertEqual((out["kind"], out["tags"]["kind"], out["tags"]["subkind"]), ("shirt", "shirt", "t-shirt"))
        self.assertEqual(out["hand_tags"], ["kind", "subkind"])
        got = self.retag(item["id"])
        self.assertEqual((got["kind"], got["tags"]["subkind"]), ("shirt", "t-shirt"))

    def test_claude_still_names_a_kind_ian_did_not_set(self):
        self.steps({"reply": json.dumps(SWEATSHIRT)})
        item = self.settled(self.upload()["id"])
        self.assertEqual(item["kind"], "jacket", "B9 still moves a sweatshirt uploaded as a shirt")
        self.assertNotIn("kind", item["hand_tags"])
        self.assertIn("He uploaded it as a shirt", self.runs()[0]["argv"][1])


class CheckTagsFixedTest(unittest.TestCase):
    def test_fixed_kind_reads_the_reply_as_that_kind(self):
        tags = tagging.check_tags(SWEATSHIRT, "shirt", kind_fixed=True)
        self.assertEqual((tags["kind"], tags["subkind"]), ("shirt", "other"))
        with self.assertRaises(ValueError):  # a word that is no kind at all still goes back to Claude
            tagging.check_tags(dict(SWEATSHIRT, kind="hat"), "shirt", kind_fixed=True)
        self.assertEqual(tagging.check_tags(SWEATSHIRT, "shirt")["kind"], "jacket", "unfixed: B9 as before")


class MoveOnOpenTest(unittest.TestCase):
    def test_b9_move_keeps_a_hand_set_shirt(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        closet = db.Closet(tmp.name)
        tagging.prepare(closet)
        mine = closet.add_item("shirt", "a.jpg", {"subkind": "sweatshirt"})["id"]
        other = closet.add_item("shirt", "b.jpg", {"subkind": "sweatshirt"})["id"]
        tagging._set_state(closet, mine, hand_tags=["kind"])
        closet.close()
        closet = db.Closet(tmp.name)
        self.addCleanup(closet.close)
        self.assertEqual(closet.get_item(mine)["kind"], "shirt")
        self.assertEqual(closet.get_item(other)["kind"], "jacket")


if __name__ == "__main__":
    unittest.main()
