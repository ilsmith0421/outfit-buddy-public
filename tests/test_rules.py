"""Hard outfit rules (rules.py): each rule, each kind's repeat window, days since worn, forgotten."""

import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, timedelta

SERVER_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server")
sys.path.insert(0, SERVER_DIR)

from outfit_buddy import db, rules  # noqa: E402

TODAY = date(2026, 12, 12)


def ago(days):
    return (TODAY - timedelta(days=days)).isoformat()


def item(item_id, kind, status="available", **tags):
    return {"id": item_id, "kind": kind, "status": status, "tags": tags}


# A small closet: two of each kind.
SHIRT, SHIRT2, PANTS, PANTS2, SHOES, SHOES2, JACKET, JACKET2 = 1, 2, 3, 4, 5, 6, 7, 8
CLOSET = [
    item(SHIRT, "shirt", warmth=2), item(SHIRT2, "shirt", warmth=4),
    item(PANTS, "pants", warmth=2), item(PANTS2, "pants", warmth=4),
    item(SHOES, "shoes", ok_in_rain=True), item(SHOES2, "shoes", ok_in_rain=False),
    item(JACKET, "jacket", warmth=4), item(JACKET2, "jacket", warmth=2),
]
OUTFIT = {"shirt": SHIRT, "pants": PANTS, "shoes": SHOES}


def wear(days_ago, shirt=SHIRT2, pants=PANTS2, shoes=SHOES2, jacket=None, wear_id=None, belt=None, watch=None):
    return {"id": wear_id, "date": ago(days_ago), "shirt": shirt, "pants": pants, "shoes": shoes,
            "jacket": jacket, "belt": belt, "watch": watch}


def names(broken):
    return [b["rule"] for b in broken]


def check(candidate=None, items=CLOSET, wears=(), **kw):
    return rules.check(dict(OUTFIT if candidate is None else candidate), items, list(wears),
                       today=TODAY, **kw)


