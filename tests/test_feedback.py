"""Outfit feedback and the rules screen (server/outfit_buddy/feedback.py) with tests/fake_claude.py as claude."""

import json
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import app, db, feedback, picker  # noqa: E402
from tests.test_picker import TODAY, WEATHER, PickerBase, outfit, reply, tags  # noqa: E402
from tests.test_server import Client  # noqa: E402


class FeedbackBase(PickerBase):
    """test_picker's closet plus a never-worn shirt and pants, an in-process server, and one shown
    outfit (green plaid shirt, khaki pants, brown shoes, grey jacket) to give feedback on."""

    def setUp(self):
        super().setUp()
        add = self.closet.add_item
        self.shirt_c = add("shirt", "s4.jpg", tags("blue"))["id"]
        self.pants_c = add("pants", "p3.jpg", tags("grey"))["id"]
        self.shoes_d = add("shoes", "f4.jpg", tags("white"))["id"]  # so fresh() can give 3 different shoes (F50)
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
        self.shown = {"shirt": self.shirt_new, "pants": self.pants_b, "shoes": self.shoes_a, "jacket": self.jacket}
        self.oid = picker.save_outfit(self.closet, "casual", self.shown, "why not")

    def steps(self, *steps):
        """New fake claude replies, counted from the next run (the run log starts over)."""
        if os.path.exists(self.runlog):
            os.remove(self.runlog)
        super().steps(*steps)

    def fresh(self):
        """A pick reply of three valid outfits that differ from the shown one."""
        s, p = self.shirt_c, self.pants_c
        return reply(outfit(s, p, self.shoes_b, why="fresh main"),
                     outfit(s, p, self.shoes_c, why="alt 1"), outfit(s, self.pants_b, self.shoes_d, why="alt 2"))

    def post(self, path, body=None):
        return self.c.call("POST", "/outfits/%d/%s" % (self.oid, path), body)

    def feedback_rows(self):
        with self.closet.lock:
            return [json.loads(r["data"]) for r in self.closet.conn.execute("SELECT data FROM feedback ORDER BY id")]

    def rules(self):
        status, out = self.c.call("GET", "/rules")
        self.assertEqual(status, 200)
        return out

    def status_of(self, item_id):
        return self.closet.get_item(item_id)["status"]


