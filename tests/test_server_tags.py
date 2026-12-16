"""The closet server's tags and kinds: PATCH /items/<id> tags, kind=auto, and the kind Claude names."""

import json
import os
import tempfile
import threading
import time
import unittest

from tests.test_server import JPEG, Client, ServerCase  # first: it puts server/ on sys.path
from outfit_buddy import app  # noqa: E402


class TagsTest(ServerCase):
    def test_patch_tags_and_status(self):
        item = self.item("pants")
        tags = {"main_color": "navy", "warmth": 3, "neutral": True}
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": tags})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["tags"], tags)
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"status": "retired"})
        self.assertEqual((out["status"], out["tags"]), ("retired", tags))
        self.assertEqual(self.c.call("GET", "/items/%d" % item["id"])[1]["status"], "retired")
        for bad in ({"status": "lost"}, {"tags": [1]}, {"kind": "hat"}, {"photo": "x.jpg"}, {}, {"tags": None}):
            self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], bad)[0], 400, bad)
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], b"{", {})[0], 400)
        self.assertEqual(self.c.call("PATCH", "/items/999999", {"status": "laundry"})[0], 404)

    def test_laundry_status(self):
        item = self.item("shirt")
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"status": "laundry"})
        self.assertEqual((status, out["status"]), (200, "laundry"))
        status, laundry = self.c.call("GET", "/items?status=laundry")
        self.assertIn(item["id"], [i["id"] for i in laundry])
        status, available = self.c.call("GET", "/items?status=available")
        self.assertNotIn(item["id"], [i["id"] for i in available])
        self.c.call("PATCH", "/items/%d" % item["id"], {"status": "available"})
        status, available = self.c.call("GET", "/items?status=available")
        self.assertIn(item["id"], [i["id"] for i in available])

    def test_auto_kind(self):
        status, item = self.c.upload_raw("auto")
        self.assertEqual(status, 201, item)
        self.assertEqual(item["kind"], "unknown", "kind=auto is saved as unknown until tagging names it")
        self.assertTrue(item["photo"].startswith("item-"), item["photo"])
        status, form_item = self.c.upload_form({"kind": "auto"}, {"photo": JPEG})
        self.assertEqual((status, form_item["kind"]), (201, "unknown"))
        status, unknown = self.c.call("GET", "/items?kind=unknown")
        self.assertEqual(status, 200)
        self.assertTrue({item["id"], form_item["id"]} <= {i["id"] for i in unknown})
        self.assertTrue(all(i["kind"] == "unknown" for i in unknown))
        self.assertNotIn(item["id"], [i["id"] for i in self.c.call("GET", "/items?kind=shirt")[1]])

        for bad in ("unknown", "auto", "hat"):  # null is allowed since F62: it gives a hand-set kind back
            self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"kind": bad})[0], 400, bad)
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "shoes", "status": "laundry"})
        self.assertEqual((status, out["kind"], out["status"]), (200, "shoes", "laundry"))
        self.assertIsNone(out["tagged_by"], "setting the kind changes no tag")
        self.assertNotIn(item["id"], [i["id"] for i in self.c.call("GET", "/items?kind=unknown")[1]])
        self.assertIn(item["id"], [i["id"] for i in self.c.call("GET", "/items?kind=shoes")[1]])
        self.assertEqual(self.c.upload_raw("unknown")[0], 400, "unknown is not a kind to upload as")


class KindsTest(ServerCase):
    def test_get_kinds(self):
        status, out = self.c.call("GET", "/kinds")
        self.assertEqual(status, 200, out)
        self.assertEqual(out["kinds"], ["shirt", "pants", "shoes", "jacket", "belt", "watch"])
        self.assertEqual(set(out["subkinds"]), set(out["kinds"]))
        self.assertEqual(out["subkinds"]["pants"][:2], ["jeans", "chinos"])
        self.assertIn("hoodie", out["subkinds"]["jacket"])
        self.assertIn("chelsea-boots", out["subkinds"]["shoes"])
        self.assertIn("leather-jacket", out["subkinds"]["jacket"])
        for kind in ("shirt", "pants", "shoes", "jacket"):
            self.assertEqual(out["subkinds"][kind][-1], "other", kind)
        self.assertEqual((out["subkinds"]["belt"], out["subkinds"]["watch"]), ([], []))
        self.assertEqual(self.c.call("POST", "/kinds", {})[0], 405)

    def test_patch_subkind(self):
        item = self.item("shoes")
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"subkind": "Chelsea Boots"}})
        self.assertEqual((status, out["tags"]["subkind"], out["hand_tags"]), (200, "chelsea-boots", ["subkind"]))
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"subkind": "bomber"}})[0], 400)
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"subkind": None}})
        self.assertEqual((status, out["tags"]["subkind"], out["hand_tags"]), (200, None, ["subkind"]))