class CheckTest(unittest.TestCase):
    def test_valid_outfit(self):
        self.assertEqual(check(), [])
        self.assertEqual(check(dict(OUTFIT, jacket=JACKET2)), [])

    def test_unknown_id(self):
        broken = check(dict(OUTFIT, shirt=99))
        self.assertEqual(names(broken), ["unknown_item"])
        self.assertEqual((broken[0]["kind"], broken[0]["item"]), ("shirt", 99))
        self.assertEqual(names(check(dict(OUTFIT, jacket="x"))), ["unknown_item"])
        self.assertEqual(names(check(dict(OUTFIT, pants=True))), ["unknown_item"])

    def test_missing_required_piece(self):
        self.assertEqual(names(check({"shirt": SHIRT, "pants": PANTS})), ["unknown_item"])

    def test_wrong_kind(self):
        broken = check(dict(OUTFIT, shirt=PANTS2))
        self.assertEqual(names(broken), ["wrong_kind"])
        self.assertIn("is a pants", broken[0]["message"])
        self.assertEqual(names(check(dict(OUTFIT, jacket=SHIRT2))), ["wrong_kind"])

    def test_not_available(self):
        for status in ("laundry", "unavailable", "retired"):
            closet = [dict(i, status=status) if i["id"] == PANTS else i for i in CLOSET]
            broken = check(items=closet)
            self.assertEqual(names(broken), ["not_available"], status)
            self.assertEqual(broken[0]["item"], PANTS)

    def test_same_as_last(self):
        # Long ago, past every window, but still the last outfit worn.
        last = wear(40, SHIRT, PANTS, SHOES)
        self.assertEqual(names(check(wears=[last])), ["same_as_last"])
        # The jacket is part of the outfit: adding one makes it a different outfit.
        self.assertEqual(check(dict(OUTFIT, jacket=JACKET2), wears=[last]), [])
        # Not the last one when something else was worn after it.
        self.assertEqual(check(wears=[last, wear(30)]), [])

    def test_same_as_last_uses_newest_wear(self):
        wears = [wear(20, SHIRT, PANTS, SHOES, wear_id=2), wear(20, wear_id=1)]
        self.assertEqual(names(check(wears=wears)), ["same_as_last"])
        self.assertEqual(names(check(wears=list(reversed(wears)))), ["same_as_last"])  # any order
        # Same day, but another outfit was logged after it: not the last one.
        self.assertEqual(check(wears=wears + [wear(20, wear_id=3)]), [])

    def test_repeat_full_within_14_days(self):
        no_windows = {"repeat_days": {"shirt": 0, "jacket": 0, "pants": 0, "shoes": 0}}
        for days, broken in ((1, ["repeat_full"]), (13, ["repeat_full"]), (14, [])):
            wears = [wear(days, SHIRT, PANTS, SHOES), wear(0)]
            self.assertEqual(names(check(wears=wears, settings=no_windows)), broken, days)
        same_with_jacket = [wear(3, SHIRT, PANTS, SHOES, JACKET), wear(0)]
        self.assertEqual(check(wears=same_with_jacket, settings=no_windows), [])
        self.assertEqual(names(check(dict(OUTFIT, jacket=JACKET), wears=same_with_jacket,
                                     settings=no_windows)), ["repeat_full"])

    def test_warmth(self):
        weather = {"available": True, "warmth": [4, 5], "rain": False}
        broken = check(weather=weather)  # shirt 2, pants 2 -> 2
        self.assertEqual(names(broken), ["warmth"])
        self.assertIn("warmth is 2", broken[0]["message"])
        # The jacket counts toward warmth: a warm jacket brings it into range.
        self.assertEqual(check(dict(OUTFIT, jacket=JACKET), weather=weather), [])
        # Too warm for a hot day.
        hot = {"warmth": [1, 2], "rain": False}
        self.assertEqual(check(weather=hot), [])
        self.assertEqual(names(check(dict(OUTFIT, jacket=JACKET), weather=hot)), ["warmth"])
        self.assertEqual(names(check({"shirt": SHIRT2, "pants": PANTS2, "shoes": SHOES},
                                     weather=hot)), ["warmth"])

    def test_warmth_skipped_without_weather_or_tags(self):
        cold = {"warmth": [5, 5], "rain": True}
        untagged = [dict(i, tags={}) for i in CLOSET]
        self.assertEqual(check(items=untagged, weather=cold), [])
        self.assertEqual(check(weather={"available": False, "reason": "offline"}), [])
        self.assertEqual(check(weather=None), [])

    def test_outfit_warmth(self):
        def w(*pairs):
            return rules.outfit_warmth({kind: item(0, kind, warmth=v) for kind, v in pairs})
        self.assertEqual(w(("shirt", 2), ("pants", 3)), 3)  # 2.5 rounds up
        self.assertEqual(w(("shirt", 2), ("pants", 2), ("jacket", 4)), 4)
        self.assertEqual(w(("shirt", 3), ("pants", 3), ("jacket", 1)), 4)  # a light layer adds a step
        self.assertEqual(w(("shirt", 5), ("pants", 5), ("jacket", 3)), 5)  # never over 5
        self.assertIsNone(rules.outfit_warmth({"shirt": item(0, "shirt")}))

    def test_rain_shoes(self):
        rainy = {"warmth": [1, 5], "rain": True}
        dry = {"warmth": [1, 5], "rain": False}
        suede = dict(OUTFIT, shoes=SHOES2)
        broken = check(suede, weather=rainy)
        self.assertEqual(names(broken), ["rain_shoes"])
        self.assertEqual(broken[0]["item"], SHOES2)
        self.assertEqual(check(suede, weather=dry), [])
        self.assertEqual(check(weather=rainy), [])
        # The API docs' rain_ok spelling counts too; untagged shoes are assumed fine.
        closet = CLOSET + [item(9, "shoes", rain_ok=False), item(10, "shoes")]
        self.assertEqual(names(check(dict(OUTFIT, shoes=9), items=closet, weather=rainy)), ["rain_shoes"])
        self.assertEqual(check(dict(OUTFIT, shoes=10), items=closet, weather=rainy), [])

    def test_never_pair(self):
        rule = {"type": "never_pair", "items": [PANTS, SHIRT]}
        self.assertEqual(names(check(saved_rules=[rule])), ["never_pair"])
        self.assertEqual(names(check(saved_rules=[{"id": 1, "data": rule}])), ["never_pair"])
        self.assertEqual(names(check(saved_rules=[{"id": 1, "data": '{"type": "never_pair", "items": [1, 3]}'}])),
                         ["never_pair"])
        self.assertEqual(check(dict(OUTFIT, shirt=SHIRT2), saved_rules=[rule]), [])
        self.assertEqual(check(saved_rules=[{"type": "note", "text": "no orange"}]), [])

    def test_several_rules_at_once(self):
        closet = [dict(i, status="laundry") if i["id"] == SHIRT else i for i in CLOSET]
        broken = check(dict(OUTFIT, shoes=SHOES2), items=closet, wears=[wear(0, SHIRT2, PANTS)],
                       weather={"warmth": [4, 5], "rain": True})
        self.assertEqual(sorted(names(broken)), ["not_available", "rain_shoes", "repeat_window", "warmth"])
        for b in broken:
            self.assertTrue(b["message"])


