"""Photo tagging (server/outfit_buddy/tagging.py) on an in-process server, with tests/fake_claude.py as claude."""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, db, tagging  # noqa: E402
from tests.test_server import Client  # noqa: E402

FAKE = os.path.join(HERE, "fake_claude.py")
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"fake photo bytes" + b"\xff\xd9"

GOOD = {"kind": "shirt", "main_color": "Olive Green", "accent_colors": ["brown"], "neutral": False,
        "pattern": "plaid", "formality": 2, "warmth": 3, "ok_in_rain": True, "seasons": ["fall", "winter"],
        "vibes": ["casual", "school"], "fit": "good", "material": "flannel", "print": "none", "print_text": "",
        "print_ok_for": [], "sleeves": "long", "collar": "button-down", "wrinkles_easily": False,
        "needs_undershirt": False, "damage": [], "also_as": None, "subkind": "flannel", "cut": "regular",
        "style": ["casual", "outdoor"]}
OLD_KEYS = ("kind", "main_color", "accent_colors", "neutral", "pattern", "formality", "warmth", "ok_in_rain",
            "seasons", "vibes")  # the tags items had before F19


class TaggingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.replies = os.path.join(self.tmp.name, "replies.json")
        self.runlog = os.path.join(self.tmp.name, "runs.jsonl")
        env = mock.patch.dict(os.environ, {"OUTFIT_BUDDY_CLAUDE": FAKE, "FAKE_CLAUDE_REPLIES": self.replies,
                                           "FAKE_CLAUDE_LOG": self.runlog, "OUTFIT_BUDDY_TAGGING": "on"})
        env.start()
        self.addCleanup(env.stop)
        self.steps({"reply": json.dumps(GOOD)})
        self.server = app.make_server(os.path.join(self.tmp.name, "data"), 0, quiet=True)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(self.server.closet.close)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.wait_idle)  # runs first: no tagging thread outlives the test
        self.c = Client(self.server.server_address[1])

    def steps(self, *steps):
        with open(self.replies, "w") as f:
            json.dump(list(steps), f)

    def runs(self):
        try:
            with open(self.runlog) as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def wait_idle(self):
        deadline = time.monotonic() + 30
        while tagging._running and time.monotonic() < deadline:
            time.sleep(0.02)

    def upload(self, kind="shirt"):
        status, item = self.c.call("POST", "/items?kind=" + kind, JPEG, {"Content-Type": "image/jpeg"})
        self.assertEqual(status, 201, item)
        return item

    def settled(self, item_id):
        """The item once tagging has ended (tag_status no longer "tagging")."""
        deadline = time.monotonic() + 30
        while True:
            status, item = self.c.call("GET", "/items/%d" % item_id)
            self.assertEqual(status, 200)
            if item["tag_status"] != "tagging":
                return item
            self.assertLess(time.monotonic(), deadline, "tagging never ended")
            time.sleep(0.02)

    def test_tagged_after_upload(self):
        item = self.upload()
        self.assertEqual(item["tags"], {})
        self.assertEqual(item["tag_status"], "tagging")
        item = self.settled(item["id"])
        self.assertEqual(item["tag_status"], "tagged")
        self.assertEqual(item["tagged_by"], "claude")
        self.assertIsNone(item["tag_error"])
        self.assertEqual(item["tags"], dict(GOOD, main_color="olive green"))
        runs = self.runs()
        self.assertEqual(len(runs), 1)
        argv = runs[0]["argv"]
        photo = os.path.join(self.server.closet.photos_dir, item["photo"])
        self.assertIn(photo, argv[1], "the prompt names the photo")
        self.assertIn("uploaded it as a shirt", argv[1])
        self.assertNotIn("For a belt or a watch", argv[1])
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "Read")
        self.assertEqual(runs[0]["cwd"], os.path.realpath(os.path.join(self.tmp.name, "data", "jobs")))

    def test_belt_and_watch_tagged(self):
        belt = {k: v for k, v in GOOD.items() if k not in ("warmth", "ok_in_rain")}
        belt.update(kind="belt", main_color="Brown", accent_colors=["silver"], neutral=True, pattern="solid",
                    formality=3, material="leather", sleeves="long", collar="dress", wrinkles_easily=True,
                    fit="unknown")
        self.steps({"reply": json.dumps(belt)})
        item = self.settled(self.upload("auto")["id"])
        self.assertEqual((item["tag_status"], item["kind"]), ("tagged", "belt"), "Claude names a kind=auto belt")
        tags = item["tags"]
        self.assertEqual((tags["kind"], tags["main_color"], tags["material"], tags["formality"]),
                         ("belt", "brown", "leather", 3))
        self.assertNotIn("warmth", tags)
        self.assertNotIn("ok_in_rain", tags)
        self.assertEqual((tags["sleeves"], tags["collar"], tags["wrinkles_easily"]), ("none", "none", False))
        prompt = self.runs()[0]["argv"][1]
        self.assertIn('"belt" or "watch"', prompt)
        self.assertIn("leave it out for a belt or watch", prompt)
        self.assertIn('"leather", "canvas", "metal"', prompt)

        watch = dict(belt, kind="watch", main_color="black", material="metal", formality=4, warmth=3)
        self.steps({"reply": json.dumps(watch)})
        item = self.settled(self.upload("watch")["id"])
        self.assertEqual((item["kind"], item["tags"]["material"], item["tags"]["formality"]), ("watch", "metal", 4))
        self.assertNotIn("warmth", item["tags"], "a warmth sent anyway is not kept")
        self.assertIn("uploaded it as a watch", self.runs()[1]["argv"][1])

    def test_jacket_prompt_stresses_warmth(self):
        self.steps({"reply": json.dumps(dict(GOOD, kind="jacket", warmth=5))})
        item = self.settled(self.upload("jacket")["id"])
        self.assertEqual((item["tags"]["kind"], item["tags"]["warmth"]), ("jacket", 5))
        self.assertIn("for a jacket, warmth matters most", self.runs()[0]["argv"][1])

    def test_auto_kind_claude_cannot_tell(self):
        self.steps({"reply": json.dumps(dict(GOOD, kind="unknown"))})
        item = self.settled(self.upload("auto")["id"])
        self.assertEqual((item["tag_status"], item["kind"], item["tags"]["kind"]), ("tagged", "unknown", "unknown"))
        self.assertEqual([i["id"] for i in self.c.call("GET", "/items?kind=unknown")[1]], [item["id"]],
                         "listed for the app's 'Needs a kind'")
        prompt = self.runs()[0]["argv"][1]
        self.assertIn("without saying what kind", prompt)
        self.assertIn('"unknown" when you cannot tell', prompt)
        self.assertNotIn("uploaded it as a", prompt)

        self.steps({"reply": json.dumps(dict(GOOD, kind="pants"))})  # a Retag that can tell names it
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        self.assertEqual(self.settled(item["id"])["kind"], "pants")

        self.steps({"reply": json.dumps(dict(GOOD, kind="shoes"))})  # a named kind is never changed by tagging
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        self.assertEqual(self.settled(item["id"])["kind"], "pants")

    def test_auto_kind_failed_tagging_stays_unknown(self):
        self.steps({"exit": 1, "stderr": "down"})
        item = self.settled(self.upload("auto")["id"])
        self.assertEqual((item["tag_status"], item["kind"]), ("failed", "unknown"))
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "jacket"})
        self.assertEqual((status, out["kind"]), (200, "jacket"), "The user names it by hand")

    def test_bad_reply_leaves_item_untagged_with_error(self):
        self.steps({"reply": "a nice plaid shirt"}, {"reply": json.dumps(dict(GOOD, warmth=9))})
        item = self.settled(self.upload()["id"])
        self.assertEqual(item["tags"], {})
        self.assertEqual(item["tag_status"], "failed")
        self.assertIsNone(item["tagged_by"])
        self.assertIn("warmth", item["tag_error"])
        self.assertEqual(len(self.runs()), 2, "one retry with the error, then it gives up")

    def test_bad_reply_fixed_on_retry(self):
        self.steps({"reply": json.dumps(dict(GOOD, seasons=["monsoon"]))}, {"reply": json.dumps(GOOD)})
        item = self.settled(self.upload()["id"])
        self.assertEqual((item["tag_status"], item["tagged_by"]), ("tagged", "claude"))
        self.assertIn("seasons", self.runs()[1]["argv"][1], "the retry says what was wrong")

    def test_failed_run_leaves_item_untagged(self):
        self.steps({"exit": 1, "stderr": "not logged in"})
        item = self.settled(self.upload()["id"])
        self.assertEqual((item["tags"], item["tag_status"]), ({}, "failed"))
        self.assertIn("not logged in", item["tag_error"])

    def test_ian_edits_survive_retag(self):
        item = self.settled(self.upload()["id"])
        mine = dict(item["tags"], warmth=4, vibes=["church"])
        del mine["pattern"]
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": mine})
        self.assertEqual(status, 200)
        self.assertEqual((out["tagged_by"], out["tags"]), ("user", mine))

        self.steps({"reply": json.dumps(dict(GOOD, warmth=1, main_color="red", pattern="striped"))})
        status, out = self.c.call("POST", "/items/%d/retag" % item["id"])
        self.assertEqual(status, 202)
        self.assertEqual(out["tag_status"], "tagging")
        item = self.settled(item["id"])
        self.assertEqual(len(self.runs()), 2, "the retag ran Claude again")
        self.assertEqual(item["tagged_by"], "user")
        self.assertEqual(item["tag_status"], "tagged")
        self.assertEqual(item["hand_tags"], ["vibes", "warmth"], "only the keys the user changed are his")
        self.assertEqual(item["tags"], dict(mine, pattern="striped", main_color="red"),
                         "The user's values kept; Claude's own keys updated and the missing key filled")

    def test_hand_set_new_tags_and_flags_survive_retag(self):
        item = self.settled(self.upload()["id"])
        mine = dict(item["tags"], fit="tight", material=None, print="words", print_text="  Hello   World ",
                    print_ok_for=["Casual"], wrinkles_easily=True, flags=[" itchy", "only with boots", "Itchy"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": mine, "hand_tags": ["collar"]})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["tagged_by"], "user")
        self.assertEqual(out["hand_tags"], ["collar", "fit", "flags", "material", "print", "print_ok_for",
                                            "print_text", "wrinkles_easily"])
        self.assertEqual(out["tags"]["print_text"], "Hello World")
        self.assertEqual(out["tags"]["print_ok_for"], ["casual"])
        self.assertEqual(out["tags"]["flags"], ["itchy", "only with boots"])
        self.assertIsNone(out["tags"]["material"], "a cleared tag stays cleared, and his")

        self.steps({"reply": json.dumps(dict(GOOD, fit="good", material="linen", collar="crew", sleeves="short",
                                             main_color="red", wrinkles_easily=False))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        tags = self.settled(item["id"])["tags"]
        self.assertEqual((tags["fit"], tags["material"], tags["collar"], tags["wrinkles_easily"]),
                         ("tight", None, "button-down", True), "hand-set tags kept")
        self.assertEqual(tags["flags"], ["itchy", "only with boots"])
        self.assertEqual((tags["sleeves"], tags["main_color"]), ("short", "red"), "Claude's tags updated")

    def test_regrade_a_kind_queues_one_job_per_item_and_keeps_hand_tags(self):
        shirts = [self.settled(self.upload()["id"]) for _ in range(3)]
        pants = self.settled(self.upload("pants")["id"])
        retired = shirts[2]
        self.assertEqual(self.c.call("PATCH", "/items/%d" % retired["id"], {"status": "retired"})[0], 200)
        mine = dict(shirts[0]["tags"], warmth=4, formality=7)
        self.assertEqual(self.c.call("PATCH", "/items/%d" % shirts[0]["id"], {"tags": mine})[0], 200)
        before = len(self.runs())

        self.steps({"reply": json.dumps(dict(GOOD, warmth=1, formality=3, main_color="red"))})
        status, out = self.c.call("POST", "/items/retag", {"kind": "shirt"})
        self.assertEqual(status, 202, out)
        self.assertEqual(out["kind"], "shirt")
        self.assertEqual(out["queued"], [shirts[0]["id"], shirts[1]["id"]], "retired items are left out")
        self.assertEqual([i["id"] for i in out["items"]], out["queued"])
        self.assertTrue(all(i["tag_status"] == "tagging" for i in out["items"]))
        done = [self.settled(i) for i in out["queued"]]
        self.assertEqual(len(self.runs()) - before, 2, "one claude run per item of that kind")
        self.assertEqual((done[0]["tags"]["warmth"], done[0]["tags"]["formality"]), (4, 7), "hand tags kept")
        self.assertEqual(done[0]["tags"]["main_color"], "red", "Claude's tags updated")
        self.assertEqual(done[1]["tags"]["formality"], 3)
        self.assertEqual(self.c.call("GET", "/items/%d" % pants["id"])[1]["tags"]["main_color"], "olive green",
                         "other kinds untouched")
        self.assertEqual(self.c.call("GET", "/items/%d" % retired["id"])[1]["tags"]["main_color"], "olive green")

        status, out = self.c.call("POST", "/items/retag", {"kind": "belt"})
        self.assertEqual((status, out["queued"]), (202, []), "a kind with no items queues nothing")
        for bad in ({"kind": "hat"}, {}, ["shirt"]):
            self.assertEqual(self.c.call("POST", "/items/retag", bad)[0], 400, bad)
        self.assertEqual(self.c.call("GET", "/items/retag")[0], 405)
        with mock.patch.dict(os.environ, {"OUTFIT_BUDDY_TAGGING": "off"}):
            self.assertEqual(self.c.call("POST", "/items/retag", {"kind": "shirt"})[0], 503)

    def test_tagging_job_takes_more_care(self):
        self.settled(self.upload()["id"])
        argv = self.runs()[0]["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], tagging.TAG_MODEL)
        self.assertEqual(argv[argv.index("--effort") + 1], tagging.TAG_EFFORT)
        self.assertEqual((tagging.TAG_MODEL, tagging.TAG_EFFORT), ("opus", "high"))
        self.assertIn('look closely at every photo you are given\nbefore you judge "formality", "cut" and "style"',
                      argv[1])
        with tempfile.TemporaryDirectory() as tmp:
            closet = db.Closet(tmp)
            try:
                job = tagging.make_job(closet, {"kind": "shirt", "photo": "x.jpg"})
            finally:
                closet.close()
        self.assertEqual(job.timeout, tagging.TAG_TIMEOUT)
        self.assertGreater(tagging.TAG_TIMEOUT, tagging.claude.DEFAULT_TIMEOUT)
        plain = tagging.claude.Job("hi", claude="claude").command()
        self.assertNotIn("--model", plain, "other jobs keep the account's default")
        self.assertNotIn("--effort", plain)

    def test_patch_refuses_bad_new_tags(self):
        item = self.settled(self.upload()["id"])
        for bad in ({"fit": "baggy"}, {"print": "stripes"}, {"sleeves": 3}, {"collar": "mandarin"},
                    {"wrinkles_easily": "yes"}, {"flags": "itchy"}, {"flags": ["x" * 41]},
                    {"flags": ["f%d" % i for i in range(11)]}, {"print_ok_for": "church"}):
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(item["tags"], **bad)})
            self.assertEqual(status, 400, (bad, out))
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"hand_tags": ["fit"]})[0], 400)
        self.assertEqual(self.c.call("GET", "/items/%d" % item["id"])[1]["tagged_by"], "claude")

    def test_each_new_tag_saved_and_asked_for(self):
        reply = dict(GOOD, fit="loose", material="Cotton", print="logo", print_text="ACME", sleeves="short",
                     collar="crew", print_ok_for=["casual", "gym"], wrinkles_easily=True, needs_undershirt=True)
        self.steps({"reply": json.dumps(reply)})
        tags = self.settled(self.upload()["id"])["tags"]
        self.assertEqual({k: tags[k] for k in tagging.NEW_KEYS},
                         {"fit": "loose", "material": "cotton", "print": "logo", "print_text": "ACME",
                          "print_ok_for": ["casual", "gym"], "sleeves": "short", "collar": "crew",
                          "wrinkles_easily": True, "needs_undershirt": True})
        prompt = self.runs()[0]["argv"][1]
        for key in tagging.NEW_KEYS:
            self.assertIn('"%s"' % key, prompt)
        self.assertIn("not for church, work or an interview", prompt)
        self.assertIn('"unknown" when they is\n  not wearing it (a flat lay', prompt)

    def test_flat_lay_has_unknown_fit(self):
        self.steps({"reply": json.dumps(dict(GOOD, kind="shoes", fit="unknown", sleeves="long", collar="crew"))})
        tags = self.settled(self.upload("shoes")["id"])["tags"]
        self.assertEqual(tags["fit"], "unknown")
        self.assertEqual((tags["sleeves"], tags["collar"]), ("none", "none"), "shoes have no sleeves or collar")

    def test_old_items_without_new_tags(self):
        closet = self.server.closet
        old = {k: GOOD[k] for k in OLD_KEYS}
        claude_item = closet.add_item("shirt", "old1.jpg", old)
        tagging._set_state(closet, claude_item["id"], tagged_by="claude", tag_status="tagged")
        hand_item = closet.add_item("shirt", "old2.jpg", dict(old, warmth=5))
        tagging._set_state(closet, hand_item["id"], tagged_by="user", tag_status="tagged")
        for name in ("old1.jpg", "old2.jpg"):
            with open(os.path.join(closet.photos_dir, name), "wb") as f:
                f.write(JPEG)
        tagging.prepare(closet)  # a restart: items the user changed before F19 keep every tag as his
        status, got = self.c.call("GET", "/items/%d" % hand_item["id"])
        self.assertEqual((status, got["hand_tags"]), (200, sorted(old)))
        self.assertEqual(self.c.call("GET", "/items/%d" % claude_item["id"])[1]["tags"], old, "old items still read")
        self.steps({"reply": json.dumps(dict(GOOD, warmth=1))})
        for item_id in (claude_item["id"], hand_item["id"]):
            self.assertEqual(self.c.call("POST", "/items/%d/retag" % item_id)[0], 202)
            tags = self.settled(item_id)["tags"]
            self.assertEqual({k: tags[k] for k in tagging.NEW_KEYS}, {k: GOOD[k] for k in tagging.NEW_KEYS},
                             "Retag fills the new tags")
        self.assertEqual(closet.get_item(claude_item["id"])["tags"]["warmth"], 1)
        self.assertEqual(closet.get_item(hand_item["id"])["tags"]["warmth"], 5, "The user's old tags kept")

    def test_status_patch_keeps_claude_tags(self):
        item = self.settled(self.upload()["id"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"status": "laundry"})
        self.assertEqual((status, out["tagged_by"]), (200, "claude"))

    def test_retag_after_failure_and_missing_item(self):
        self.steps({"exit": 1, "stderr": "down"}, {"reply": json.dumps(GOOD)})
        item = self.settled(self.upload()["id"])
        self.assertEqual(item["tag_status"], "failed")
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        item = self.settled(item["id"])
        self.assertEqual((item["tag_status"], item["tagged_by"], item["tag_error"]), ("tagged", "claude", None))
        self.assertEqual(self.c.call("POST", "/items/99999/retag")[0], 404)
        self.assertEqual(self.c.call("GET", "/items/%d/retag" % item["id"])[0], 405)

    def test_tagging_off(self):
        with mock.patch.dict(os.environ, {"OUTFIT_BUDDY_TAGGING": "off"}):
            item = self.upload()
            self.assertIsNone(item["tag_status"])
            self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 503)
        self.assertEqual(self.runs(), [])

    def test_damage_from_claude_and_asked_for(self):
        self.steps({"reply": json.dumps(dict(GOOD, damage=["Stain", "missing button", "stain"]))})
        item = self.settled(self.upload()["id"])
        self.assertEqual((item["tags"]["damage"], item["tagged_by"]), (["stain", "missing-button"], "claude"))
        prompt = self.runs()[0]["argv"][1]
        self.assertIn('"damage": a list of the damage you can see', prompt)
        for word in tagging.DAMAGES:
            self.assertIn('"%s"' % word, prompt)
        self.assertIn("never a guess; [] when you see none", prompt)

    def test_hand_set_damage_survives_retag(self):
        item = self.settled(self.upload()["id"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"],
                                  {"tags": dict(item["tags"], damage=["hole", "Frayed"])})
        self.assertEqual(status, 200, out)
        self.assertEqual((out["tags"]["damage"], out["tagged_by"], out["hand_tags"]),
                         (["hole", "frayed"], "user", ["damage"]))
        self.steps({"reply": json.dumps(dict(GOOD, damage=[], main_color="red"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        tags = self.settled(item["id"])["tags"]
        self.assertEqual((tags["damage"], tags["main_color"]), (["hole", "frayed"], "red"), "The user's damage kept")

        # the user clears it ([] is no damage), and that is their too: a Retag that sees a stain keeps it clear.
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(tags, damage=[])})
        self.assertEqual((status, out["tags"]["damage"]), (200, []))
        self.steps({"reply": json.dumps(dict(GOOD, damage=["stain"]))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        self.assertEqual(self.settled(item["id"])["tags"]["damage"], [])

    def test_also_as_from_claude_and_asked_for(self):
        self.steps({"reply": json.dumps(dict(GOOD, also_as="Jacket"))})
        item = self.settled(self.upload()["id"])
        self.assertEqual((item["tags"]["also_as"], item["tagged_by"]), ("jacket", "claude"))
        prompt = self.runs()[0]["argv"][1]
        self.assertIn('- "also_as": for a shirt that also works open as a layer over another shirt', prompt)
        self.steps({"reply": json.dumps(dict(GOOD, kind="jacket", also_as="shirt"))})
        self.assertEqual(self.settled(self.upload("jacket")["id"])["tags"]["also_as"], "shirt")
        # A kind that cannot take it reads as none, and a reply without it means none.
        self.steps({"reply": json.dumps(dict(GOOD, kind="pants", also_as="jacket"))})
        self.assertIsNone(self.settled(self.upload("pants")["id"])["tags"]["also_as"])
        reply = dict(GOOD)
        del reply["also_as"]
        self.steps({"reply": json.dumps(reply)})
        self.assertIsNone(self.settled(self.upload()["id"])["tags"]["also_as"])

    def test_hand_set_also_as_survives_retag(self):
        item = self.settled(self.upload()["id"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(item["tags"], also_as="Jacket")})
        self.assertEqual(status, 200, out)
        self.assertEqual((out["tags"]["also_as"], out["tagged_by"], out["hand_tags"]), ("jacket", "user", ["also_as"]))
        self.steps({"reply": json.dumps(dict(GOOD, also_as=None, main_color="red"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        tags = self.settled(item["id"])["tags"]
        self.assertEqual((tags["also_as"], tags["main_color"]), ("jacket", "red"), "The user's also_as kept")

        # the user clears it (null: only a shirt), and that is their too: a Retag that says "jacket" keeps it clear.
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(tags, also_as=None)})
        self.assertEqual((status, out["tags"]["also_as"]), (200, None))
        self.steps({"reply": json.dumps(dict(GOOD, also_as="jacket"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        self.assertIsNone(self.settled(item["id"])["tags"]["also_as"])

    def test_patch_refuses_bad_also_as(self):
        item = self.settled(self.upload()["id"])
        for bad in ("shirt", "coat", 3, ["jacket"], True):
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(item["tags"], also_as=bad)})
            self.assertEqual(status, 400, (bad, out))
            self.assertIn("also_as", out["error"])
        self.steps({"reply": json.dumps(dict(GOOD, kind="pants"))})
        pants = self.settled(self.upload("pants")["id"])
        status, out = self.c.call("PATCH", "/items/%d" % pants["id"], {"tags": dict(pants["tags"], also_as="jacket")})
        self.assertEqual(status, 400, out)
        self.assertIn("this item is a pants", out["error"])
        self.assertEqual(self.c.call("GET", "/items/%d" % item["id"])[1]["tagged_by"], "claude")
        # A new kind that cannot take the saved also_as clears it, so the app's next PATCH of all tags passes.
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(item["tags"], also_as="jacket")})[0],
                         200)
        status, moved = self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "pants"})
        self.assertEqual((status, moved["tags"]["also_as"]), (200, None), moved)
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"tags": moved["tags"]})[0], 200)

    def test_subkind_from_claude_hand_set_and_kept(self):
        self.steps({"reply": json.dumps(dict(GOOD, subkind="Flannel"))})
        item = self.settled(self.upload()["id"])
        self.assertEqual(item["tags"]["subkind"], "flannel")
        self.assertIn('"subkind"', self.runs()[0]["argv"][1])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(item["tags"], subkind="oxford")})
        self.assertEqual((status, out["tags"]["subkind"], out["hand_tags"]), (200, "oxford", ["subkind"]), out)
        self.steps({"reply": json.dumps(dict(GOOD, subkind="henley", main_color="red"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        tags = self.settled(item["id"])["tags"]
        self.assertEqual((tags["subkind"], tags["main_color"]), ("oxford", "red"), "The user's subkind kept")
        for bad in ("jeans", "hat", 3, ["polo"]):
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(tags, subkind=bad)})
            self.assertEqual(status, 400, (bad, out))
            self.assertIn("subkind", out["error"])
        # A kind change clears a subkind the new kind does not list, and keeps "other" where it is listed.
        status, moved = self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "jacket"})
        self.assertEqual((status, moved["tags"]["subkind"], moved["hand_tags"]), (200, None, ["kind"]), moved)
        self.steps({"reply": json.dumps(dict(GOOD, kind="jacket", subkind="bomber"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        moved = self.settled(item["id"])
        self.assertEqual(moved["tags"]["subkind"], "bomber", "a Retag names the new kind's subkind")
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"tags": moved["tags"]})[0], 200)
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"],
                                     {"tags": dict(moved["tags"], subkind="other")})[0], 200)
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "pants"})[1]["tags"]["subkind"],
                         "other")
        self.assertIsNone(self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "belt"})[1]["tags"]["subkind"])

    def test_cut_and_style_from_claude_hand_set_and_kept(self):
        self.steps({"reply": json.dumps(dict(GOOD, cut="Relaxed", style=["Workwear", "outdoor"]))})
        item = self.settled(self.upload()["id"])
        self.assertEqual((item["tags"]["cut"], item["tags"]["style"]), ("relaxed", ["workwear", "outdoor"]))
        status, out = self.c.call("PATCH", "/items/%d" % item["id"],
                                  {"tags": dict(item["tags"], cut="slim", style=["preppy", "Smart Casual"])})
        self.assertEqual((status, out["tags"]["cut"], out["tags"]["style"], out["hand_tags"]),
                         (200, "slim", ["preppy", "smart-casual"], ["cut", "style"]), out)
        self.steps({"reply": json.dumps(dict(GOOD, cut="oversized", style=["streetwear"], main_color="red"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        tags = self.settled(item["id"])["tags"]
        self.assertEqual((tags["cut"], tags["style"], tags["main_color"]), ("slim", ["preppy", "smart-casual"], "red"),
                         "The user's cut and style kept")
        for bad in ({"cut": "chunky"}, {"cut": "baggy"}, {"cut": 2}, {"style": "casual"}, {"style": [3]},
                    {"style": ["w%d" % i for i in range(11)]}):
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(tags, **bad)})
            self.assertEqual(status, 400, (bad, out))
        # A kind change clears a cut the new kind does not list; a Retag then names one.
        status, moved = self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "shoes"})
        self.assertEqual((status, moved["tags"]["cut"], moved["tags"]["style"]), (200, None, ["preppy", "smart-casual"]))
        self.assertNotIn("cut", moved["hand_tags"])
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"tags": moved["tags"]})[0], 200)
        self.steps({"reply": json.dumps(dict(GOOD, kind="shoes", cut="chunky"))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        self.assertEqual(self.settled(item["id"])["tags"]["cut"], "chunky")
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "pants"})[1]["tags"]["cut"], None)

    def test_old_item_without_cut_or_style(self):
        closet = self.server.closet
        old = {k: GOOD[k] for k in GOOD if k not in ("cut", "style")}  # tagged before F29
        item = closet.add_item("shirt", "old.jpg", old)
        with open(os.path.join(closet.photos_dir, "old.jpg"), "wb") as f:
            f.write(JPEG)
        status, got = self.c.call("GET", "/items/%d" % item["id"])
        self.assertEqual((status, got["tags"]), (200, old), "an old item still reads")
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, warmth=4)})
        self.assertEqual(status, 200, out)
        self.assertFalse({"cut", "style"} & set(out["tags"]))
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "shoes"})[0], 200)
        self.steps({"reply": json.dumps(dict(GOOD, kind="shoes"))})
        item2 = closet.add_item("shirt", "old.jpg", old)
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item2["id"])[0], 202)
        tags = self.settled(item2["id"])["tags"]
        self.assertEqual((tags["cut"], tags["style"]), ("regular", ["casual", "outdoor"]), "Retag fills them")

    def test_old_item_without_subkind(self):
        closet = self.server.closet
        old = {k: GOOD[k] for k in GOOD if k != "subkind"}  # tagged before F24a
        item = closet.add_item("pants", "old.jpg", old)
        with open(os.path.join(closet.photos_dir, "old.jpg"), "wb") as f:
            f.write(JPEG)
        status, got = self.c.call("GET", "/items/%d" % item["id"])
        self.assertEqual((status, got["tags"]), (200, old), "an old item still reads")
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, warmth=4)})
        self.assertEqual(status, 200, out)
        self.assertNotIn("subkind", out["tags"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, subkind="Dress Pants")})
        self.assertEqual((status, out["tags"]["subkind"]), (200, "dress-pants"))
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"kind": "shirt"})[0], 200)

    def test_patch_refuses_bad_damage(self):
        item = self.settled(self.upload()["id"])
        for bad in ("stain", ["rip"], [3], [""], {"stain": True}):
            status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(item["tags"], damage=bad)})
            self.assertEqual(status, 400, (bad, out))
            self.assertIn("damage", out["error"])
        self.assertEqual(self.c.call("GET", "/items/%d" % item["id"])[1]["tagged_by"], "claude")

    def test_old_item_without_damage(self):
        closet = self.server.closet
        old = {k: GOOD[k] for k in GOOD if k != "damage"}  # tagged before F23a
        item = closet.add_item("shirt", "old.jpg", old)
        with open(os.path.join(closet.photos_dir, "old.jpg"), "wb") as f:
            f.write(JPEG)
        status, got = self.c.call("GET", "/items/%d" % item["id"])
        self.assertEqual((status, got["tags"]), (200, old), "an old item still reads")
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, warmth=4)})
        self.assertEqual(status, 200, out)
        self.assertNotIn("damage", out["tags"])
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, damage=["pilling"])})
        self.assertEqual((status, out["tags"]["damage"]), (200, ["pilling"]))
        item2 = closet.add_item("shirt", "old.jpg", old)
        self.steps({"reply": json.dumps(dict(GOOD, damage=["frayed"]))})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item2["id"])[0], 202)
        self.assertEqual(self.settled(item2["id"])["tags"]["damage"], ["frayed"], "Retag fills it")

    def test_old_item_without_material_patches(self):
        closet = self.server.closet
        old = {k: GOOD[k] for k in OLD_KEYS}
        item = closet.add_item("shirt", "old.jpg", old)
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, warmth=4)})
        self.assertEqual(status, 200, out)
        self.assertNotIn("material", out["tags"])
        self.assertEqual(out["tags"]["warmth"], 4)
        status, out = self.c.call("PATCH", "/items/%d" % item["id"], {"tags": dict(old, material="Linen")})
        self.assertEqual((status, out["tags"]["material"]), (200, "linen"))

    def test_closeups_sent_to_claude_then_removed(self):
        """A real photo: Claude is sent the whole photo and its close-ups, which are gone once it ends."""
        if Image is None:
            self.skipTest("Pillow is not installed")
        path = os.path.join(self.tmp.name, "plaid.jpg")
        photo_jpeg(path, 1200, 1600)
        with open(path, "rb") as f:
            status, item = self.c.call("POST", "/items?kind=shirt", f.read(), {"Content-Type": "image/jpeg"})
        self.assertEqual(status, 201, item)
        item = self.settled(item["id"])
        self.assertEqual((item["tag_status"], item["tags"]["pattern"], item["tags"]["material"]),
                         ("tagged", "plaid", "flannel"))
        prompt = self.runs()[0]["argv"][1]
        folder = tagging.closeups_dir(self.server.closet, item["id"])
        for n in (1, 2, 3):
            self.assertIn(os.path.join(folder, "closeup-%d.jpg" % n), prompt)
        self.assertIn("other 3 are close-ups", prompt)
        self.assertFalse(os.path.exists(folder), "close-ups removed once tagging ended")

    def test_restart_marks_cut_off_tagging_failed(self):
        closet = self.server.closet
        item = self.settled(self.upload()["id"])
        tagging._set_state(closet, item["id"], tag_status="tagging")
        tagging.prepare(closet)
        item = closet.get_item(item["id"])
        self.assertEqual(item["tag_status"], "failed")
        self.assertIn("retag", item["tag_error"])

    def test_sweatshirt_or_hoodie_reply_makes_a_jacket(self):
        """B9: a sweatshirt or hoodie is a layer, so a jacket, whatever kind it was uploaded as (shirt) and
        whatever kind Claude names: its subkind is kept and the item moves to the jacket slot."""
        hoodie = dict(GOOD, kind="jacket", subkind="hoodie", collar="hood", also_as=None)  # item 99's reply
        self.steps({"reply": json.dumps(hoodie)})
        item = self.settled(self.upload("shirt")["id"])
        self.assertEqual((item["kind"], item["tags"]["kind"], item["tags"]["subkind"]),
                         ("jacket", "jacket", "hoodie"), item)

        sweat = dict(GOOD, kind="shirt", subkind="Sweatshirt", collar="crew", also_as="jacket")  # item 84's reply
        self.steps({"reply": json.dumps(sweat)})
        item = self.settled(self.upload("shirt")["id"])
        self.assertEqual((item["kind"], item["tags"]["kind"], item["tags"]["subkind"], item["tags"]["also_as"]),
                         ("jacket", "jacket", "sweatshirt", None), item)
        self.assertEqual(self.settled(self.upload("auto")["id"])["kind"], "jacket", "kind=auto too")

        # A Retag of a jacket whose tags said "shirt" (moved on open) makes its tags say jacket too.
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % item["id"])[0], 202)
        item = self.settled(item["id"])
        self.assertEqual((item["kind"], item["tags"]["kind"]), ("jacket", "jacket"))
        self.assertEqual(self.c.call("PATCH", "/items/%d" % item["id"], {"tags": item["tags"]})[0], 200,
                         "the app can send the tags back")

        # the user's own subkind wins: a shirt they calls a sweater stays a shirt.
        self.steps({"reply": json.dumps(GOOD)})
        tee = self.settled(self.upload("shirt")["id"])
        status, out = self.c.call("PATCH", "/items/%d" % tee["id"], {"tags": dict(tee["tags"], subkind="sweater")})
        self.assertEqual(status, 200, out)
        self.steps({"reply": json.dumps(sweat)})
        self.assertEqual(self.c.call("POST", "/items/%d/retag" % tee["id"])[0], 202)
        tee = self.settled(tee["id"])
        self.assertEqual((tee["kind"], tee["tags"]["subkind"]), ("shirt", "sweater"))

        # Pants are never moved, whatever Claude says.
        pants = self.settled(self.upload("pants")["id"])
        self.assertEqual(pants["kind"], "pants")

        # Claude seeing pants in a shirt's photo keeps its own word (the wrong-upload warning), and no move.
        self.steps({"reply": json.dumps(dict(sweat, kind="pants"))})
        odd = self.settled(self.upload("shirt")["id"])
        self.assertEqual((odd["kind"], odd["tags"]["kind"], odd["tags"]["subkind"]), ("shirt", "pants", "other"))