class LikeDislikeTest(FeedbackBase):
    def test_like_saves_a_favorite_and_gives_a_fresh_outfit(self):
        self.steps(self.fresh())
        status, out = self.post("like")
        self.assertEqual(status, 200, out)
        self.assertEqual(out["type"], "like")
        self.assertEqual(out["outfit_id"], self.oid)
        self.assertEqual(out["outfit"]["why"], "fresh main")
        self.assertNotEqual(out["outfit"]["outfit"], self.shown)
        self.assertEqual(self.feedback_rows(), [dict(self.shown, belt=None, watch=None, type="like",
                                                     outfit_id=self.oid)])
        prompt = self.prompts()[0]
        likes = prompt.split("Outfits the user liked")[1].split("Recent dislikes")[0]
        self.assertIn("shirt %d, pants %d, shoes %d, jacket %d" % (self.shirt_new, self.pants_b, self.shoes_a,
                                                                   self.jacket), likes)
        self.assertIn("The user just gave feedback on this outfit, so don't pick it again", prompt)

    def test_fresh_outfit_is_never_the_one_just_rated(self):
        same = outfit(**dict(self.shown, why="the same again"))
        self.steps(reply(same, *self.alts()), self.fresh())
        status, out = self.post("like")
        self.assertEqual(status, 200, out)
        self.assertEqual(len(self.prompts()), 2)
        self.assertIn("this is the outfit the user just gave feedback on", self.prompts()[1])
        self.assertEqual(out["outfit"]["why"], "fresh main")

    def test_dislike_is_taste_only_and_a_repeated_pairing_weighs_less(self):
        self.steps(self.fresh())
        status, out = self.post("dislike")
        self.assertEqual(status, 200, out)
        self.assertEqual(out["type"], "dislike")
        self.assertEqual(self.status_of(self.shirt_new), "available")  # nothing retired
        self.assertEqual(self.rules(), [])  # no rule saved
        pair = sorted([self.shirt_new, self.pants_b])
        weights = {tuple(p["items"]): p for p in out["pairings"]}
        self.assertEqual(weights[tuple(pair)]["dislikes"], 1)
        self.assertEqual(weights[tuple(pair)]["weight"], 0.5)
        self.assertNotIn("disliked 2 times", self.prompts()[0])
        dislikes = self.prompts()[0].split("Recent dislikes")[1].split("Saved rules")[0]
        self.assertIn("shirt %d, pants %d, shoes %d" % (self.shirt_new, self.pants_b, self.shoes_a), dislikes)

        # The same shirt and pants again, with other shoes: that pairing now weighs a quarter.
        other = picker.save_outfit(self.closet, "casual", {"shirt": self.shirt_new, "pants": self.pants_b,
                                                           "shoes": self.shoes_c, "jacket": None}, "")
        status, out = self.c.call("POST", "/outfits/%d/dislike" % other)
        self.assertEqual(status, 200, out)
        weights = {tuple(p["items"]): p for p in out["pairings"]}
        self.assertEqual(weights[tuple(pair)], {"items": pair, "dislikes": 2, "weight": 0.25})
        self.assertEqual(weights[tuple(sorted([self.shirt_new, self.shoes_c]))]["dislikes"], 1)
        self.assertIn("- items %d and %d together: disliked 2 times (weight 0.25; avoid this pairing most)"
                      % tuple(pair), self.prompts()[1])

        _, _, pairs = feedback.taste(self.closet, TODAY)
        self.assertEqual(pairs, {tuple(pair): 2})
        ctx = picker.Context(self.closet, "casual", WEATHER, TODAY)
        plain = {"shirt": self.shirt_new, "pants": self.pants_c, "shoes": self.shoes_b, "jacket": None}
        disliked = dict(plain, pants=self.pants_b)
        self.assertLess(ctx.freshness(disliked) - ctx.freshness(plain), -50)

    def test_like_and_dislike_take_no_fields_and_need_a_real_outfit(self):
        status, out = self.post("like", {"x": 1})
        self.assertEqual(status, 400)
        status, out = self.c.call("POST", "/outfits/999/dislike")
        self.assertEqual(status, 404)
        status, out = self.c.call("GET", "/outfits/%d/like" % self.oid)
        self.assertEqual(status, 405)

    def test_favorites_lists_liked_outfits_newest_first(self):
        status, out = self.c.call("GET", "/favorites")
        self.assertEqual((status, out), (200, []))
        self.steps(self.fresh())
        status, out = self.post("like")
        self.assertEqual(status, 200, out)
        status, favs = self.c.call("GET", "/favorites")
        self.assertEqual(status, 200, favs)
        self.assertEqual(len(favs), 1)
        fav = favs[0]
        self.assertEqual(fav["outfit_id"], self.oid)
        self.assertEqual(fav["vibe"], "casual")
        self.assertEqual(fav["why"], "why not")
        self.assertEqual(fav["ids"], dict(self.shown, belt=None, watch=None))  # no belt or watch: null
        self.assertRegex(fav["liked"], r"^\d{4}-\d{2}-\d{2}$")

        # A disliked outfit is not a favorite; a second like comes first; liking again doesn't repeat it.
        other_ids = {"shirt": self.shirt_c, "pants": self.pants_c, "shoes": self.shoes_b, "jacket": None}
        other = picker.save_outfit(self.closet, "church", other_ids, "for church")
        disliked = picker.save_outfit(self.closet, "casual", dict(other_ids, shoes=self.shoes_c), "nope")
        feedback.add_feedback(self.closet, {"type": "dislike", "outfit_id": disliked})
        feedback.add_feedback(self.closet, dict(other_ids, type="like", outfit_id=other))
        feedback.add_feedback(self.closet, dict(self.shown, type="like", outfit_id=self.oid))
        feedback.add_feedback(self.closet, dict(other_ids, type="like", outfit_id=other))
        status, favs = self.c.call("GET", "/favorites")
        self.assertEqual(status, 200, favs)
        self.assertEqual([f["outfit_id"] for f in favs], [other, self.oid])
        self.assertEqual(favs[0]["vibe"], "church")
        self.assertEqual(favs[0]["ids"], dict(other_ids, belt=None, watch=None))

        status, _ = self.c.call("POST", "/favorites")
        self.assertEqual(status, 405)

    def test_favorites_carry_belt_and_watch_and_old_likes_still_load(self):
        belt = self.closet.add_item("belt", "b1.jpg", tags("brown"))["id"]
        watch = self.closet.add_item("watch", "w1.jpg", tags("silver"))["id"]
        dressed = dict(self.shown, belt=belt, watch=watch)
        dressed_id = picker.save_outfit(self.closet, "casual", dressed, "with a belt")
        # A like saved before belts and watches: its row and its saved outfit name neither.
        old_ids = {"shirt": self.shirt_c, "pants": self.pants_c, "shoes": self.shoes_b, "jacket": None}
        old = picker.save_outfit(self.closet, "church", old_ids, "old one")
        feedback.add_feedback(self.closet, dict(old_ids, type="like", outfit_id=old))

        self.steps(self.fresh())
        status, out = self.c.call("POST", "/outfits/%d/like" % dressed_id)
        self.assertEqual(status, 200, out)
        self.assertEqual(self.feedback_rows()[-1], dict(dressed, type="like", outfit_id=dressed_id))
        status, favs = self.c.call("GET", "/favorites")
        self.assertEqual(status, 200, favs)
        self.assertEqual([f["outfit_id"] for f in favs], [dressed_id, old])
        self.assertEqual(favs[0]["ids"], dressed)
        self.assertEqual(favs[1]["ids"], dict(old_ids, belt=None, watch=None))
        self.assertEqual(favs[1]["why"], "old one")

        # The saved outfit gone: the like row's own pieces, belt and watch too.
        with self.closet.lock:
            self.closet.conn.execute("DELETE FROM outfits WHERE id = ?", (dressed_id,))
            self.closet.conn.commit()
        status, favs = self.c.call("GET", "/favorites")
        self.assertEqual(favs[0]["ids"], dressed)
        self.assertEqual(favs[0]["vibe"], "")

    def test_delete_favorite_takes_it_off_until_liked_again(self):
        self.steps(self.fresh())
        status, out = self.post("like")
        self.assertEqual(status, 200, out)
        likes, _, _ = feedback.taste(self.closet, TODAY)
        self.assertEqual(likes, [dict(self.shown, belt=None, watch=None)])  # a saved outfit has every kind

        status, out = self.c.call("DELETE", "/favorites/%d" % self.oid)
        self.assertEqual((status, out), (200, {"deleted": self.oid}))
        self.assertEqual(self.feedback_rows()[-1], {"type": "unlike", "outfit_id": self.oid})
        status, favs = self.c.call("GET", "/favorites")
        self.assertEqual((status, favs), (200, []))
        likes, _, _ = feedback.taste(self.closet, TODAY)
        self.assertEqual(likes, [])  # the picker's "The user likes these" drops it too

        # Not a favorite any more (or never was): 404, nothing saved.
        rows = len(self.feedback_rows())
        status, _ = self.c.call("DELETE", "/favorites/%d" % self.oid)
        self.assertEqual(status, 404)
        status, _ = self.c.call("DELETE", "/favorites/999")
        self.assertEqual(status, 404)
        self.assertEqual(len(self.feedback_rows()), rows)

        # Liking it again puts it back.
        self.steps(self.fresh())
        status, out = self.post("like")
        self.assertEqual(status, 200, out)
        status, favs = self.c.call("GET", "/favorites")
        self.assertEqual([f["outfit_id"] for f in favs], [self.oid])
        likes, _, _ = feedback.taste(self.closet, TODAY)
        self.assertEqual(likes, [dict(self.shown, belt=None, watch=None)])

        status, _ = self.c.call("DELETE", "/favorites/%d" % self.oid, {"x": 1})
        self.assertEqual(status, 400)

    def test_feedback_is_saved_even_when_no_fresh_outfit_can_be_picked(self):
        self.steps({"exit": 1, "stderr": "boom"})
        status, out = self.post("like")
        self.assertEqual(status, 200, out)
        self.assertIsNone(out["outfit"])
        self.assertEqual(out["outfit_error"]["status"], 502)
        self.assertEqual(len(self.feedback_rows()), 1)