class RepeatWindowTest(unittest.TestCase):
    """A window of N blocks a piece worn in the last N days, today included; 0 means no limit."""

    def blocked(self, kind, days_ago, settings=None):
        piece = {"shirt": SHIRT, "pants": PANTS, "shoes": SHOES, "jacket": JACKET2}[kind]
        candidate = dict(OUTFIT, jacket=JACKET2)
        others = {"shirt": SHIRT2, "pants": PANTS2, "shoes": SHOES2, "jacket": JACKET}
        worn = dict(others, **{kind: piece})
        broken = check(candidate, wears=[wear(days_ago, **worn)], settings=settings)
        hits = [b for b in broken if b["rule"] == "repeat_window"]
        self.assertTrue(all(b["kind"] == kind and b["item"] == piece for b in hits), broken)
        return bool(hits)

    def assert_window(self, kind, window, settings=None):
        for days in range(0, window):
            self.assertTrue(self.blocked(kind, days, settings), "%s worn %d days ago" % (kind, days))
        self.assertFalse(self.blocked(kind, window, settings), "%s worn %d days ago" % (kind, window))

    def test_default_values(self):
        self.assertEqual(rules.repeat_days(), {"shirt": 10, "jacket": 4, "pants": 2, "shoes": 0,
                                               "belt": 0, "watch": 0})

    def test_shirt_default_10(self):
        self.assert_window("shirt", 10)

    def test_jacket_default_4(self):
        self.assert_window("jacket", 4)

    def test_pants_default_2_not_two_days_in_a_row(self):
        self.assertTrue(self.blocked("pants", 1))  # yesterday
        self.assertFalse(self.blocked("pants", 2))  # every other day is fine
        self.assert_window("pants", 2)

    def test_shoes_default_0_any_day(self):
        for days in (0, 1, 2):
            self.assertFalse(self.blocked("shoes", days))

    def test_zero_turns_a_window_off(self):
        settings = {"repeat_days": {"shirt": 0}}
        for days in (0, 1, 5):
            self.assertFalse(self.blocked("shirt", days, settings))

    def test_changed_setting(self):
        settings = {"repeat_days": {"pants": 5, "shoes": 3}}
        self.assert_window("pants", 5, settings)
        self.assert_window("shoes", 3, settings)
        self.assert_window("shirt", 10, settings)  # unchanged kinds keep their default

    def test_never_worn_is_fine(self):
        self.assertEqual(check(dict(OUTFIT, jacket=JACKET2), wears=[wear(0, SHIRT2, PANTS2, SHOES2)]), [])


class DaysSinceTest(unittest.TestCase):
    WEARS = [wear(3, SHIRT, PANTS, SHOES), wear(10, SHIRT, PANTS2, SHOES), wear(45, SHIRT2, PANTS2, SHOES2, JACKET)]

    def test_days_since_worn(self):
        self.assertEqual(rules.days_since_worn(CLOSET[0], self.WEARS, TODAY), 3)
        self.assertEqual(rules.days_since_worn(PANTS2, self.WEARS, TODAY), 10)
        self.assertEqual(rules.days_since_worn(JACKET, self.WEARS, TODAY), 45)

    def test_never_worn_is_longest(self):
        never = rules.days_since_worn(JACKET2, self.WEARS, TODAY)
        self.assertEqual(never, rules.NEVER_WORN)
        self.assertGreater(never, db.MAX_WEAR_DAYS)
        since = rules.days_since_all(CLOSET, self.WEARS, TODAY)
        self.assertEqual(max(since, key=since.get), JACKET2)

    def test_forgotten(self):
        closet = CLOSET + [item(9, "shirt", status="retired"), item(10, "pants", status="laundry")]
        found = rules.forgotten(closet, self.WEARS, TODAY)
        ids = [i["id"] for i in found]
        # Never worn first, then the longest gap; shoes, retired and laundry are left out.
        self.assertEqual(ids, [JACKET2, SHIRT2, JACKET])
        self.assertNotIn(SHOES2, ids)
        self.assertEqual(found[-1]["days_since_worn"], 45)
        # 30 days exactly counts as forgotten, 29 does not.
        self.assertEqual([i["id"] for i in rules.forgotten(CLOSET[:1], [wear(30, SHIRT)], TODAY)], [SHIRT])
        self.assertEqual(rules.forgotten(CLOSET[:1], [wear(29, SHIRT)], TODAY), [])

    def test_freshness_prefers_shirts_and_jackets_not_worn_lately(self):
        fresh_shirt = rules.freshness_score({"shirt": SHIRT2, "pants": PANTS, "shoes": SHOES}, CLOSET,
                                            self.WEARS, TODAY)
        worn_shirt = rules.freshness_score({"shirt": SHIRT, "pants": PANTS2, "shoes": SHOES2}, CLOSET,
                                           self.WEARS, TODAY)
        self.assertGreater(fresh_shirt, worn_shirt)
        # Shoes don't count; a fresh jacket counts as much as a fresh shirt.
        self.assertEqual(rules.freshness_score({"shoes": SHOES}, CLOSET, self.WEARS, TODAY),
                         rules.freshness_score({"shoes": SHOES2}, CLOSET, self.WEARS, TODAY))
        self.assertEqual(rules.freshness_score({"jacket": JACKET2}, CLOSET, self.WEARS, TODAY),
                         rules.freshness_score({"shirt": 99}, CLOSET + [item(99, "shirt")], self.WEARS, TODAY))