class CheckTagsTest(unittest.TestCase):
    def test_tidies(self):
        tags = tagging.check_tags(dict(GOOD, accent_colors=[" Brown", "brown"], extra="dropped", warmth=3.0))
        self.assertEqual(tags["accent_colors"], ["brown"])
        self.assertNotIn("extra", tags)
        self.assertIs(type(tags["warmth"]), int)

    def test_refuses(self):
        self.assertEqual(tagging.check_tags(dict(GOOD, kind="unknown"), "unknown")["kind"], "unknown")
        for bad in (dict(GOOD, kind="hat"), dict(GOOD, kind="unknown"),dict(GOOD, formality=0), dict(GOOD, neutral="yes"),
                    dict(GOOD, vibes=[]), dict(GOOD, accent_colors="brown"), dict(GOOD, warmth=True),
                    dict(GOOD, main_color=""), dict(GOOD, fit="baggy"), dict(GOOD, material=""),
                    dict(GOOD, print="stripes"), dict(GOOD, print_text=None), dict(GOOD, print_ok_for="church"),
                    dict(GOOD, sleeves="three-quarter"), dict(GOOD, collar="mandarin"),
                    dict(GOOD, wrinkles_easily="no"), dict(GOOD, needs_undershirt=None)):
            with self.assertRaises(ValueError):
                tagging.check_tags(bad)
        reply = dict(GOOD)
        del reply["fit"]
        with self.assertRaises(KeyError):  # claude.Job asks again for a missing key (required=TAG_KEYS)
            tagging.check_tags(reply)

    def test_formality_1_to_10(self):
        # F47: formality is a whole number 1-10; warmth stays 1-5
        for value in (1, 6, 10, 7.0):
            self.assertEqual(tagging.check_tags(dict(GOOD, formality=value))["formality"], int(value))
        for value in (0, 11, 5.5, True, "7"):
            with self.assertRaisesRegex(ValueError, "'formality' must be a whole number from 1 to 10"):
                tagging.check_tags(dict(GOOD, formality=value))
        with self.assertRaisesRegex(ValueError, "'warmth' must be a whole number from 1 to 5"):
            tagging.check_tags(dict(GOOD, warmth=6))

    def test_print_none_clears_print_text_and_long_text_is_cut(self):
        tags = tagging.check_tags(dict(GOOD, print="none", print_text="oops", print_ok_for=["church"]))
        self.assertEqual((tags["print_text"], tags["print_ok_for"]), ("", []))
        tags = tagging.check_tags(dict(GOOD, print="words", print_text="w " * 80, print_ok_for=["Casual"]))
        self.assertEqual(len(tags["print_text"]), tagging.MAX_PRINT_TEXT)
        self.assertEqual(tags["print_ok_for"], ["casual"])

    def test_prepare_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            closet = db.Closet(tmp)
            try:
                tagging.prepare(closet)
                tagging.prepare(closet)  # twice is fine
                self.assertEqual(closet.add_item("shoes", "s.jpg")["tagged_by"], None)
            finally:
                closet.close()

    def test_suede_or_mesh_never_ok_in_rain(self):
        for material in ("suede", "Mesh", "suede leather", "faux-suede"):
            tags = tagging.check_tags(dict(GOOD, kind="shoes", material=material, ok_in_rain=True))
            self.assertIs(tags["ok_in_rain"], False, material)
        self.assertIs(tagging.check_tags(dict(GOOD, material="wool", ok_in_rain=True))["ok_in_rain"], True)
        self.assertIs(tagging.check_tags(dict(GOOD, material="linen", ok_in_rain=True))["ok_in_rain"], True)

    def test_linen_or_mesh_is_light(self):
        self.assertEqual(tagging.check_tags(dict(GOOD, material="linen", warmth=4))["warmth"], 2)
        self.assertEqual(tagging.check_tags(dict(GOOD, material="cotton-mesh", warmth=3))["warmth"], 2)
        self.assertEqual(tagging.check_tags(dict(GOOD, material="linen", warmth=1))["warmth"], 1)
        self.assertEqual(tagging.check_tags(dict(GOOD, material="wool", warmth=4))["warmth"], 4)

    def test_damage(self):
        self.assertEqual(tagging.check_tags(dict(GOOD, damage=[" Hole", "worn sole", "Broken_Zipper", "hole"]))
                         ["damage"], ["hole", "worn-sole", "broken-zipper"])
        reply = dict(GOOD)
        del reply["damage"]
        self.assertEqual(tagging.check_tags(reply)["damage"], [], "a reply without damage saw none")
        self.assertNotIn("damage", tagging.REPLY_KEYS)
        self.assertIn("damage", tagging.TAG_KEYS)
        self.assertNotIn("damage", tagging.NEW_KEYS)
        for bad in ("stain", ["rip"], [""], [None], None):
            with self.assertRaises(ValueError):
                tagging.check_tags(dict(GOOD, damage=bad))
        self.assertIn('Look for "damage" in them too', tagging.CLOSEUPS_NOTE)

    def test_faded_is_a_style_not_damage(self):
        """F53a: faded, washed and distressed are style words; as damage they are refused, saying why."""
        self.assertNotIn("faded", tagging.DAMAGES)
        for word in ("faded", "washed", "distressed"):
            self.assertIn(word, tagging.STYLES)
            with self.assertRaises(ValueError) as e:
                tagging.check_tags(dict(GOOD, damage=["stain", word.title()]))
            self.assertIn("is a style, not damage", str(e.exception))
        self.assertEqual(tagging.check_tags(dict(GOOD, style=["casual", "Faded", "distressed"]))["style"],
                         ["casual", "faded", "distressed"])
        self.assertEqual(set(tagging.REAL_DAMAGES) - set(tagging.DAMAGES), set())

    def test_prompt_says_worn_look_is_style_and_damage_lowers_formality(self):
        prompt = self.prompt()
        self.assertIn("Wear made on purpose (washed, faded, distressed or ripped jeans, a raw hem) is a style, "
                      "not damage", prompt)
        self.assertIn('put it in "style" ("faded", "washed", "distressed"), not here', prompt)
        self.assertIn("real damage (stain, hole, tear, missing-button, broken-zipper, worn-sole) lowers it a "
                      "step or two", prompt)
        damage_line = prompt[prompt.index('"damage": a list'):prompt.index("Wear made on purpose")]
        self.assertNotIn('"faded"', damage_line, "faded is not offered as damage")

    def test_also_as(self):
        self.assertEqual(tagging.check_tags(dict(GOOD, also_as=" JACKET "))["also_as"], "jacket")
        for none in (None, "", "none", "null", "shirt"):  # a shirt naming its own kind: no other slot
            self.assertIsNone(tagging.check_tags(dict(GOOD, also_as=none))["also_as"], none)
        self.assertEqual(tagging.check_tags(dict(GOOD, kind="jacket", also_as="shirt"))["also_as"], "shirt")
        self.assertIsNone(tagging.check_tags(dict(GOOD, kind="shoes", also_as="jacket"))["also_as"])
        for bad in ("coat", 3, ["jacket"]):
            with self.assertRaises(ValueError):
                tagging.check_tags(dict(GOOD, also_as=bad))
        self.assertNotIn("also_as", tagging.REPLY_KEYS)
        self.assertIn("also_as", tagging.TAG_KEYS)
        with self.assertRaises(ValueError):
            tagging.check_also_as("shirt", "shirt")  # by hand, strict

    def prompt(self):
        """The prompt make_job sends, for a shirt."""
        with tempfile.TemporaryDirectory() as tmp:
            closet = db.Closet(tmp)
            try:
                job = tagging.make_job(closet, {"kind": "shirt", "photo": "x.jpg"})
            finally:
                closet.close()
        return job.prompt

    def test_formality_anchors_in_the_prompt(self):
        prompt = self.prompt()
        self.assertIn('"formality": how dressy it is, a whole number 1 to 10: 1 gym wear, 2 lounge or sweats, '
                      "3 a graphic tee, 4 a plain tee or jeans, 5 a polo or", prompt)
        for anchor in ("6 a casual button-up or chinos", "7 an oxford shirt", "8 a blazer (church)", "9 a suit",
                       "10 black tie", "sneakers 3-4", "dress shoes 8-9"):
            self.assertIn(anchor, prompt)
        self.assertNotIn("5 (suit, church best)", prompt)

    def test_cut_and_style(self):
        tags = tagging.check_tags(dict(GOOD, cut=" Slim ", style=["Smart Casual", "preppy", "smart-casual", "Ivy"]))
        self.assertEqual((tags["cut"], tags["style"]), ("slim", ["smart-casual", "preppy", "ivy"]))
        self.assertEqual(tagging.check_tags(dict(GOOD, kind="shoes", cut="Chunky"), "shoes")["cut"], "chunky")
        self.assertIsNone(tagging.check_tags(dict(GOOD, kind="shoes", cut="slim"), "shoes")["cut"],
                          "a cut the kind does not list reads as null")
        self.assertIsNone(tagging.check_tags(dict(GOOD, cut="tapered"))["cut"])
        self.assertIsNone(tagging.check_tags(dict(GOOD, kind="watch", cut="regular"))["cut"])
        # Checked against the item's kind, not the kind Claude sees.
        self.assertIsNone(tagging.check_tags(dict(GOOD, kind="shoes", cut="chunky"), "shirt")["cut"])
        reply = dict(GOOD)
        del reply["cut"], reply["style"]
        tags = tagging.check_tags(reply)
        self.assertEqual((tags["cut"], tags["style"]), (None, []), "a reply without them means null and []")
        for bad in (dict(GOOD, cut=3), dict(GOOD, style="casual"), dict(GOOD, style=[1]),
                    dict(GOOD, style=["x" * 31]), dict(GOOD, style=["s%d" % i for i in range(11)])):
            with self.assertRaises(ValueError):
                tagging.check_tags(bad)
        for key in ("cut", "style"):
            self.assertNotIn(key, tagging.REPLY_KEYS)
            self.assertIn(key, tagging.TAG_KEYS)
        with self.assertRaises(ValueError):
            tagging.check_cut("chunky", "shirt")  # by hand, strict
        with self.assertRaises(ValueError):
            tagging.check_cut("regular", "belt")
        prompt = self.prompt()
        self.assertIn('"cut": how the piece is made to sit', prompt)
        self.assertIn('"slim", "regular", "relaxed", "oversized", "athletic"', prompt)
        self.assertIn('"sleek", "chunky", "regular"', prompt)
        self.assertIn('"style": a list', prompt)
        self.assertIn('"smart-casual"', prompt)

    def test_subkind(self):
        self.assertEqual(tagging.check_tags(dict(GOOD, subkind=" Button Down "))["subkind"], "button-down")
        self.assertEqual(tagging.check_tags(dict(GOOD, subkind="flannel"), "shirt")["subkind"], "flannel")
        self.assertEqual(tagging.check_tags(dict(GOOD, subkind="Other"))["subkind"], "other")
        self.assertEqual(tagging.check_tags(dict(GOOD, subkind="bomber"))["subkind"], "other",
                         "a word the kind does not list reads as other")
        # Checked against the item's kind, not the kind Claude sees.
        self.assertEqual(tagging.check_tags(dict(GOOD, kind="jacket", subkind="bomber"), "shirt")["subkind"], "other")
        self.assertEqual(tagging.check_tags(dict(GOOD, kind="jacket", subkind="bomber"), "unknown")["subkind"],
                         "bomber", "kind=auto: Claude's kind")
        reply = dict(GOOD)
        reply.pop("subkind", None)
        self.assertIsNone(tagging.check_tags(reply)["subkind"], "a reply without it means null")
        for none in (None, "", "none"):
            self.assertIsNone(tagging.check_tags(dict(GOOD, subkind=none))["subkind"], none)
        self.assertIsNone(tagging.check_tags(dict(GOOD, kind="belt", subkind="other"))["subkind"])
        self.assertIsNone(tagging.check_tags(dict(GOOD, kind="unknown", subkind="jeans"), "unknown")["subkind"])
        for bad in (3, ["jeans"], True):
            with self.assertRaises(ValueError):
                tagging.check_tags(dict(GOOD, subkind=bad))
        self.assertNotIn("subkind", tagging.REPLY_KEYS)
        self.assertIn("subkind", tagging.TAG_KEYS)
        with self.assertRaises(ValueError):
            tagging.check_subkind("jeans", "shirt")  # by hand, strict
        with self.assertRaises(ValueError):
            tagging.check_subkind("other", "watch")
        prompt = self.prompt()
        self.assertIn('"subkind"', prompt)
        self.assertIn('for a pants: "jeans", "chinos"', prompt)
        self.assertIn('"chelsea-boots"', prompt)

    def test_prompt_asks_material_from_closeups_for_warmth_and_rain(self):
        prompt = tagging.PROMPT
        self.assertIn('"material"', prompt)
        self.assertIn('let it guide "warmth"', prompt)
        self.assertIn('"ok_in_rain" (suede, canvas and mesh are not)', prompt)
        self.assertIn('"material" from them too', tagging.CLOSEUPS_NOTE)

    def test_clothes_still_need_warmth_and_rain(self):
        reply = dict(GOOD)
        del reply["warmth"]
        with self.assertRaises(ValueError) as caught:
            tagging.check_tags(reply)
        self.assertIn("'warmth'", str(caught.exception))
        self.assertNotIn("warmth", tagging.REPLY_KEYS)
        self.assertIn("warmth", tagging.TAG_KEYS)


