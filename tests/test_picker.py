"""The outfit picker (server/outfit_buddy/picker.py) with tests/fake_claude.py as claude."""

import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import date, timedelta
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, db, picker  # noqa: E402
from tests.test_server import Client  # noqa: E402

FAKE = os.path.join(HERE, "fake_claude.py")
TODAY = date.today()

WEATHER = {"available": True, "high": 66, "low": 52, "feels_like": 61, "rain_chance": 10, "warmth": [2, 3],
           "long_sleeves": False, "shorts_ok": False, "rain": False, "layer": False, "windy": False,
           "notes": ["Feels like 61°F (50-65°F, 8:00-20:00): warmth 2-3."]}


def tags(color, warmth=2, neutral=True, pattern="solid", rain=True):
    return {"main_color": color, "accent_colors": [], "neutral": neutral, "pattern": pattern,
            "formality": 3, "warmth": warmth, "ok_in_rain": rain, "seasons": ["fall"], "vibes": ["casual"]}


def outfit(shirt, pants, shoes, jacket=None, why="goes together"):
    return {"shirt": shirt, "pants": pants, "shoes": shoes, "jacket": jacket, "why": why}


def reply(main, *alternates):
    return {"reply": json.dumps(dict(main, alternates=list(alternates)))}


class PickerBase(unittest.TestCase):
    """A closet of 9 items (one in the laundry) and two past wears; claude is the fake."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.replies = os.path.join(self.tmp.name, "replies.json")
        self.runlog = os.path.join(self.tmp.name, "runs.jsonl")
        env = mock.patch.dict(os.environ, {"OUTFIT_BUDDY_CLAUDE": FAKE, "FAKE_CLAUDE_REPLIES": self.replies,
                                           "FAKE_CLAUDE_LOG": self.runlog, "OUTFIT_BUDDY_TAGGING": "off"})
        env.start()
        self.addCleanup(env.stop)
        self.closet = db.Closet(os.path.join(self.tmp.name, "data"))
        self.addCleanup(self.closet.close)
        add = self.closet.add_item
        self.shirt_old = add("shirt", "s1.jpg", tags("white"))["id"]  # worn yesterday
        self.shirt_new = add("shirt", "s2.jpg", tags("green", neutral=False, pattern="plaid"))["id"]
        self.pants_a = add("pants", "p1.jpg", tags("navy"))["id"]  # worn yesterday
        self.pants_b = add("pants", "p2.jpg", tags("khaki"))["id"]
        self.shoes_a = add("shoes", "f1.jpg", tags("brown", rain=False))["id"]
        self.shoes_b = add("shoes", "f2.jpg", tags("black"))["id"]
        self.shoes_c = add("shoes", "f3.jpg", tags("grey"))["id"]
        self.jacket = add("jacket", "j1.jpg", tags("grey", warmth=3))["id"]
        self.laundry = add("shirt", "s3.jpg", tags("red", neutral=False))["id"]
        self.closet.update_item(self.laundry, status="laundry")
        self.closet.add_wear(self.shirt_old, self.pants_a, self.shoes_a,
                             day=(TODAY - timedelta(days=1)).isoformat())
        self.closet.add_wear(self.shirt_new, self.pants_b, self.shoes_b,
                             day=(TODAY - timedelta(days=20)).isoformat())

    def steps(self, *steps):
        with open(self.replies, "w") as f:
            json.dump(list(steps), f)

    def prompts(self):
        try:
            with open(self.runlog) as f:
                runs = [json.loads(line) for line in f]
        except FileNotFoundError:
            return []
        return [r["argv"][r["argv"].index("-p") + 1] for r in runs]

    def pick(self, vibe="casual", weather=WEATHER):
        return picker.pick(self.closet, vibe, weather, today=TODAY)

    def good(self, jacket=None, why="haven't worn the green plaid in 3 weeks"):
        return outfit(self.shirt_new, self.pants_b, self.shoes_a, jacket, why=why)

    def alts(self, jacket=None):
        """Two more valid outfits, different from good() and each other."""
        return [outfit(self.shirt_new, self.pants_b, self.shoes_b, jacket, why="alt b"),
                outfit(self.shirt_new, self.pants_b, self.shoes_c, jacket, why="alt c")]

    def full(self, jacket=None):
        """A reply with good() and two valid alternates."""
        return reply(self.good(jacket), *self.alts(jacket))


class PickerTest(PickerBase):
    def test_valid_pick(self):
        self.steps(reply(self.good(), outfit(self.shirt_new, self.pants_b, self.shoes_b),
                         outfit(self.shirt_new, self.pants_b, self.shoes_c, self.jacket, why="with a layer")))
        out = self.pick()
        self.assertEqual(len(self.prompts()), 1)
        self.assertEqual(out["tries"], 1)
        self.assertEqual(out["outfit"], {"shirt": self.shirt_new, "pants": self.pants_b, "shoes": self.shoes_a,
                                         "jacket": None, "belt": None, "watch": None})
        self.assertEqual(out["why"], "haven't worn the green plaid in 3 weeks")
        self.assertEqual(out["vibe"], "casual")
        self.assertEqual(out["pieces"]["shirt"]["photo_url"], "/photos/s2.jpg")
        self.assertNotIn("jacket", out["pieces"])
        self.assertEqual(len(out["alternates"]), 2)
        self.assertEqual(out["alternates"][1]["outfit"]["jacket"], self.jacket)
        self.assertEqual(out["weather"]["warmth"], [2, 3])
        saved = picker.get_outfit(self.closet, out["id"])
        self.assertEqual(saved["outfit"], out["outfit"])
        self.assertEqual(saved["vibe"], "casual")
        self.assertEqual(picker.get_outfit(self.closet, out["alternates"][0]["id"])["outfit"],
                         out["alternates"][0]["outfit"])
        self.assertEqual(len({out["id"]} | {a["id"] for a in out["alternates"]}), 3)

    def test_belt_and_watch_picked(self):
        prompt_before = picker.build_prompt("casual", self.closet.list_items(), [], {}, [], WEATHER)
        self.assertIn('no belt or watch is available, so set "belt" and "watch" to null', prompt_before)
        add = self.closet.add_item
        belt = add("belt", "b1.jpg", dict(tags("brown"), material="leather"))["id"]
        watch = add("watch", "w1.jpg", dict(tags("silver"), material="metal"))["id"]
        dressed = dict(self.good(), belt=belt, watch=watch)
        swapped = dict(self.alts()[0], belt=watch)  # a watch given as the belt: sent back
        self.steps(reply(dressed, swapped, self.alts()[1]), reply(dressed, *self.alts()))
        out = self.pick()
        prompts = self.prompts()
        self.assertIn("add a belt when the pants take one", prompts[0])
        self.assertIn("brown leather with brown shoes, black with black", prompts[0])
        self.assertIn("add a watch when it suits the vibe", prompts[0])
        self.assertIn('"belt", "watch": an item id each, or null for none (never required)', prompts[0])
        self.assertNotIn("no belt or watch is available", prompts[0])
        self.assertEqual(len(prompts), 2)
        self.assertIn("belt: item %d is a watch, not a belt" % watch, prompts[1])
        self.assertEqual((out["outfit"]["belt"], out["outfit"]["watch"]), (belt, watch))
        self.assertEqual(out["pieces"]["belt"]["photo_url"], "/photos/b1.jpg")
        self.assertEqual(out["pieces"]["watch"]["id"], watch)
        self.assertEqual(picker.get_outfit(self.closet, out["id"])["outfit"]["belt"], belt)
        # The alternates have neither, and are still valid outfits.
        self.assertEqual([(a["outfit"]["belt"], a["outfit"]["watch"]) for a in out["alternates"]],
                         [(None, None), (None, None)])
        self.assertNotIn("belt", out["alternates"][0]["pieces"])

    def test_broken_pick_is_sent_back_then_fixed(self):
        # The white shirt was worn yesterday: its 10-day window blocks it.
        bad = outfit(self.shirt_old, self.pants_b, self.shoes_b)
        self.steps(reply(bad, bad), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertEqual(out["tries"], 2)
        self.assertEqual(out["outfit"]["shirt"], self.shirt_new)
        self.assertEqual(len(out["alternates"]), 2)
        self.assertIn("broke the server's hard rules", prompts[1])
        self.assertIn("main pick (shirt %d, pants %d, shoes %d): shirt %d was worn yesterday" % (
            self.shirt_old, self.pants_b, self.shoes_b, self.shirt_old), prompts[1])
        self.assertNotIn("broke the server's hard rules", prompts[0])

    def test_broken_alternate_is_sent_back(self):
        stale = outfit(self.shirt_new, self.pants_a, self.shoes_b)  # pants worn yesterday
        self.steps(reply(self.good(), stale, self.alts()[0]), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("alternate 1 (shirt %d, pants %d, shoes %d): pants %d was worn yesterday" % (
            self.shirt_new, self.pants_a, self.shoes_b, self.pants_a), prompts[1])
        self.assertEqual(out["outfit"], picker.read_outfit(self.good())[0])  # the first valid main pick
        self.assertEqual([a["why"] for a in out["alternates"]], ["alt b", "alt c"])

    def test_gives_up_after_two_retries(self):
        bad = outfit(self.shirt_old, self.pants_b, self.shoes_b)
        laundry = outfit(self.laundry, self.pants_b, self.shoes_b)
        self.steps(reply(bad), reply(laundry), reply(bad), self.full())
        with self.assertRaises(picker.NoValidOutfit) as caught:
            self.pick()
        self.assertEqual(len(self.prompts()), 3)  # the first pick and 2 retries, no more
        self.assertIn("broke the outfit rules 3 times", str(caught.exception))
        self.assertIn("worn yesterday", str(caught.exception))
        self.assertTrue(caught.exception.broken)

    def test_gives_up_but_shows_the_best_valid_outfit(self):
        bad = outfit(self.shirt_old, self.pants_b, self.shoes_b)
        stale = outfit(self.shirt_new, self.pants_a, self.shoes_b, why="alternate")  # pants worn yesterday
        fine = outfit(self.shirt_new, self.pants_b, self.shoes_b, why="the valid alternate")
        self.steps(reply(bad, stale), reply(bad, fine), reply(bad))
        out = self.pick()
        self.assertEqual(len(self.prompts()), 3)
        self.assertEqual(out["tries"], 3)
        self.assertEqual(out["why"], "the valid alternate")
        self.assertEqual(out["alternates"], [])

    def test_too_few_outfits_are_asked_for_again(self):
        self.steps(reply(self.good()), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("not enough different outfits: 1 valid so far, 3 wanted", prompts[1])
        self.assertEqual(len(out["alternates"]), 2)

    def test_prompt_has_weather_days_since_worn_and_color_rules(self):
        self.steps(self.full(self.jacket))
        self.pick(vibe="church")
        prompt = self.prompts()[0]
        self.assertIn("warmth target 2-3", prompt)
        self.assertIn("Feels like 61°F", prompt)
        self.assertIn("At most one bold color or pattern", prompt)
        self.assertIn("Neutrals (black, white, grey, navy, tan, beige, denim, brown) go with anything", prompt)
        self.assertIn("No two clashing patterns", prompt)
        self.assertIn("shoes match the pants or are darker", prompt)
        self.assertIn("For church: browns with browns and blacks with blacks", prompt)
        self.assertIn("The vibe: church (a dressy vibe)", prompt)
        self.assertIn("shirt 10 days, pants 2 days, shoes 0 days, jacket 4 days", prompt)
        self.assertIn("the vibe calls for a jacket: add a jacket", prompt)
        closet = json.loads(prompt.split("The closet (available items only; tags only):\n")[1].split("\n")[0])
        by_id = {item["id"]: item for item in closet}
        self.assertNotIn(self.laundry, by_id)  # laundry is left out
        self.assertEqual(by_id[self.shirt_old]["days_since_worn"], 1)
        self.assertFalse(by_id[self.shirt_old]["can_wear_today"])
        self.assertEqual(by_id[self.shirt_new]["days_since_worn"], 20)
        self.assertTrue(by_id[self.shirt_new]["can_wear_today"])
        self.assertIsNone(by_id[self.jacket]["days_since_worn"])
        self.assertEqual(by_id[self.shirt_new]["tags"]["pattern"], "plaid")
        self.assertNotIn("photo", by_id[self.shirt_new])
        yesterday = (TODAY - timedelta(days=1)).isoformat()
        self.assertIn("- %s: shirt %d, pants %d, shoes %d" % (yesterday, self.shirt_old, self.pants_a,
                                                             self.shoes_a), prompt)
        self.assertNotIn((TODAY - timedelta(days=20)).isoformat(), prompt)  # only the last 7 days
        self.assertIn("Full outfits worn in the last 14 days: (shirt %d, pants %d, shoes %d)." % (
            self.shirt_old, self.pants_a, self.shoes_a), prompt)

    def test_prompt_has_likes_dislikes_and_saved_rules(self):
        liked = picker.save_outfit(self.closet, "casual",
                                   {"shirt": self.shirt_new, "pants": self.pants_a, "shoes": self.shoes_b,
                                    "jacket": None}, "nice")
        with self.closet.lock, self.closet.conn:
            for data in ({"type": "like", "outfit_id": liked},
                         {"type": "dislike", "shirt": self.shirt_old, "pants": self.pants_b, "shoes": self.shoes_a}):
                self.closet.conn.execute("INSERT INTO feedback (created, data) VALUES (?, ?)",
                                         (db.now(), json.dumps(data)))
            for data in ({"type": "never_pair", "items": [self.shirt_old, self.shoes_b]},
                         {"type": "note", "text": "no white shoes with shorts"}):
                self.closet.conn.execute("INSERT INTO rules (created, data) VALUES (?, ?)",
                                         (db.now(), json.dumps(data)))
        self.steps(self.full())
        self.pick()
        prompt = self.prompts()[0]
        likes = prompt.split("Outfits the user liked")[1].split("Recent dislikes")[0]
        self.assertIn("shirt %d, pants %d, shoes %d" % (self.shirt_new, self.pants_a, self.shoes_b), likes)
        dislikes = prompt.split("Recent dislikes")[1].split("Saved rules")[0]
        self.assertIn("shirt %d, pants %d, shoes %d" % (self.shirt_old, self.pants_b, self.shoes_a), dislikes)
        self.assertIn("Never put items %d and %d together." % (self.shirt_old, self.shoes_b), prompt)
        self.assertIn("- no white shoes with shorts", prompt)

    def test_jacket_needed_on_a_cold_or_swinging_day(self):
        cold = dict(WEATHER, warmth=[2, 4], layer=True, notes=["Big swing (40-65°F): add a layer that comes off."])
        self.steps(self.full(), self.full(self.jacket))
        out = self.pick(weather=cold)
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("the weather needs a layer", prompts[0])
        self.assertIn("main pick (shirt %d, pants %d, shoes %d): the weather needs a layer" % (
            self.shirt_new, self.pants_b, self.shoes_a), prompts[1])
        self.assertEqual(out["outfit"]["jacket"], self.jacket)
        self.assertEqual(out["pieces"]["jacket"]["id"], self.jacket)

    def test_church_needs_a_jacket_unless_it_is_hot(self):
        self.steps(self.full(), self.full(self.jacket))
        out = self.pick(vibe="church")
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("the vibe calls for a jacket: add a jacket", prompts[1])
        self.assertEqual(out["outfit"]["jacket"], self.jacket)

    def test_church_on_a_hot_day_takes_no_jacket(self):
        hot = dict(WEATHER, warmth=[1, 2], notes=["Feels like 80°F: warmth 1-2."])
        self.steps(self.full())
        out = self.pick(vibe="church", weather=hot)
        prompt = self.prompts()[0]
        self.assertEqual(len(self.prompts()), 1)
        self.assertIn("today is too hot for one", prompt)
        self.assertIsNone(out["outfit"]["jacket"])

    def test_no_weather(self):
        self.steps(self.full())
        out = self.pick(weather={"available": False, "reason": "no location set", "notes": []})
        self.assertIn("no forecast today (no location set)", self.prompts()[0])
        self.assertIsNone(out["weather"])

    def test_bad_reply_shape_and_claude_failure(self):
        self.steps({"reply": "not json"}, {"reply": "still not json"})
        with self.assertRaises(picker.PickError) as caught:
            self.pick()
        self.assertIn("Claude could not pick an outfit", str(caught.exception))
        self.assertEqual(caught.exception.status, 502)

    def test_ids_as_strings_are_read(self):
        good = dict(self.good(), shirt=str(self.shirt_new))
        self.steps(reply(good, *self.alts()))
        self.assertEqual(self.pick()["outfit"]["shirt"], self.shirt_new)
        self.assertEqual(len(self.prompts()), 1)

    def test_closet_too_small(self):
        for item in self.closet.list_items(kind="shoes"):
            self.closet.update_item(item["id"], status="laundry")
        with self.assertRaises(picker.ClosetTooSmall):
            self.pick()
        self.assertEqual(self.prompts(), [])


class NewTagsTest(PickerBase):
    """F19's tags in the picker: fit, print_ok_for, flags, wrinkles_easily. The other tests use old items
    (no F19 tags), which keep working."""

    def set_tags(self, item_id, **changes):
        item = self.closet.get_item(item_id)
        self.closet.update_item(item_id, tags=dict(item["tags"], **changes))

    def closet_ids(self, prompt):
        closet = json.loads(prompt.split("The closet (available items only; tags only):\n")[1].split("\n")[0])
        return {item["id"]: item for item in closet}

    def test_bad_fit_is_skipped(self):
        pants_c = self.closet.add_item("pants", "p3.jpg", dict(tags("black"), fit="good"))["id"]
        self.set_tags(self.pants_b, fit="loose")
        loose = outfit(self.shirt_new, self.pants_b, self.shoes_a)
        fixed = [outfit(self.shirt_new, pants_c, shoes) for shoes in (self.shoes_a, self.shoes_b, self.shoes_c)]
        self.steps(reply(loose, loose), reply(*fixed))
        out = self.pick()
        prompts = self.prompts()
        self.assertNotIn(self.pants_b, self.closet_ids(prompts[0]))
        self.assertIn(pants_c, self.closet_ids(prompts[0]))
        self.assertIn("pants %d is left out: it does not fit well" % self.pants_b, prompts[1])
        self.assertEqual(out["outfit"]["pants"], pants_c)

    def test_bad_fit_kept_when_no_outfit_is_possible_without_it(self):
        # The navy pants were worn yesterday (pants wait 2 days): the loose khakis are the only pants today.
        self.set_tags(self.pants_b, fit="short")
        self.set_tags(self.jacket, fit="tight")  # no jacket is needed today: a badly fitting one is left out
        self.steps(self.full())
        out = self.pick()
        closet = self.closet_ids(self.prompts()[0])
        self.assertIn(self.pants_b, closet)
        self.assertNotIn(self.jacket, closet)
        self.assertEqual(out["outfit"]["pants"], self.pants_b)
        self.assertEqual(len(self.prompts()), 1)

    def test_print_not_ok_for_the_vibe(self):
        plain = self.closet.add_item("shirt", "s4.jpg", dict(tags("blue"), print="none", print_ok_for=[]))["id"]
        self.set_tags(self.shirt_new, print="words", print_text="I'd rather be fishing", print_ok_for=["casual"])
        church = [outfit(plain, self.pants_b, shoes, self.jacket) for shoes in (self.shoes_a, self.shoes_b, self.shoes_c)]
        joke = outfit(self.shirt_new, self.pants_b, self.shoes_a, self.jacket)
        self.steps(reply(joke, *church[1:]), reply(*church))
        out = self.pick(vibe="church")
        prompts = self.prompts()
        self.assertNotIn(self.shirt_new, self.closet_ids(prompts[0]))
        self.assertIn("shirt %d is left out: its print is not for this vibe" % self.shirt_new, prompts[1])
        self.assertEqual(out["outfit"]["shirt"], plain)
        for vibe in ("casual", "casual friday", "hanging out with friends"):  # ok, or a vibe it can't judge
            self.steps(self.full())
            self.pick(vibe=vibe)
            self.assertIn(self.shirt_new, self.closet_ids(self.prompts()[-1]), vibe)

    def test_bad_fit_put_back_when_no_outfit_works_without_it(self):
        pants_c = self.closet.add_item("pants", "p3.jpg", dict(tags("black"), fit="good"))["id"]
        self.set_tags(self.pants_b, fit="loose")
        broken = outfit(self.shirt_old, pants_c, self.shoes_a)  # the white shirt can't be worn today
        self.steps(reply(broken), reply(broken), reply(broken), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 4)
        self.assertNotIn(self.pants_b, self.closet_ids(prompts[2]))
        self.assertIn(self.pants_b, self.closet_ids(prompts[3]), "asked again with the loose pants in")
        self.assertEqual((out["outfit"]["pants"], out["tries"]), (self.pants_b, 4))

    def test_vibe_words_match_whole_words(self):
        self.set_tags(self.shirt_new, print="words", print_ok_for=["gym"])
        self.steps(self.full())
        self.pick(vibe="workout")  # names gym-like words but not "work": the print is fine for it
        self.assertIn(self.shirt_new, self.closet_ids(self.prompts()[-1]))
        item = dict(self.closet.get_item(self.shirt_new), tags={"print": "logo", "print_ok_for": ["work"]})
        self.assertFalse(picker.print_ok(item, "gym after school"))
        self.assertTrue(picker.print_ok(item, "work party"))
        self.assertTrue(picker.print_ok(item, "workout with friends"), "names no known vibe: Claude judges")

    def test_only_printed_shirts_for_the_vibe(self):
        self.set_tags(self.shirt_new, print="logo", print_ok_for=["casual", "gym"])
        self.set_tags(self.shirt_old, print="team", print_ok_for=["casual"])
        with self.assertRaises(picker.ClosetTooSmall) as caught:
            self.pick(vibe="date night")
        self.assertIn("no available shirt has a print that suits this vibe", str(caught.exception))
        self.assertEqual(self.prompts(), [])

    def test_damaged_shirt_stays_in_for_a_dressy_vibe(self):
        """F48: damage is only a marker: a damaged piece stays in the closet list for every vibe, and the
        prompt has no damage rule and does not show the damage to Claude."""
        self.set_tags(self.shirt_new, damage=["stain"])
        for vibe in ("church", "work", "date night", "dressy dinner", "job interview", "casual"):
            left = {i["id"]: i.get("status") for i in picker.leave_out(self.closet.list_items(), vibe, WEATHER)}
            self.assertEqual(left[self.shirt_new], "available", vibe)
            self.steps(self.full(jacket=self.jacket))
            out = self.pick(vibe=vibe)
            prompt = self.prompts()[-1]
            shirt = self.closet_ids(prompt)[self.shirt_new]
            self.assertNotIn("damage", shirt["tags"], vibe)
            self.assertNotIn('"damage"', prompt, vibe)  # no damage rule, no damage tag
            self.assertNotIn("its damage", prompt, vibe)
            self.assertEqual(out["outfit"]["shirt"], self.shirt_new, vibe)
        self.assertEqual(self.closet.get_item(self.shirt_new)["tags"]["damage"], ["stain"], "the tag is kept")

    def test_only_damaged_shirts_for_a_dressy_vibe(self):
        self.set_tags(self.shirt_new, damage=["stain"])
        self.set_tags(self.shirt_old, damage=["pilling"])
        self.steps(self.full(jacket=self.jacket))
        out = self.pick(vibe="work")
        self.assertEqual(out["outfit"]["shirt"], self.shirt_new, "damaged shirts are picked")
        for shirt in (self.shirt_new, self.shirt_old):
            self.set_tags(shirt, print="logo", print_ok_for=["casual"])
        with self.assertRaises(picker.ClosetTooSmall) as caught:
            self.pick(vibe="gym")
        self.assertEqual(str(caught.exception), "no available shirt has a print that suits this vibe")

    def test_custom_flags_and_care_flags_reach_the_prompt(self):
        self.set_tags(self.shirt_new, flags=["itchy", "only with boots"], wrinkles_easily=True,
                      needs_undershirt=True, material="linen")
        self.steps(self.full())
        self.pick()
        prompt = self.prompts()[0]
        shirt = self.closet_ids(prompt)[self.shirt_new]
        self.assertEqual(shirt["tags"]["flags"], ["itchy", "only with boots"])
        self.assertTrue(shirt["tags"]["wrinkles_easily"])
        self.assertIn('"flags" are the user\'s own notes on a piece', prompt)
        self.assertIn('"wrinkles_easily": true may need ironing or steaming, so say so in "why"', prompt)


class OutfitRouteTest(PickerBase):
    """POST /outfits on an in-process server."""

    def setUp(self):
        super().setUp()
        self.server = app.make_server(os.path.join(self.tmp.name, "data"), 0, quiet=True)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(self.server.closet.close)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.c = Client(self.server.server_address[1])
        weather = mock.patch.object(picker.weather, "get_weather", return_value=WEATHER)
        self.get_weather = weather.start()
        self.addCleanup(weather.stop)

    def test_post_outfits(self):
        self.steps(self.full())
        status, out = self.c.call("POST", "/outfits", {"vibe": "  date   night "})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["vibe"], "date night")
        self.assertEqual(out["outfit"]["shirt"], self.shirt_new)
        self.assertEqual(len(out["alternates"]), 2)
        self.assertIsInstance(out["id"], int)
        self.assertEqual(out["why"], "haven't worn the green plaid in 3 weeks")
        self.get_weather.assert_called_once_with(self.server.closet.data_dir, vibe="date night")
        self.assertIn("The vibe: date night (a dressy vibe)", self.prompts()[0])

    def test_post_outfits_errors(self):
        for body in ({}, {"vibe": ""}, {"vibe": 3}, {"vibe": "x" * 201}, {"vibe": "casual", "extra": 1}):
            status, out = self.c.call("POST", "/outfits", body)
            self.assertEqual(status, 400, body)
            self.assertIn("error", out)
        status, out = self.c.call("GET", "/outfits")
        self.assertEqual(status, 405)
        bad = outfit(self.shirt_old, self.pants_b, self.shoes_b)
        self.steps(reply(bad))
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual"})
        self.assertEqual(status, 422)
        self.assertIn("broke the outfit rules", out["error"])
        self.assertEqual(out["broken"][0]["rule"], "repeat_window")
        self.assertEqual(len(self.prompts()), 3)


class AlsoAsTest(PickerBase):
    """A piece that works both as a shirt and as a layer (the also_as tag), on an in-process server."""

    def setUp(self):
        super().setUp()
        self.server = app.make_server(os.path.join(self.tmp.name, "data"), 0, quiet=True)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(self.server.closet.close)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.c = Client(self.server.server_address[1])
        weather = mock.patch.object(picker.weather, "get_weather", return_value=WEATHER)
        weather.start()
        self.addCleanup(weather.stop)
        add = self.closet.add_item
        # An overshirt (a shirt also worn as a layer) and a light cardigan (a jacket also worn as the shirt).
        self.overshirt = add("shirt", "o1.jpg", dict(tags("olive", warmth=3, neutral=False), also_as="jacket"))["id"]
        self.cardigan = add("jacket", "c1.jpg", dict(tags("oatmeal", warmth=2), also_as="shirt"))["id"]

    def test_picked_and_saved_as_the_jacket_over_another_shirt(self):
        layered = self.good(jacket=self.overshirt)
        as_shirt = outfit(self.cardigan, self.pants_b, self.shoes_b, why="the cardigan on its own")
        self.steps(reply(layered, as_shirt, self.alts()[1]))
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual"})
        self.assertEqual(status, 200, out)
        self.assertEqual(len(self.prompts()), 1, "nothing was sent back")
        self.assertEqual((out["outfit"]["shirt"], out["outfit"]["jacket"]), (self.shirt_new, self.overshirt))
        self.assertEqual(out["pieces"]["jacket"]["id"], self.overshirt)
        self.assertEqual(out["alternates"][0]["outfit"]["shirt"], self.cardigan)
        self.assertEqual(picker.get_outfit(self.closet, out["id"])["outfit"]["jacket"], self.overshirt)
        prompt = self.prompts()[0]
        self.assertIn("or in the slot its \"also_as\" tag names; never one id in two slots", prompt)
        self.assertIn('"also_as": "jacket" on a shirt means it also works open as a layer', prompt)
        self.assertIn('"also_as": "jacket"', prompt.split("The closet (available items only; tags only):")[1])

        # Saved as worn: the overshirt as the jacket over another shirt, the cardigan as the shirt.
        status, wear = self.c.call("POST", "/wears", dict(out["outfit"]))
        self.assertEqual(status, 201, wear)
        self.assertEqual((wear["shirt"], wear["jacket"]), (self.shirt_new, self.overshirt))
        status, wear = self.c.call("POST", "/wears", {"shirt": self.cardigan, "pants": self.pants_b,
                                                      "shoes": self.shoes_b})
        self.assertEqual((status, wear.get("shirt")), (201, self.cardigan), wear)

    def test_refused_as_both_shirt_and_jacket(self):
        both = outfit(self.overshirt, self.pants_b, self.shoes_a, self.overshirt)
        self.steps(reply(both, *self.alts()), self.full())
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("item %d is both the shirt and the jacket: a piece fills one slot" % self.overshirt,
                      prompts[1])
        self.assertNotEqual(out["outfit"]["shirt"], out["outfit"]["jacket"])
        status, err = self.c.call("POST", "/wears", {"shirt": self.overshirt, "pants": self.pants_b,
                                                     "shoes": self.shoes_a, "jacket": self.overshirt})
        self.assertEqual(status, 400)
        self.assertIn("cannot be both the shirt and the jacket", err["error"])
        # A shirt without also_as is still no jacket.
        status, err = self.c.call("POST", "/wears", {"shirt": self.shirt_new, "pants": self.pants_b,
                                                     "shoes": self.shoes_a, "jacket": self.shirt_old})
        self.assertEqual(status, 400)
        self.assertIn("jacket: item %d is a shirt" % self.shirt_old, err["error"])

    def test_repeat_window_of_the_slot_it_was_worn_in(self):
        five_ago = (TODAY - timedelta(days=5)).isoformat()
        # The overshirt worn as the jacket 5 days ago: the jacket window (4 days) is over, so it may be the
        # shirt today, though a shirt's window is 10. The cardigan worn as the shirt: the shirt window holds.
        self.closet.add_wear(self.laundry, self.pants_a, self.shoes_c, jacket=self.overshirt, day=five_ago)
        self.closet.add_wear(self.cardigan, self.pants_a, self.shoes_b, day=five_ago)
        ctx = picker.Context(self.closet, "casual", WEATHER, TODAY)
        self.assertEqual(ctx.broken(outfit(self.overshirt, self.pants_b, self.shoes_a)), [])
        broken = ctx.broken(outfit(self.shirt_new, self.pants_b, self.shoes_a, self.cardigan))
        self.assertEqual([(b["rule"], b["kind"], b["item"]) for b in broken],
                         [("repeat_window", "jacket", self.cardigan)])
        self.assertIn("jacket %d was worn as a shirt 5 days ago; a piece worn as a shirt can't be worn again "
                      "within 10 days" % self.cardigan, broken[0]["message"])
        wear_today = {i["id"]: i["can_wear_today"] for i in picker.closet_json(
            ctx.closet_items, ctx.wears, ctx.settings, TODAY)}
        self.assertEqual((wear_today[self.overshirt], wear_today[self.cardigan]), (True, False))


class ProfileTest(PickerBase):
    """The profile setting: the prompt says who the user is, with their age worked out on the day of the pick."""

    def test_age_from_the_profile(self):
        self.closet.update_settings({"profile": {"born": "1998-03", "gender": "male"}})
        self.steps(self.full())
        picker.pick(self.closet, "casual", WEATHER, today=date(2026, 12, 13))
        prompt = self.prompts()[-1]
        self.assertIn("Who the user is: a 28-year-old man", prompt)
        self.assertIn("current menswear", prompt)
        self.assertIn("too old for him", prompt)

    def test_a_birthday_moves_the_age(self):
        def who(day, **settings):
            return picker.who_text(dict({"born": "1998-03", "gender": "male"}, **settings), day)
        # Born March 1998 (no day: the 1st counts).
        self.assertIn("27-year-old", who(date(2026, 2, 28)))
        self.assertIn("28-year-old", who(date(2026, 3, 1)))
        self.assertIn("29-year-old", who(date(2027, 3, 1)))
        # A full birth date: the day itself moves it.
        self.assertIn("28-year-old", who(date(2027, 3, 14), born="1998-03-15"))
        self.assertIn("29-year-old", who(date(2027, 3, 15), born="1998-03-15"))
        # A changed profile reaches the prompt.
        self.closet.update_settings({"profile": {"born": "1990-06", "gender": "male"}})
        self.steps(self.full())
        picker.pick(self.closet, "casual", WEATHER, today=date(2026, 12, 13))
        self.assertIn("Who the user is: a 36-year-old man", self.prompts()[-1])

    def test_no_profile_is_generic(self):
        self.assertEqual(picker.who_text({}, date(2026, 12, 13)), "a person. Pick current clothes: what people wear now, nothing dated.")

    def test_never_hard_coded(self):
        self.assertIn("Who the user is: {who}", picker.PROMPT)
        self.assertNotRegex(picker.PROMPT, r"\d+-year-old")
        self.assertEqual(db.age_on("1998-03", date(2030, 3, 1)), 32)
        self.assertIsNone(db.age_on("not a date", TODAY))


class StyleRulesTest(PickerBase):
    """The style rules in the prompt: the formality range per vibe, the new presets, and how pieces go together."""

    def prompt(self, vibe, today=date(2026, 12, 13)):
        return picker.build_prompt(vibe, self.closet.list_items(), [], {}, [], WEATHER, today=today)

    def test_new_vibes(self):
        for vibe in ("athletic", "semi-formal", "formal", "lounge", "laid-back", "smart casual", "work",
                     "night out", "outdoors"):
            self.assertIn(vibe, picker.VIBES)
        # F51: fourteen presets, casual ones first and dressy last, in the app's order
        self.assertEqual(picker.VIBES, ("casual", "laid-back", "lounge", "outdoors", "gym", "athletic", "school",
                                        "night out", "smart casual", "work", "date night", "semi-formal",
                                        "church", "formal"))
        self.assertEqual(set(picker.VIBES), set(picker.VIBE_FORMALITY))
        self.assertEqual(picker.read_vibe({"vibe": " semi-formal "}), "semi-formal")

    def test_formality_range_per_vibe_in_the_prompt(self):
        want = {"athletic": "1-2", "gym": "1-2", "casual": "1-6", "school": "3-6", "date night": "5-7",
                "semi-formal": "5-8", "church": "7-8", "formal": "9-10",
                "lounge": "1-3", "laid-back": "3-5", "smart casual": "5-7", "work": "5-7", "night out": "4-7",
                "outdoors": "2-5"}
        self.assertEqual(set(want), set(picker.VIBES))
        for vibe, span in want.items():
            self.assertIn("this vibe wants formality %s on the 1-10 scale" % span, self.prompt(vibe), vibe)

    def test_ranges_on_the_1_to_10_scale(self):
        # F47: every range is on 1-10, low <= high, and takes the old 1-5 value its vibe wanted, moved to x*2-1
        old = {"athletic": 1, "gym": 1, "school": 2, "date night": 3, "semi-formal": 3, "church": 4, "formal": 5}
        for vibe, (low, high) in picker.VIBE_FORMALITY.items():
            self.assertTrue(1 <= low <= high <= 10, vibe)
            if vibe in old:
                self.assertTrue(low <= db.old_formality(old[vibe]) <= high, vibe)
        for word, (low, high) in picker.FORMALITY_WORDS:
            self.assertTrue(1 <= low <= high <= 10, word)
        # the new anchors: a plain tee (4), a polo (5) and a casual button-up (6) are casual; a suit (9) is formal
        low, high = picker.formality_range("casual")
        self.assertTrue(low <= 4 and 6 <= high)
        self.assertEqual(picker.formality_range("formal"), (9, 10))

    def test_casual_takes_tees(self):
        # B7: The user's plain tees were tagged formality 1 on the old 1-5 scale, and stay 1 on the 1-10 scale
        # (x*2-1) until a Retag; casual must take them, as well as tees (3-4), polos (5) and casual
        # button-ups (6) tagged on the new scale. School stays without the old tees.
        old_tee = db.old_formality(1)
        for vibe in ("casual", "casual friday"):
            low, high = picker.formality_range(vibe)
            for formality in (old_tee, 3, 4, 5, 6):
                self.assertTrue(low <= formality <= high, (vibe, formality))
        self.assertEqual(picker.formality_range("casual"), (1, 6))
        self.assertIn("this vibe wants formality 1-6 on the 1-10 scale", self.prompt("casual"))
        self.assertEqual(picker.formality_range("school"), (3, 6))
        self.assertEqual(picker.formality_range("smart casual"), (5, 7))

    def test_own_words_formality(self):
        self.assertEqual(picker.formality_range("Semi-Formal dinner"), (5, 8))
        self.assertEqual(picker.formality_range("a formal wedding"), (9, 10))
        self.assertEqual(picker.formality_range("job interview"), (7, 8))
        self.assertEqual(picker.formality_range("morning workout"), (1, 2))
        self.assertEqual(picker.formality_range("work out"), (1, 2))
        self.assertEqual(picker.formality_range("work"), (5, 7))
        # F51: the new presets' words in the user's own vibe
        self.assertEqual(picker.formality_range("Night out with friends"), (4, 7))
        self.assertEqual(picker.formality_range("laid back saturday"), (3, 5))
        self.assertEqual(picker.formality_range("yard work"), (2, 5))
        self.assertEqual(picker.formality_range("outdoors"), (2, 5))
        self.assertEqual(picker.formality_range("lounge at home"), (1, 3))
        self.assertIsNone(picker.formality_range("run errands"))
        self.assertIsNone(picker.formality_range("picnic"))
        self.assertIn("judge the formality on the 1-10 scale (1 gym wear,", self.prompt("picnic"))
        self.assertIn("10 black tie", self.prompt("picnic"))
        self.assertNotIn("this vibe wants formality", self.prompt("picnic"))

    def test_how_pieces_go_together(self):
        prompt = self.prompt("casual")
        self.assertIn("within two steps of the others on the 1-10", prompt)
        self.assertIn("not baggy on baggy", prompt)
        self.assertIn('"streetwear"', prompt)
        self.assertIn("No hoodie or joggers with dress shoes", prompt)
        self.assertIn("The shoes set the outfit's level", prompt)
        self.assertIn("The belt matches the shoes", prompt)
        self.assertIn("Materials that suit each other and the season", prompt)
        for tag in ("main_color", "pattern", "material", "formality", "cut", "style", "fit", "sleeves",
                    "collar", "seasons", "vibes", "flags"):
            self.assertIn('"%s"' % tag, prompt.split("Use every tag:")[1].split("\n")[0], tag)
        self.assertIn("naming the details you used", prompt)

    def test_season_in_the_prompt(self):
        self.assertIn("Season: winter.", self.prompt("casual", date(2026, 12, 13)))
        self.assertIn("Season: summer.", self.prompt("casual", date(2026, 7, 4)))
        self.assertIn("Season: fall.", self.prompt("casual", date(2026, 10, 1)))
        self.assertIn("Season: spring.", self.prompt("casual", date(2026, 4, 1)))


class ChosenTest(OutfitRouteTest):
    """POST /outfits {"with": [...]}: an outfit built around the user's chosen pieces."""

    test_post_outfits = test_post_outfits_errors = None  # run once, in OutfitRouteTest

    def setUp(self):
        super().setUp()
        self.pants_c = self.closet.add_item("pants", "p3.jpg", tags("grey"))["id"]

    def closet_entry(self, prompt, item_id):
        closet = json.loads(prompt.split("The closet (available items only; tags only):\n")[1].split("\n")[0])
        return next(i for i in closet if i["id"] == item_id)

    def test_kept_shirt_inside_its_window_with_a_bad_fit_and_a_print_off_the_vibe(self):
        # The white shirt was worn yesterday (10-day window), fits tight and has a print for the gym only.
        self.closet.update_item(self.shirt_old, tags=dict(tags("white"), fit="tight", print="graphic",
                                                          print_ok_for=["gym"]))
        s = self.shirt_old
        self.steps(reply(outfit(s, self.pants_b, self.shoes_b, why="built around the white tee"),
                         outfit(s, self.pants_b, self.shoes_c, why="alt 1"),
                         outfit(s, self.pants_b, self.shoes_a, self.jacket, why="alt 2")))
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual", "with": [s]})
        self.assertEqual(status, 200, out)
        self.assertEqual(len(self.prompts()), 1)
        self.assertEqual(out["with"], [s])
        self.assertEqual(out["outfit"]["shirt"], s)
        self.assertEqual([a["outfit"]["shirt"] for a in out["alternates"]], [s, s])
        self.assertEqual(out["pieces"]["shirt"]["id"], s)
        prompt = self.prompts()[0]
        self.assertIn("Build around the user's chosen pieces: The user chose shirt %d to wear." % s, prompt)
        self.assertEqual(self.closet_entry(prompt, s)["can_wear_today"], True)
        self.assertEqual(self.closet_entry(prompt, s)["chosen"], True)
        self.assertNotIn("chosen", self.closet_entry(prompt, self.shirt_new))
        self.assertEqual(picker.get_outfit(self.closet, out["id"])["with"], [s])
        # Without "with", the same shirt is left out and nothing says chosen.
        self.steps(self.full())
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual"})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["with"], [])
        self.assertNotIn("Build around the user's chosen pieces", self.prompts()[-1])
        self.assertNotIn("with", picker.get_outfit(self.closet, out["id"]))

    def test_kept_jacket_forces_a_jacket(self):
        self.steps(self.full(), self.full(self.jacket))  # first without a jacket: sent back
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual", "with": [self.jacket]})
        self.assertEqual(status, 200, out)
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("Jacket: The user chose jacket %d: it is the jacket in every outfit." % self.jacket, prompts[0])
        self.assertIn("main pick (shirt %d, pants %d, shoes %d): The user chose jacket %d to build the outfit around: "
                      "it must be in the outfit" % (self.shirt_new, self.pants_b, self.shoes_a, self.jacket),
                      prompts[1])
        self.assertEqual(out["outfit"]["jacket"], self.jacket)
        self.assertEqual([a["outfit"]["jacket"] for a in out["alternates"]], [self.jacket, self.jacket])

    def test_a_pick_that_drops_a_chosen_piece_is_sent_back(self):
        # The main pick keeps the black shoes; one alternate drops them; then all keep them.
        keep = outfit(self.shirt_new, self.pants_b, self.shoes_b, why="main")
        drop = outfit(self.shirt_new, self.pants_b, self.shoes_c, why="dropped")
        fixed = [outfit(self.shirt_new, self.pants_b, self.shoes_b, self.jacket, why="alt 1"),
                 outfit(self.shirt_new, self.pants_c, self.shoes_b, why="alt 2")]
        self.steps(reply(keep, drop, drop), reply(keep, *fixed))
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual", "with": [self.shoes_b]})
        self.assertEqual(status, 200, out)
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("alternate 1 (shirt %d, pants %d, shoes %d): The user chose shoes %d to build the outfit around"
                      % (self.shirt_new, self.pants_b, self.shoes_c, self.shoes_b), prompts[1])
        self.assertEqual({o["outfit"]["shoes"] for o in [out] + out["alternates"]}, {self.shoes_b})
        # Picks that never keep it: no outfit (422), the rule named.
        self.steps(reply(drop), reply(drop), reply(drop))
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual", "with": [self.shoes_b]})
        self.assertEqual(status, 422, out)
        self.assertEqual({b["rule"] for b in out["broken"]}, {"chosen_piece"})

    def test_bad_with_is_a_400(self):
        retired = self.closet.add_item("shirt", "s9.jpg", tags("blue"))["id"]
        self.closet.update_item(retired, status="retired")
        no_kind = self.closet.add_item(db.UNKNOWN_KIND, "u1.jpg")["id"]
        for chosen, words in (([9999], "there is no item 9999"), ([retired], "is retired"),
                              ([no_kind], "has no kind yet"),
                              ([self.laundry], "is in the laundry"),
                              ([self.shirt_old, self.shirt_new], "both a shirt; choose at most one per kind"),
                              ([self.jacket, self.jacket], "names an item twice"),
                              ("3", "must be a list of item ids"), ([True], "must be a list of item ids"),
                              (["3"], "must be a list of item ids")):
            status, out = self.c.call("POST", "/outfits", {"vibe": "casual", "with": chosen})
            self.assertEqual(status, 400, chosen)
            self.assertIn(words, out["error"], chosen)
        self.assertEqual(self.prompts(), [])  # Claude is not run

    def test_feedback_fresh_pick_keeps_the_chosen_pieces(self):
        self.steps(reply(self.good(self.jacket), *self.alts(self.jacket)))
        status, shown = self.c.call("POST", "/outfits", {"vibe": "casual", "with": [self.jacket]})
        self.assertEqual(status, 200, shown)
        os.remove(self.runlog)
        fresh = [outfit(self.shirt_new, self.pants_b, self.shoes_c, self.jacket, why="fresh main"),
                 outfit(self.shirt_new, self.pants_b, self.shoes_b, self.jacket, why="alt 1"),
                 outfit(self.shirt_new, self.pants_c, self.shoes_a, self.jacket, why="alt 2")]
        no_jacket = [dict(o, jacket=None) for o in fresh]
        self.steps(reply(*no_jacket), reply(*fresh))
        status, out = self.c.call("POST", "/outfits/%d/dislike" % shown["id"])
        self.assertEqual(status, 200, out)
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("The user chose jacket %d to wear." % self.jacket, prompts[0])
        self.assertIn("The user chose jacket %d to build the outfit around" % self.jacket, prompts[1])
        self.assertEqual(out["outfit"]["with"], [self.jacket])
        self.assertEqual(out["outfit"]["outfit"]["jacket"], self.jacket)
        self.assertEqual(picker.get_outfit(self.closet, out["outfit"]["id"])["with"], [self.jacket])