class CheckOutfitTest(unittest.TestCase):
    """check_outfit() reads the closet, wears, saved rules and settings from closet.db."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.closet = db.Closet(self.dir)
        self.addCleanup(shutil.rmtree, self.dir)
        self.addCleanup(self.closet.close)
        self.shirt = self.closet.add_item("shirt", "s.jpg", {"warmth": 2})["id"]
        self.pants = self.closet.add_item("pants", "p.jpg", {"warmth": 2})["id"]
        self.pants2 = self.closet.add_item("pants", "p2.jpg", {"warmth": 2})["id"]
        self.shoes = self.closet.add_item("shoes", "f.jpg", {"ok_in_rain": True})["id"]
        self.outfit = {"shirt": self.shirt, "pants": self.pants, "shoes": self.shoes}
        self.today = date.today()

    def test_reads_everything_from_the_closet(self):
        self.assertEqual(rules.check_outfit(self.closet, self.outfit, today=self.today), [])
        two_days_ago = (self.today - timedelta(days=2)).isoformat()
        self.closet.add_wear(self.shirt, self.pants2, self.shoes, day=two_days_ago)
        self.assertEqual(names(rules.check_outfit(self.closet, self.outfit, today=self.today)), ["repeat_window"])
        self.closet.update_item(self.pants, status="laundry")
        self.assertEqual(sorted(names(rules.check_outfit(self.closet, self.outfit, today=self.today))),
                         ["not_available", "repeat_window"])

    def test_changed_setting_in_the_closet(self):
        worn = (self.today - timedelta(days=2)).isoformat()
        self.closet.add_wear(self.shirt, self.pants2, self.shoes, day=worn)
        outfit = dict(self.outfit, shirt=self.closet.add_item("shirt", "s2.jpg")["id"], pants=self.pants2)
        self.assertEqual(rules.check_outfit(self.closet, outfit, today=self.today), [])  # pants 2: ok
        self.closet.update_settings({"repeat_days": {"pants": 3}})
        self.assertEqual(names(rules.check_outfit(self.closet, outfit, today=self.today)), ["repeat_window"])
        self.closet.update_settings({"repeat_days": {"shirt": 0}})
        self.assertEqual(names(rules.check_outfit(self.closet, self.outfit, today=self.today)), [])

    def test_saved_never_pair_rule(self):
        with self.closet.lock, self.closet.conn:
            self.closet.conn.execute(
                "INSERT INTO rules (created, data) VALUES ('2026-12-12T00:00:00', ?)",
                ('{"type": "never_pair", "items": [%d, %d]}' % (self.shirt, self.pants),))
        self.assertEqual(names(rules.check_outfit(self.closet, self.outfit, today=self.today)), ["never_pair"])

    def test_weather_target(self):
        cold = {"available": True, "warmth": [4, 5], "rain": False}
        self.assertEqual(names(rules.check_outfit(self.closet, self.outfit, cold, self.today)), ["warmth"])

    def test_belt_and_watch_from_the_closet(self):
        belt = self.closet.add_item("belt", "b.jpg")["id"]
        watch = self.closet.add_item("watch", "w.jpg")["id"]
        outfit = dict(self.outfit, belt=belt, watch=watch)
        self.assertEqual(rules.check_outfit(self.closet, outfit, today=self.today), [])
        yesterday = (self.today - timedelta(days=1)).isoformat()
        self.closet.add_wear(self.shirt, self.pants2, self.shoes, day=yesterday, belt=belt, watch=watch)
        outfit["shirt"] = self.closet.add_item("shirt", "s2.jpg")["id"]
        self.assertEqual(rules.check_outfit(self.closet, outfit, today=self.today), [])  # window 0
        self.closet.update_settings({"repeat_days": {"watch": 2}})
        self.assertEqual(names(rules.check_outfit(self.closet, outfit, today=self.today)), ["repeat_window"])


# Belts and watches: optional kinds, checked like the jacket.
BELT, BELT2, WATCH, WATCH2 = 11, 12, 13, 14
ACCESSORIES = CLOSET + [item(BELT, "belt"), item(BELT2, "belt", status="laundry"),
                        item(WATCH, "watch"), item(WATCH2, "watch", status="retired")]


class BeltWatchTest(unittest.TestCase):
    def test_optional(self):
        self.assertEqual(check(items=ACCESSORIES), [])
        self.assertEqual(check(dict(OUTFIT, belt=None, watch=None), items=ACCESSORIES), [])
        self.assertEqual(check(dict(OUTFIT, jacket=JACKET2, belt=BELT, watch=WATCH), items=ACCESSORIES), [])

    def test_own_kind(self):
        broken = check(dict(OUTFIT, belt=WATCH, watch=SHIRT2), items=ACCESSORIES)
        self.assertEqual(names(broken), ["wrong_kind", "wrong_kind"])
        self.assertEqual([(b["kind"], b["item"]) for b in broken], [("belt", WATCH), ("watch", SHIRT2)])
        self.assertEqual(names(check(dict(OUTFIT, belt=99), items=ACCESSORIES)), ["unknown_item"])
        self.assertEqual(names(check(dict(OUTFIT, shirt=BELT), items=ACCESSORIES)), ["wrong_kind"])

    def test_available(self):
        broken = check(dict(OUTFIT, belt=BELT2, watch=WATCH2), items=ACCESSORIES)
        self.assertEqual([(b["rule"], b["kind"]) for b in broken],
                         [("not_available", "belt"), ("not_available", "watch")])

    def test_repeat_window_default_0(self):
        worn = [wear(0, belt=BELT, watch=WATCH)]
        self.assertEqual(check(dict(OUTFIT, belt=BELT, watch=WATCH), items=ACCESSORIES, wears=worn), [])

    def test_repeat_window_setting(self):
        worn = [wear(1, belt=BELT, watch=WATCH)]
        settings = {"repeat_days": {"belt": 2, "watch": 1}}
        broken = check(dict(OUTFIT, belt=BELT, watch=WATCH), items=ACCESSORIES, wears=worn, settings=settings)
        self.assertEqual([(b["rule"], b["kind"], b["item"]) for b in broken], [("repeat_window", "belt", BELT)])

    def test_same_outfit_with_a_belt_or_watch_is_still_the_same(self):
        worn = [wear(1, shirt=SHIRT, pants=PANTS, shoes=SHOES, belt=BELT)]
        settings = {"repeat_days": {"shirt": 0, "pants": 0}}
        self.assertEqual(names(check(dict(OUTFIT, watch=WATCH), items=ACCESSORIES, wears=worn,
                                     settings=settings)), ["same_as_last"])

    def test_old_wears_without_them(self):
        """Wears and outfits from before belts and watches have no belt or watch key."""
        worn = [wear(3, belt=BELT)]
        for w in worn:
            del w["watch"]
        old = {"id": None, "date": ago(2), "shirt": SHIRT2, "pants": PANTS2, "shoes": SHOES2, "jacket": None}
        self.assertEqual(check(dict(OUTFIT, belt=BELT, watch=WATCH), items=ACCESSORIES, wears=worn + [old]), [])
        self.assertEqual(rules.last_worn(worn + [old])[BELT], date.fromisoformat(ago(3)))
        self.assertGreater(rules.freshness_score(dict(OUTFIT, belt=BELT, watch=WATCH), ACCESSORIES, [old], TODAY), 0)


if __name__ == "__main__":
    unittest.main()