try:
    from PIL import Image
except ImportError:  # the server tags from the whole photo without Pillow; these tests need it
    Image = None


def photo_jpeg(path, width, height):
    """A JPEG of a fine check: light one-pixel lines every 4 pixels both ways on dark grey, which
    shrinking blurs to one grey (light, not coloured, lines: JPEG keeps brightness at full resolution)."""
    img = Image.new("RGB", (width, height), (60, 60, 60))
    px = img.load()
    for x in range(0, width, 4):
        for y in range(height):
            px[x, y] = (230, 230, 230)
    for y in range(0, height, 4):
        for x in range(width):
            px[x, y] = (230, 230, 230)
    img.save(path, "JPEG", quality=95)


@unittest.skipIf(Image is None, "Pillow is not installed")
class CloseupsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.closet = db.Closet(tmp.name)
        self.addCleanup(self.closet.close)
        tagging.prepare(self.closet)

    def add(self, width, height, data=None):
        name = "shirt-%dx%d.jpg" % (width, height)
        path = os.path.join(self.closet.photos_dir, name)
        if data is None:
            photo_jpeg(path, width, height)
        else:
            with open(path, "wb") as f:
                f.write(data)
        return self.closet.add_item("shirt", name)

    def test_job_has_photo_then_full_resolution_closeups(self):
        item = self.add(1200, 1600)  # what the iPhone app uploads
        closeups = tagging.make_closeups(self.closet, item)
        self.assertEqual(len(closeups), 3)
        job = tagging.make_job(self.closet, item, closeups)
        self.assertEqual(job.images[0], os.path.join(self.closet.photos_dir, item["photo"]))
        self.assertEqual(job.images[1:], closeups)
        self.assertIn("other 3 are close-ups", job.prompt)
        self.assertIn("a\nfine plaid, check, herringbone or pinstripe can look solid", job.prompt)
        with Image.open(job.images[0]) as photo:
            for path in closeups:
                self.assertEqual(os.path.dirname(path), tagging.closeups_dir(self.closet, item["id"]))
                with Image.open(path) as crop:
                    self.assertEqual(crop.size, (720, 720), "60% of the short side, not scaled")
                    # full resolution: the one-pixel check lines are still there, not blurred to grey
                    left, top = tagging.closeup_boxes(*photo.size)[closeups.index(path)][:2]
                    x = (4 - left % 4) % 4  # a line's column in the crop
                    y = (6 - top % 4) % 4  # a row between the across lines
                    line = [crop.getpixel((x + 4 * n, y + 4 * n))[0] for n in range(20)]
                    between = [crop.getpixel((x + 2 + 4 * n, y + 4 * n))[0] for n in range(20)]
                    self.assertGreater(min(line), 170)
                    self.assertLess(max(between), 120)
        tagging.remove_closeups(self.closet, item["id"])
        self.assertFalse(os.path.exists(tagging.closeups_dir(self.closet, item["id"])))

    def test_boxes(self):
        self.assertEqual(tagging.closeup_boxes(4000, 3000),
                         [(1550, 1050, 2450, 1950), (1550, 450, 2450, 1350), (1550, 1650, 2450, 2550)],
                         "at most 900 pixels; centre, above, below")
        boxes = tagging.closeup_boxes(1200, 1600)
        self.assertEqual(boxes[0], (240, 440, 960, 1160))
        for left, top, right, bottom in boxes + tagging.closeup_boxes(100, 50):
            self.assertTrue(0 <= left < right and 0 <= top < bottom)
        self.assertTrue(all(r <= 100 and b <= 50 for _, _, r, b in tagging.closeup_boxes(100, 50)))
        self.assertEqual(tagging.closeup_boxes(1, 1), [])

    def test_crop_failure_falls_back_to_whole_photo(self):
        item = self.add(10, 10, data=JPEG)  # not a real JPEG
        self.assertEqual(tagging.make_closeups(self.closet, item), [])
        self.assertFalse(os.path.exists(tagging.closeups_dir(self.closet, item["id"])))
        job = tagging.make_job(self.closet, item, [])
        self.assertEqual(job.images, [os.path.join(self.closet.photos_dir, item["photo"])])
        self.assertNotIn("close-ups", job.prompt)
        good = self.add(800, 600)
        with mock.patch.dict(sys.modules, {"PIL": None}):  # Pillow missing
            self.assertEqual(tagging.make_closeups(self.closet, good), [])


if __name__ == "__main__":
    unittest.main()