class SweatshirtTest(PickerBase):
    """B9: a sweatshirt or hoodie is a layer (a jacket), always over a separate shirt."""

    def setUp(self):
        super().setUp()
        # As F39 left one moved on open: kind jacket, but Claude's tags still say "shirt".
        self.sweat = self.closet.add_item("jacket", "sw.jpg", dict(tags("black", warmth=3), kind="shirt",
                                                                    subkind="sweatshirt"))["id"]

    def entry(self, prompt, item_id):
        closet = json.loads(prompt.split("The closet (available items only; tags only):\n")[1].split("\n")[0])
        return next(i for i in closet if i["id"] == item_id)

    def test_sweatshirt_goes_over_a_shirt(self):
        alone = outfit(self.sweat, self.pants_b, self.shoes_a)  # the sweatshirt as the only top
        over = outfit(self.shirt_new, self.pants_b, self.shoes_a, self.sweat, why="tee under the sweatshirt")
        self.steps(reply(alone, *self.alts()), reply(over, *self.alts()))
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("shirt: item %d is a jacket, not a shirt" % self.sweat, prompts[1])
        self.assertEqual((out["outfit"]["jacket"], out["outfit"]["shirt"]), (self.sweat, self.shirt_new))
        entry = self.entry(prompts[0], self.sweat)
        self.assertEqual(entry["kind"], "jacket")
        self.assertNotIn("kind", entry["tags"], "no tag saying shirt beside the jacket kind")
        self.assertIn('A "sweatshirt" or "hoodie" (its "subkind") is a layer', prompts[0])
        self.assertIn("always over a separate shirt", prompts[0])