class CutAndStyleTest(ServerCase):
    def test_patch_cut_and_style(self):
        item = self.item("shoes")
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"cut": "Sleek", "style": ["Classic"]}})
        self.assertEqual((status, out["tags"], out["hand_tags"]),
                         (200, {"cut": "sleek", "style": ["classic"]}, ["cut", "style"]), out)
        for bad in ({"cut": "slim"}, {"cut": ["sleek"]}, {"style": "classic"}, {"style": [None]}):
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": bad})
            self.assertEqual(status, 400, (bad, out))
            self.assertIn(list(bad)[0], out["error"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": {"cut": None, "style": []}})
        self.assertEqual((status, out["tags"], out["hand_tags"]), (200, {"cut": None, "style": []}, ["cut", "style"]))
        belt = self.item("belt")
        self.assertEqual(self.c.call("PATCH", "/items/%d" % belt["id"], {"tags": {"cut": "regular"}})[0], 400)
        self.assertEqual(self.c.call("PATCH", "/items/%d" % belt["id"], {"tags": {"style": ["dressy"]}})[0], 200)


class AutoKindTaggingTest(unittest.TestCase):
    """kind=auto with tagging on (tests/fake_claude.py as claude): the kind Claude sees is the item's kind."""

    def test_kind_set_after_tagging(self):
        from unittest import mock
        from outfit_buddy import tagging
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        replies = os.path.join(tmp.name, "replies.json")
        reply = {"kind": "Jacket", "main_color": "navy", "accent_colors": [], "neutral": True, "pattern": "solid",
                 "formality": 2, "warmth": 4, "ok_in_rain": True, "seasons": ["fall", "winter"], "vibes": ["casual"],
                 "fit": "good", "material": "wool", "print": "none", "print_text": "", "print_ok_for": [],
                 "sleeves": "long", "collar": "none", "wrinkles_easily": False, "needs_undershirt": False}
        with open(replies, "w") as f:
            json.dump([{"reply": json.dumps(reply)}], f)
        fake = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py")
        env = mock.patch.dict(os.environ, {"OUTFIT_BUDDY_CLAUDE": fake, "FAKE_CLAUDE_REPLIES": replies,
                                           "FAKE_CLAUDE_LOG": os.path.join(tmp.name, "runs.jsonl"),
                                           "OUTFIT_BUDDY_TAGGING": "on"})
        env.start()
        self.addCleanup(env.stop)
        server = app.make_server(os.path.join(tmp.name, "data"), 0, quiet=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(server.closet.close)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        c = Client(server.server_address[1])

        status, item = c.upload_raw("auto")
        self.assertEqual((status, item["kind"], item["tag_status"]), (201, "unknown", "tagging"))
        deadline = time.monotonic() + 30
        while item["tag_status"] == "tagging":
            self.assertLess(time.monotonic(), deadline, "tagging never ended")
            time.sleep(0.02)
            item = c.call("GET", "/items/%d" % item["id"])[1]
        self.assertEqual((item["tag_status"], item["kind"], item["tags"]["kind"]), ("tagged", "jacket", "jacket"))
        self.assertEqual([i["id"] for i in c.call("GET", "/items?kind=jacket")[1]], [item["id"]])
        self.assertEqual(c.call("GET", "/items?kind=unknown")[1], [])
        with open(os.path.join(tmp.name, "runs.jsonl")) as f:
            prompt = json.loads(f.readline())["argv"][1]
        self.assertIn("without saying what kind", prompt)
        self.assertFalse(tagging._running)


if __name__ == "__main__":
    unittest.main()