class DoesntWorkTest(FeedbackBase):
    def test_fit_and_damaged_retire_and_can_be_undone(self):
        for reason in ("fit", "damaged"):
            with self.subTest(reason=reason):
                self.steps(self.fresh())
                status, out = self.post("doesnt-work", {"pieces": ["shoes"], "reason": reason})
                self.assertEqual(status, 200, out)
                self.assertEqual(self.status_of(self.shoes_a), "retired")
                change = out["applied"][0]
                self.assertEqual(change["item"]["status"], "retired")
                self.assertEqual(change["undo"], {"method": "PATCH", "path": "/items/%d" % self.shoes_a,
                                                  "body": {"status": "available"}})
                closet_json = self.prompts()[-1].split("The closet")[1]
                self.assertIn('"id": %d,' % self.shoes_b, closet_json)
                self.assertNotIn('"id": %d,' % self.shoes_a, closet_json)
                self.assertNotEqual(out["outfit"]["outfit"]["shoes"], self.shoes_a)
                status, item = self.c.call(change["undo"]["method"], change["undo"]["path"], change["undo"]["body"])
                self.assertEqual((status, item["status"]), (200, "available"))

    def test_stained_and_lent_make_unavailable(self):
        for reason in ("stained", "lent"):
            with self.subTest(reason=reason):
                self.steps(self.fresh())
                status, out = self.post("doesnt-work", {"pieces": ["jacket", "shoes"], "reason": reason})
                self.assertEqual(status, 200, out)
                self.assertEqual(self.status_of(self.jacket), "unavailable")
                self.assertEqual(self.status_of(self.shoes_a), "unavailable")
                self.assertEqual(len(out["applied"]), 2)
                fresh = out["outfit"]["outfit"]
                self.assertNotIn(self.jacket, fresh.values())
                self.assertNotIn(self.shoes_a, fresh.values())
                self.closet.update_item(self.jacket, status="available")
                self.closet.update_item(self.shoes_a, status="available")

    def test_clash_saves_a_never_pair_rule_the_new_outfit_keeps(self):
        for reason in ("colors-clash", "patterns-clash"):
            with self.subTest(reason=reason):
                # Claude's first pick puts the clashing pair together again: it is sent back.
                clash = outfit(self.shirt_c, self.pants_c, self.shoes_a, self.jacket)
                self.steps(reply(clash, *self.alts()), self.fresh())
                before = len(self.prompts())
                status, out = self.post("doesnt-work", {"pieces": ["shoes", "jacket"], "reason": reason})
                self.assertEqual(status, 200, out)
                rule = out["applied"][0]["rule"]
                self.assertEqual((rule["type"], rule["items"], rule["reason"]),
                                 ("never_pair", sorted([self.shoes_a, self.jacket]), reason))
                prompts = self.prompts()[before:]
                self.assertEqual(len(prompts), 2)
                self.assertIn("Never put items %d and %d together." % tuple(sorted([self.shoes_a, self.jacket])),
                              prompts[0])
                self.assertIn("saved as never put together", prompts[1])
                fresh = out["outfit"]["outfit"]
                self.assertFalse(self.shoes_a in fresh.values() and self.jacket in fresh.values())
                self.assertEqual(self.status_of(self.shoes_a), "available")
                for r in self.rules():
                    self.c.call("DELETE", "/rules/%d" % r["id"])

    def test_doesnt_work_may_name_the_belt_and_watch(self):
        belt = self.closet.add_item("belt", "b1.jpg", tags("brown"))["id"]
        watch = self.closet.add_item("watch", "w1.jpg", tags("silver"))["id"]
        self.oid = picker.save_outfit(self.closet, "casual", dict(self.shown, belt=belt, watch=watch), "belted")
        self.steps(self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["belt", "shoes"], "reason": "colors-clash"})
        self.assertEqual(status, 200, out)
        self.assertEqual([r["items"] for r in self.rules()], [sorted([belt, self.shoes_a])])
        self.assertEqual(self.feedback_rows()[-1]["belt"], belt)
        self.steps(self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["watch", "belt"], "reason": "too-cold"})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["proposed"], [])
        self.assertIn("watch %d: watches don't count toward warmth" % watch, out["skipped"])
        self.assertIn("belt %d: belts don't count toward warmth" % belt, out["skipped"])
        self.steps(self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["watch"], "reason": "stained"})
        self.assertEqual(status, 200, out)
        self.assertEqual(self.status_of(watch), "unavailable")
        # An outfit with no belt: naming one is a 400, like a missing jacket.
        no_belt = picker.save_outfit(self.closet, "casual", self.shown, "")
        status, _ = self.c.call("POST", "/outfits/%d/doesnt-work" % no_belt, {"pieces": ["belt"], "reason": "fit"})
        self.assertEqual(status, 400)

    def test_one_clashing_piece_pairs_with_each_other_piece(self):
        self.steps(self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["shoes"], "reason": "colors-clash"})
        self.assertEqual(status, 200, out)
        pairs = sorted(r["items"] for r in self.rules())
        self.assertEqual(pairs, sorted(sorted([self.shoes_a, other]) for other in
                                       (self.shirt_new, self.pants_b, self.jacket)))
        # The same clash again saves nothing new.
        status, out = self.post("doesnt-work", {"pieces": ["shoes"], "reason": "colors-clash"})
        self.assertTrue(all(change["rule"].get("already") for change in out["applied"]))
        self.assertEqual(len(self.rules()), 3)

    def test_tag_reasons_propose_a_one_step_change_to_confirm(self):
        cases = (("too-dressy", "shirt", "formality", 3, 4), ("too-casual", "shirt", "formality", 3, 2),
                 ("too-warm", "pants", "warmth", 2, 3), ("too-cold", "jacket", "warmth", 3, 2))
        for reason, kind, tag, was, to in cases:
            with self.subTest(reason=reason):
                item_id = self.shown[kind]
                self.steps(self.fresh())
                before = len(self.prompts())
                status, out = self.post("doesnt-work", {"pieces": [kind], "reason": reason})
                self.assertEqual(status, 200, out)
                self.assertEqual(out["applied"], [])
                proposal = out["proposed"][0]
                self.assertEqual({k: proposal[k] for k in ("type", "item", "tag", "from", "to")},
                                 {"type": "tag_change", "item": item_id, "tag": tag, "from": was, "to": to})
                self.assertEqual(self.closet.get_item(item_id)["tags"][tag], was)  # not changed yet
                # The new outfit leaves the piece out until the user confirms.
                closet_json = self.prompts()[before].split("The closet")[1]
                self.assertNotIn('"id": %d,' % item_id, closet_json)
                self.assertNotIn(item_id, out["outfit"]["outfit"].values())
                self.assertEqual(self.status_of(item_id), "available")

                status, done = self.c.call("POST", "/rules/confirm", proposal)
                self.assertEqual(status, 200, done)
                self.assertEqual(done["item"]["tags"][tag], to)
                self.assertEqual(done["item"]["tagged_by"], "user")
                status, done = self.c.call("POST", "/rules/confirm", proposal)  # "from" is stale now
                self.assertEqual(status, 409)
                tags_now = dict(self.closet.get_item(item_id)["tags"], **{tag: was})
                self.closet.update_item(item_id, tags=tags_now)
        self.assertEqual(self.rules(), [])

    def test_tag_change_skips_what_cannot_step(self):
        # F47: formality goes to 10, so a 5 still steps up; a 10 cannot
        self.closet.update_item(self.shirt_new, tags=dict(tags("green"), formality=10))
        self.closet.update_item(self.pants_b, tags=dict(self.closet.get_item(self.pants_b)["tags"], formality=5))
        self.steps(self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["all"], "reason": "too-dressy"})
        self.assertEqual(status, 200, out)
        self.assertEqual(sorted(p["item"] for p in out["proposed"]),
                         sorted([self.pants_b, self.shoes_a, self.jacket]))
        self.assertIn("shirt %d is already at formality 10" % self.shirt_new, out["skipped"])
        pants = [p for p in out["proposed"] if p["item"] == self.pants_b][0]
        self.assertEqual((pants["from"], pants["to"]), (5, 6))
        status, out = self.post("doesnt-work", {"pieces": ["shoes"], "reason": "too-warm"})
        self.assertEqual(out["proposed"], [])
        self.assertIn("shoes don't count toward warmth", out["skipped"][0])
        # Nothing proposed for the shoes: the new pick may still use them.
        self.assertIn('"id": %d,' % self.shoes_a, self.prompts()[-1].split("The closet")[1])

    def test_other_note_is_saved_only_when_confirmed(self):
        note = {"reason": "note", "pieces": ["shoes"], "note": "no brown shoes with a grey jacket"}
        self.steps({"reply": json.dumps(note)}, self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["shoes"], "reason": "other",
                                                "text": "brown shoes look off with the grey jacket"})
        self.assertEqual(status, 200, out)
        self.assertIn("What they said: brown shoes look off with the grey jacket", self.prompts()[0])
        self.assertEqual(out["proposed"], [{"type": "note", "text": "no brown shoes with a grey jacket"}])
        self.assertEqual(self.rules(), [])  # not saved yet
        self.assertNotIn(self.shoes_a, out["outfit"]["outfit"].values())
        self.assertEqual(self.status_of(self.shoes_a), "available")

        edited = dict(out["proposed"][0], text="no brown shoes with grey")  # the user edits before saving
        status, done = self.c.call("POST", "/rules/confirm", edited)
        self.assertEqual(status, 201, done)
        self.assertEqual(done["rule"]["text"], "no brown shoes with grey")
        self.assertEqual([r["text"] for r in self.rules()], ["no brown shoes with grey"])
        self.steps(self.fresh())
        status, out = self.c.call("POST", "/outfits", {"vibe": "casual"})
        self.assertEqual(status, 200, out)
        self.assertIn("- no brown shoes with grey", self.prompts()[-1])

    def test_other_can_become_one_of_the_reasons(self):
        clash = {"reason": "colors-clash", "pieces": ["shirt", "pants"], "note": "the green and khaki clash"}
        self.steps({"reply": json.dumps(clash)}, self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["shirt", "pants"], "reason": "other",
                                                "text": "the green is muddy next to khaki"})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["understood"], "the green and khaki clash")
        proposal = out["proposed"][0]
        self.assertEqual((proposal["type"], proposal["items"]),
                         ("never_pair", sorted([self.shirt_new, self.pants_b])))
        self.assertEqual(self.rules(), [])
        status, done = self.c.call("POST", "/rules/confirm", proposal)
        self.assertEqual(status, 201, done)
        self.assertEqual(self.rules()[0]["items"], sorted([self.shirt_new, self.pants_b]))

        retire = {"reason": "damaged", "pieces": ["jacket"], "note": "the jacket is torn"}
        self.steps({"reply": json.dumps(retire)}, self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["all"], "reason": "other", "text": "torn sleeve"})
        proposal = out["proposed"][0]
        self.assertEqual((proposal["type"], proposal["item"], proposal["status"]),
                         ("status", self.jacket, "retired"))
        self.assertEqual(self.status_of(self.jacket), "available")  # only on confirm
        status, done = self.c.call("POST", "/rules/confirm", proposal)
        self.assertEqual((status, done["item"]["status"]), (200, "retired"))

    def test_other_falls_back_to_ians_words_when_claude_fails(self):
        self.steps({"exit": 1, "stderr": "down"}, self.fresh())
        status, out = self.post("doesnt-work", {"pieces": ["shirt"], "reason": "other", "text": "too  itchy"})
        self.assertEqual(status, 200, out)
        self.assertEqual(out["proposed"], [{"type": "note", "text": "too itchy"}])
        self.assertIn("Claude could not read the reason", out["claude_error"])
        self.assertEqual(out["outfit"]["why"], "fresh main")
        self.assertEqual(self.rules(), [])

    def test_bad_bodies(self):
        no_jacket = picker.save_outfit(self.closet, "casual", dict(self.shown, jacket=None), "")
        bad = ({}, {"pieces": [], "reason": "fit"}, {"pieces": ["hat"], "reason": "fit"},
               {"pieces": "shoes", "reason": "fit"}, {"pieces": ["shoes"]}, {"pieces": ["shoes"], "reason": "ugly"},
               {"pieces": ["shoes"], "reason": "other"}, {"pieces": ["shoes"], "reason": "other", "text": "x" * 501},
               {"pieces": ["shoes"], "reason": "fit", "extra": 1}, {"pieces": ["shoes"], "reason": "fit", "text": 3})
        for body in bad:
            status, out = self.post("doesnt-work", body)
            self.assertEqual(status, 400, body)
        status, out = self.c.call("POST", "/outfits/%d/doesnt-work" % no_jacket,
                                  {"pieces": ["jacket"], "reason": "fit"})
        self.assertEqual(status, 400)
        self.assertEqual(self.feedback_rows(), [])
        self.assertEqual(len(self.prompts()), 0)