class VarietyTest(PickerBase):
    """F50: the main pick and its alternates are three different looks: never the same shoes twice, and
    the shirts not all one subkind, when the closet has the pieces for it."""

    def setUp(self):
        super().setUp()
        add = self.closet.add_item
        self.oxford_a, self.oxford_b, self.oxford_c = (
            add("shirt", "o%d.jpg" % n, dict(tags(c), subkind="button-down", formality=6))["id"]
            for n, c in enumerate(("blue", "white", "pink")))
        self.tee = add("shirt", "t1.jpg", dict(tags("black"), subkind="t-shirt"))["id"]

    def three_oxfords(self):
        return [outfit(self.oxford_a, self.pants_b, self.shoes_a, why="dressed up"),
                outfit(self.oxford_b, self.pants_b, self.shoes_b, why="everyday"),
                outfit(self.oxford_c, self.pants_b, self.shoes_c, why="relaxed")]

    def varied(self):
        return [outfit(self.oxford_a, self.pants_b, self.shoes_a, why="dressed up"),
                outfit(self.oxford_b, self.pants_b, self.shoes_b, why="everyday"),
                outfit(self.tee, self.pants_b, self.shoes_c, why="relaxed")]

    def test_varied_pick_passes(self):
        self.steps(reply(*self.varied()))
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 1)
        self.assertIn("Three directions: make the main pick and the 2 alternates three clearly different looks",
                      prompts[0])
        self.assertIn("one dressed up (dress shoes", prompts[0])
        self.assertIn("no two outfits with the same shoes", prompts[0])
        self.assertEqual([out["why"]] + [a["why"] for a in out["alternates"]], ["dressed up", "everyday", "relaxed"])

    def test_same_shoes_in_all_three_is_sent_back(self):
        same = [dict(o, shoes=self.shoes_b) for o in self.varied()]
        self.steps(reply(*same), reply(*self.varied()))
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("- the 3 outfits together: shoes %d is in more than one outfit: give each outfit its own "
                      "shoes (the closet has 3 pairs that suit the vibe)" % self.shoes_b, prompts[1])
        self.assertEqual([o["outfit"]["shoes"] for o in [out] + out["alternates"]],
                         [self.shoes_a, self.shoes_b, self.shoes_c])

    def test_two_outfits_with_the_same_shoes_are_sent_back(self):
        twice = self.varied()
        twice[2] = dict(twice[2], shoes=self.shoes_a)
        self.steps(reply(*twice), reply(*self.varied()))
        self.pick()
        self.assertIn("shoes %d is in more than one outfit" % self.shoes_a, self.prompts()[1])

    def test_three_button_downs_are_sent_back(self):
        self.steps(reply(*self.three_oxfords()), reply(*self.varied()))
        out = self.pick()
        prompts = self.prompts()
        self.assertEqual(len(prompts), 2)
        self.assertIn("broke the server's hard rules", prompts[1])
        self.assertIn("- the 3 outfits together: all 3 shirts are a button-down: make at least one a "
                      "different kind of shirt (the closet has t-shirt that suit the vibe)", prompts[1])
        self.assertEqual(out["alternates"][1]["outfit"]["shirt"], self.tee)

    def test_three_button_downs_pass_when_no_other_shirt_is_in_range(self):
        self.closet.update_item(self.tee, status="laundry")
        self.steps(reply(*self.three_oxfords()))
        self.pick()
        self.assertEqual(len(self.prompts()), 1)
        # A tee the vibe's formality leaves out does not count either.
        self.closet.update_item(self.tee, status="available")
        self.assertEqual(picker.variety_broken([picker.read_outfit(o)[0] for o in self.three_oxfords()],
                                               self.closet.list_items(), "semi-formal"), [])
        self.assertEqual(len(picker.variety_broken([picker.read_outfit(o)[0] for o in self.three_oxfords()],
                                                   self.closet.list_items(), "casual")), 1)

    def test_same_shoes_pass_when_the_closet_has_one_pair_or_ian_chose_them(self):
        same = [picker.read_outfit(dict(o, shoes=self.shoes_b))[0] for o in self.varied()]
        items = self.closet.list_items()
        one_pair = [i for i in items if i["kind"] != "shoes" or i["id"] == self.shoes_b]
        self.assertEqual(picker.variety_broken(same, one_pair, "casual"), [])
        self.assertEqual(picker.variety_broken(same, items, "casual", chosen=[self.shoes_b]), [])
        self.assertEqual([b["kind"] for b in picker.variety_broken(same, items, "casual")], ["shoes"])

    def test_still_not_varied_after_the_retries_shows_the_most_varied_set(self):
        same = [dict(o, shoes=self.shoes_b) for o in self.varied()]
        fresh = outfit(self.shirt_new, self.pants_b, self.shoes_c, why="other shoes")
        self.steps(reply(*same), reply(*same), reply(same[0], same[1], fresh))
        out = self.pick()
        self.assertEqual(len(self.prompts()), 3)
        # same[0] is the first valid main pick; same[1] shares its shoes, so the others come first.
        self.assertEqual(out["why"], "dressed up")
        self.assertEqual([a["outfit"]["shoes"] for a in out["alternates"]], [self.shoes_c, self.shoes_b])


if __name__ == "__main__":
    unittest.main()
