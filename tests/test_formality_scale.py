"""F47: the formality tag moves from 1-5 to 1-10. A closet.db tagged on the old scale is moved once, when it
opens (db.Closet._formality_one_to_ten(): old x becomes x*2-1), and never again."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import db  # noqa: E402


class OldFormalityTest(unittest.TestCase):
    def test_x_times_2_minus_1(self):
        self.assertEqual([db.old_formality(x) for x in (1, 2, 3, 4, 5)], [1, 3, 5, 7, 9])
        self.assertEqual(db.old_formality(4.0), 7)
        for odd in (None, "3", True, 0, 6, 2.5):
            self.assertEqual(db.old_formality(odd), odd)


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "closet.db")

    def old_closet(self, items):
        """A closet.db as the server made it before F47: its tables, items with these tags, no scale row."""
        conn = sqlite3.connect(self.path)
        conn.executescript(db.SCHEMA)
        for kind, tags in items:
            conn.execute("INSERT INTO items (kind, photo, tags, created) VALUES (?, 'x.jpg', ?, '2026-12-01')",
                         (kind, json.dumps(tags)))
        conn.commit()
        conn.close()

    def formality(self, closet):
        return [item["tags"].get("formality") for item in closet.list_items()]

    def test_old_values_moved_once(self):
        self.old_closet([("shirt", {"formality": 1, "main_color": "white"}), ("shirt", {"formality": 2}),
                         ("pants", {"formality": 3}), ("shoes", {"formality": 4}), ("jacket", {"formality": 5}),
                         ("shirt", {"main_color": "grey"}), ("shirt", {})])
        closet = db.Closet(self.tmp.name)
        try:
            self.assertEqual(self.formality(closet), [1, 3, 5, 7, 9, None, None])
            self.assertEqual(closet.list_items()[0]["tags"]["main_color"], "white")  # the other tags stay
            closet.update_item(closet.list_items()[1]["id"], tags={"formality": 4})  # a new 1-10 value
        finally:
            closet.close()
        closet = db.Closet(self.tmp.name)  # opened again: nothing moves twice
        try:
            self.assertEqual(self.formality(closet), [1, 4, 5, 7, 9, None, None])
        finally:
            closet.close()

    def test_new_closet_is_never_moved(self):
        closet = db.Closet(self.tmp.name)
        try:
            item = closet.add_item("shirt", "x.jpg")
            closet.update_item(item["id"], tags={"formality": 3})
        finally:
            closet.close()
        closet = db.Closet(self.tmp.name)
        try:
            self.assertEqual(self.formality(closet), [3])
        finally:
            closet.close()


if __name__ == "__main__":
    unittest.main()
