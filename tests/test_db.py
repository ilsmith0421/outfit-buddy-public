"""The database on its own: defaults, old closets that are opened and rebuilt, and what F5's rules read."""

import os
import sys
import tempfile
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))

from outfit_buddy import db  # noqa: E402


class ClosetTest(unittest.TestCase):
    """The database on its own: defaults and what F5's rules read."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.closet = db.Closet(self.tmp.name)

    def tearDown(self):
        self.closet.close()
        self.tmp.cleanup()

    def test_default_repeat_days(self):
        self.assertEqual(self.closet.get_settings()["repeat_days"],
                         {"shirt": 10, "jacket": 4, "pants": 2, "shoes": 0, "belt": 0, "watch": 0})

    def test_settings_kept_across_open(self):
        self.closet.update_settings({"repeat_days": {"shirt": 7}})
        self.closet.close()
        self.closet = db.Closet(self.tmp.name)
        self.assertEqual(self.closet.get_settings()["repeat_days"]["shirt"], 7)
        self.assertEqual(self.closet.get_settings()["repeat_days"]["pants"], 2)

    def test_feedback_and_rules_tables_exist(self):
        with self.closet.lock:
            names = {r[0] for r in self.closet.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"items", "wears", "feedback", "rules", "settings"} <= names)

    def test_faded_moves_from_damage_to_style(self):
        """F53a: on open, "faded" leaves each item's damage for its style words; the rest stays."""
        with tempfile.TemporaryDirectory() as tmp:
            closet = db.Closet(tmp)
            try:
                full = ["s%d" % n for n in range(db.MAX_STYLES)]
                ids = [closet.add_item("pants", "p%d.jpg" % n, tags)["id"] for n, tags in enumerate([
                    {"damage": ["faded", "stain"], "style": ["casual"], "formality": 4},
                    {"damage": ["faded"]},  # tagged before style
                    {"damage": ["faded"], "style": ["faded", "workwear"]},
                    {"damage": ["faded", "hole"], "style": full},
                    {"damage": ["hole"], "style": ["casual"]},
                    {"formality": 3},
                ])]
            finally:
                closet.close()
            for _ in range(2):  # the second open changes nothing more
                closet = db.Closet(tmp)
                try:
                    got = [closet.get_item(i)["tags"] for i in ids]
                finally:
                    closet.close()
                self.assertEqual(got, [
                    {"damage": ["stain"], "style": ["casual", "faded"], "formality": 4},
                    {"damage": [], "style": ["faded"]},
                    {"damage": [], "style": ["faded", "workwear"]},
                    {"damage": ["hole"], "style": full},
                    {"damage": ["hole"], "style": ["casual"]},
                    {"formality": 3},
                ])

    def test_old_closet_takes_unknown_kind(self):
        """A closet.db from before kind=auto (its CHECK lists four kinds) is rebuilt on open, keeping rows."""
        with tempfile.TemporaryDirectory() as tmp:
            old_schema = db.SCHEMA.replace(db.KIND_CHECK, "CHECK (kind IN ('shirt', 'pants', 'shoes', 'jacket'))")
            self.assertNotEqual(old_schema, db.SCHEMA)
            import sqlite3
            conn = sqlite3.connect(os.path.join(tmp, "closet.db"))
            conn.executescript(old_schema)
            conn.execute("ALTER TABLE items ADD COLUMN tagged_by TEXT")
            for n in range(3):
                conn.execute("INSERT INTO items (kind, photo, created, tagged_by) VALUES ('shirt', ?, 'x', 'user')",
                             ("s%d.jpg" % n,))
            conn.execute("DELETE FROM items WHERE id = 3")
            conn.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO items (kind, photo, created) VALUES ('unknown', 'u.jpg', 'x')")
            conn.close()
            closet = db.Closet(tmp)
            try:
                self.assertEqual([(i["id"], i["photo"], i["tagged_by"]) for i in closet.list_items()],
                                 [(1, "s0.jpg", "user"), (2, "s1.jpg", "user")])
                item = closet.add_item("unknown", "u.jpg")
                self.assertEqual((item["id"], item["kind"]), (4, "unknown"), "a deleted item's id is not given again")
                self.assertEqual([i["id"] for i in closet.list_items(kind="unknown")], [4])
            finally:
                closet.close()
            db.Closet(tmp).close()  # opening again changes nothing

    def test_old_closet_takes_belt_and_watch(self):
        """A closet.db from before belts and watches (kinds up to 'unknown', wears with no belt or watch
        column) keeps its items and wears, and takes belts, watches and wears with them."""
        import sqlite3
        from outfit_buddy import rules
        with tempfile.TemporaryDirectory() as tmp:
            old_schema = db.SCHEMA.replace(
                db.KIND_CHECK, "CHECK (kind IN ('shirt', 'pants', 'shoes', 'jacket', 'unknown'))").replace(
                "    created TEXT NOT NULL,\n    belt INTEGER,\n    watch INTEGER\n", "    created TEXT NOT NULL\n")
            self.assertNotIn("belt", old_schema)
            conn = sqlite3.connect(os.path.join(tmp, "closet.db"))
            conn.executescript(old_schema)
            for kind in ("shirt", "pants", "shoes"):
                conn.execute("INSERT INTO items (kind, photo, created) VALUES (?, ?, 'x')", (kind, kind + ".jpg"))
            conn.execute("INSERT INTO wears (date, shirt, pants, shoes, created) VALUES ('2026-12-01', 1, 2, 3, 'x')")
            conn.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO items (kind, photo, created) VALUES ('belt', 'b.jpg', 'x')")
            conn.close()
            closet = db.Closet(tmp)
            try:
                self.assertEqual([i["kind"] for i in closet.list_items()], ["shirt", "pants", "shoes"])
                old = closet.list_wears(30, today=date(2026, 12, 12))
                self.assertEqual([(w["shirt"], w["belt"], w["watch"]) for w in old], [(1, None, None)])
                belt = closet.add_item("belt", "b.jpg")["id"]
                watch = closet.add_item("watch", "w.jpg")["id"]
                wear = closet.add_wear(1, 2, 3, belt=belt, watch=watch)
                self.assertEqual((wear["belt"], wear["watch"]), (belt, watch))
                outfit = {"shirt": 1, "pants": 2, "shoes": 3, "belt": belt, "watch": watch}
                closet.update_settings({"repeat_days": {"shirt": 0, "pants": 0, "belt": 1}})
                broken = rules.check_outfit(closet, outfit)
                self.assertEqual([(b["rule"], b["kind"]) for b in broken],
                                 [("same_as_last", None), ("repeat_window", "belt")])
            finally:
                closet.close()
            db.Closet(tmp).close()  # opening again changes nothing

    def test_closet_rebuilt_twice(self):
        """B4: a closet.db rebuilt once (SQLite then keeps its sql as CREATE TABLE "items", quoted) is rebuilt
        again when the kind list grows once more, keeping every row, id and the sqlite_sequence."""
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "closet.db")
            conn = sqlite3.connect(path)
            conn.executescript(db.SCHEMA.replace(db.KIND_CHECK, "CHECK (kind IN ('shirt', 'pants', 'shoes', 'jacket'))"))
            for n in range(4):
                conn.execute("INSERT INTO items (kind, photo, created) VALUES ('shirt', ?, 'x')", ("s%d.jpg" % n,))
            conn.execute("DELETE FROM items WHERE id = 4")
            conn.commit()
            conn.close()
            db.Closet(tmp).close()  # first rebuild
            conn = sqlite3.connect(path)
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'items'").fetchone()[0]
            self.assertIn('"items"', sql, "SQLite quotes the name after a rename")
            older = "CHECK (kind IN ('shirt', 'pants', 'shoes', 'jacket', 'unknown'))"
            conn.execute("PRAGMA writable_schema = ON")
            conn.execute("UPDATE sqlite_master SET sql = ? WHERE type = 'table' AND name = 'items'",
                         (sql.replace(db.KIND_CHECK, older),))
            conn.commit()
            conn.close()
            closet = db.Closet(tmp)  # second rebuild: crashed with table "items" already exists
            try:
                self.assertEqual([(i["id"], i["photo"]) for i in closet.list_items()],
                                 [(1, "s0.jpg"), (2, "s1.jpg"), (3, "s2.jpg")])
                with closet.lock:
                    sql = closet.conn.execute(
                        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'items'").fetchone()[0]
                    seq = closet.conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'items'").fetchone()[0]
                self.assertIn(db.KIND_CHECK, sql)
                self.assertEqual(seq, 4)
                self.assertEqual(closet.add_item("belt", "b.jpg")["id"], 5, "a deleted item's id is not given again")
            finally:
                closet.close()
            db.Closet(tmp).close()  # opening again changes nothing

    def test_old_outfit_and_favorite_without_belt_and_watch(self):
        """An outfit saved and liked before belts and watches (no belt or watch keys) still loads and checks."""
        from outfit_buddy import feedback, picker, rules
        ids = [self.closet.add_item(k, "%s.jpg" % k)["id"] for k in ("shirt", "pants", "shoes")]
        old = dict(zip(("shirt", "pants", "shoes"), ids), jacket=None)
        oid = picker.save_outfit(self.closet, "casual", old, "an old pick")
        feedback.add_feedback(self.closet, {"type": "like", "outfit_id": oid})
        saved = picker.get_outfit(self.closet, oid)
        self.assertEqual(saved["outfit"], old)
        self.assertEqual(rules.check_outfit(self.closet, saved["outfit"]), [])
        favs = feedback.favorites(self.closet)
        self.assertEqual([(f["outfit_id"], f["ids"]) for f in favs], [(oid, dict(old, belt=None, watch=None))])
        likes, _, _ = feedback.taste(self.closet)
        self.assertEqual(likes, [old])

    def test_wears_window(self):
        ids = [self.closet.add_item(k, "%s.jpg" % k)["id"] for k in ("shirt", "pants", "shoes")]
        today = date(2026, 12, 12)
        self.closet.add_wear(*ids, day="2026-12-06")
        self.closet.add_wear(*ids, day="2026-12-05")
        self.assertEqual([w["date"] for w in self.closet.list_wears(7, today=today)], ["2026-12-06"])
        self.assertEqual(len(self.closet.list_wears(8, today=today)), 2)

    def test_wear_takes_a_piece_in_the_slot_its_also_as_names(self):
        add = self.closet.add_item
        shirt, pants, shoes = (add(k, "%s.jpg" % k)["id"] for k in ("shirt", "pants", "shoes"))
        overshirt = add("shirt", "o.jpg", {"also_as": "jacket"})["id"]
        cardigan = add("jacket", "c.jpg", {"also_as": "shirt"})["id"]
        plain_jacket = add("jacket", "j.jpg", {"also_as": None})["id"]
        wrong = add("shirt", "w.jpg", {"also_as": "shirt"})["id"]  # a shirt naming its own kind: no other slot
        wear = self.closet.add_wear(shirt, pants, shoes, jacket=overshirt)
        self.assertEqual((wear["shirt"], wear["jacket"]), (shirt, overshirt))
        self.assertEqual(self.closet.add_wear(cardigan, pants, shoes, jacket=plain_jacket)["shirt"], cardigan)
        self.assertEqual(self.closet.add_wear(overshirt, pants, shoes)["shirt"], overshirt, "still a shirt")
        refused = [((overshirt, pants, shoes), {"jacket": overshirt}, "cannot be both the shirt and the jacket"),
                   ((plain_jacket, pants, shoes), {}, "shirt: item %d is a jacket" % plain_jacket),
                   ((shirt, pants, shoes), {"jacket": wrong}, "jacket: item %d is a shirt" % wrong),
                   ((overshirt, pants, cardigan), {}, "shoes: item %d is a jacket" % cardigan)]
        for args, kwargs, message in refused:
            with self.assertRaises(db.Invalid) as caught:
                self.closet.add_wear(*args, **kwargs)
            self.assertIn(message, str(caught.exception))
        self.assertEqual(len(self.closet.list_wears(1)), 3)
        self.assertEqual((db.also_as(self.closet.get_item(overshirt)), db.also_as(self.closet.get_item(wrong))),
                         ("jacket", None))


if __name__ == "__main__":
    unittest.main()