class RulesScreenTest(FeedbackBase):
    def test_get_patch_delete_rules(self):
        status, rule = self.c.call("POST", "/rules/confirm", {"type": "never_pair",
                                                               "items": [self.shoes_a, self.shirt_new]})
        self.assertEqual(status, 201, rule)
        pair = rule["rule"]
        self.assertEqual(pair["items"], sorted([self.shoes_a, self.shirt_new]))
        self.assertEqual([p["id"] for p in pair["pieces"]], pair["items"])
        status, note = self.c.call("POST", "/rules/confirm", {"type": "note", "text": "no shorts at church"})
        note = note["rule"]
        self.assertEqual([r["id"] for r in self.rules()], [pair["id"], note["id"]])

        status, out = self.c.call("PATCH", "/rules/%d" % note["id"], {"text": "  never shorts   at church "})
        self.assertEqual((status, out["text"]), (200, "never shorts at church"))
        status, out = self.c.call("PATCH", "/rules/%d" % pair["id"], {"items": [self.shoes_b, self.shirt_new]})
        self.assertEqual((status, out["items"]), (200, sorted([self.shoes_b, self.shirt_new])))
        for rule_id, body in ((note["id"], {"items": [1, 2]}), (note["id"], {"text": ""}), (note["id"], {}),
                              (pair["id"], {"items": [self.shoes_b]}), (pair["id"], {"text": "x"})):
            status, out = self.c.call("PATCH", "/rules/%d" % rule_id, body)
            self.assertEqual(status, 400, body)
        status, out = self.c.call("PATCH", "/rules/%d" % pair["id"], {"items": [self.shoes_b, 9999]})
        self.assertEqual(status, 404)

        status, out = self.c.call("DELETE", "/rules/%d" % pair["id"])
        self.assertEqual((status, out), (200, {"deleted": pair["id"]}))
        self.assertEqual([r["id"] for r in self.rules()], [note["id"]])
        self.assertEqual(self.c.call("DELETE", "/rules/%d" % pair["id"])[0], 404)
        self.assertEqual(self.c.call("PATCH", "/rules/999", {"text": "x"})[0], 404)

    def test_confirm_checks_the_proposal(self):
        for body in ({}, {"type": "rule"}, {"type": "note"}, {"type": "note", "text": "x" * 301},
                     {"type": "never_pair", "items": [1]}, {"type": "never_pair", "items": [1, 1]},
                     {"type": "tag_change", "item": self.shirt_new, "tag": "color", "to": 2},
                     {"type": "tag_change", "item": self.shirt_new, "tag": "warmth", "to": 6},
                     {"type": "tag_change", "item": self.shirt_new, "tag": "formality", "to": 11},
                     {"type": "status", "item": self.shirt_new, "status": "laundry"},
                     {"type": "status", "item": "x", "status": "retired"}):
            status, out = self.c.call("POST", "/rules/confirm", body)
            self.assertEqual(status, 400, body)
        status, out = self.c.call("POST", "/rules/confirm", {"type": "status", "item": 9999, "status": "retired"})
        self.assertEqual(status, 404)
        self.assertEqual(self.rules(), [])
        # F47: formality is set up to 10
        was = self.closet.get_item(self.shirt_new)["tags"].get("formality")
        status, out = self.c.call("POST", "/rules/confirm", {"type": "tag_change", "item": self.shirt_new,
                                                             "tag": "formality", "to": 9, "from": was})
        self.assertEqual(status, 200, out)
        self.assertEqual(self.closet.get_item(self.shirt_new)["tags"]["formality"], 9)


if __name__ == "__main__":
    unittest.main()
