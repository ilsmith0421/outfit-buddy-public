"""The closet database: items, wears, settings, and the (still empty) feedback and rules tables.

One SQLite file, closet.db, in the data dir. Photos live beside it in photos/; an item only stores
the photo's file name. Every method takes the lock, so the server's threads can share one Closet.
"""

import json
import os
import re
import sqlite3
import threading
from datetime import date, datetime, timedelta

KINDS = ("shirt", "pants", "shoes", "jacket", "belt", "watch")
UNKNOWN_KIND = "unknown"  # an item added with kind=auto that tagging could not name yet ("Needs a kind")
ITEM_KINDS = KINDS + (UNKNOWN_KIND,)  # the kinds an item may have
WEAR_KINDS = ("shirt", "pants", "shoes", "jacket", "belt", "watch")
OPTIONAL_WEAR_KINDS = ("jacket", "belt", "watch")  # may be left out of a wear (stored as null)
STATUSES = ("available", "laundry", "unavailable", "retired")
MAX_WEAR_DAYS = 3650  # the longest window GET /wears looks back

# A piece that works both as a shirt and as a layer (an overshirt, a flannel, a light cardigan): its
# also_as tag names the other slot it may fill, "jacket" on a shirt or "shirt" on a jacket (null or
# missing: none). Tagging sets it; the user may set it by hand. Never in both slots of one outfit.
ALSO_AS = "also_as"
ALSO_AS_SLOTS = {"shirt": "jacket", "jacket": "shirt"}  # an item's kind: the other slot also_as may name
# Subkinds that are outer layers: tagging.SUBKINDS lists them under jacket, and Closet moves an older
# shirt tagged with one to the jacket kind when it opens.
OUTER_LAYER_SUBKINDS = ("sweatshirt", "hoodie")

# The formality tag is a whole number 1 (gym wear) to FORMALITY_MAX (black tie) (F47; it was 1-5 before).
# A closet.db tagged on the old 1-5 scale is moved once when it opens (_formality_one_to_ten(): old x
# becomes x*2-1, so 1, 3, 5, 7, 9); the settings row FORMALITY_SCALE_KEY says it has been done.
FORMALITY_MAX = 10
FORMALITY_SCALE_KEY = "formality_scale"

# "faded" is a style, not damage (F53a): tagging no longer takes it in the damage tag, and a closet whose
# items were tagged before has it moved from each item's damage to its style words when it opens
# (_faded_is_a_style()). MAX_STYLES is tagging.MAX_STYLES: a full style list does not take it.
FADED = "faded"
MAX_STYLES = 10


def old_formality(value):
    """An old 1-5 formality on the 1-10 scale (x*2-1); anything that is not a whole number 1-5 as it is."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) \
            or not 1 <= value <= 5:
        return value
    return int(value) * 2 - 1


def also_as(item):
    """The other slot this item may fill ("jacket" for a shirt, "shirt" for a jacket), or None."""
    slot = (item.get("tags") or {}).get(ALSO_AS)
    return slot if slot is not None and ALSO_AS_SLOTS.get(item.get("kind")) == slot else None


def fits_slot(item, slot):
    """True when the item may be worn in this slot: its own kind, or the slot its also_as names."""
    return item.get("kind") == slot or also_as(item) == slot

# Per-kind repeat window in days: how long after a wear the same piece should not be picked again.
# rules.py (F5) reads these through Closet.get_settings().
DEFAULT_REPEAT_DAYS = {"shirt": 10, "jacket": 4, "pants": 2, "shoes": 0, "belt": 0, "watch": 0}

# Who the picks are for: "born" is YYYY-MM (or YYYY-MM-DD), "gender" is "male", "female" or "other".
# The picker works out the age from "born" on each pick, so it is never stored.
DEFAULT_PROFILE = {}  # unset: picks for "a person" of no set age until PUT /settings names one
GENDERS = ("male", "female", "other")


def parse_born(text):
    """(year, month, day) from a YYYY-MM or YYYY-MM-DD birth date (day 1 when only the month is
    known), or None when it is not one."""
    if not isinstance(text, str):
        return None
    if re.fullmatch(r"\d{4}-\d{2}", text):
        text += "-01"
    day = parse_date(text)
    return (day.year, day.month, day.day) if day else None


def age_on(born, today):
    """Whole years old on today, from a YYYY-MM or YYYY-MM-DD birth date; None when born is not one."""
    parts = parse_born(born)
    if parts is None:
        return None
    year, month, day = parts
    return today.year - year - (1 if (today.month, today.day) < (month, day) else 0)

# The items table's kind CHECK; _allow_new_kinds() puts it on a closet.db made with an older list.
KIND_CHECK = "CHECK (kind IN (" + ", ".join("'%s'" % k for k in ITEM_KINDS) + "))"

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL """ + KIND_CHECK + """,
    photo TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'laundry', 'unavailable', 'retired')),
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS wears (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    shirt INTEGER NOT NULL,
    pants INTEGER NOT NULL,
    shoes INTEGER NOT NULL,
    jacket INTEGER,
    created TEXT NOT NULL,
    belt INTEGER,
    watch INTEGER
);
CREATE INDEX IF NOT EXISTS wears_date ON wears (date);
-- Empty until the feedback and rules modules land; they add the columns they need.
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class NotFound(Exception):
    """The item asked for does not exist."""


class Invalid(ValueError):
    """A value the closet refuses (bad kind, status, tags, date or setting)."""


def now():
    return datetime.now().isoformat(timespec="seconds")


def parse_date(text):
    """A YYYY-MM-DD string as a date, or None when it is not one."""
    try:
        return date.fromisoformat(text) if isinstance(text, str) and len(text) == 10 else None
    except ValueError:
        return None


class Closet:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.photos_dir = os.path.join(data_dir, "photos")
        os.makedirs(self.photos_dir, exist_ok=True)
        self.path = os.path.join(data_dir, "closet.db")
        self.lock = threading.RLock()  # re-entrant: a method may call get_item while holding it
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock, self.conn:
            self.conn.executescript(SCHEMA)
        self._allow_new_kinds()
        self._add_wear_columns()
        self._move_outer_layers()
        self._formality_one_to_ten()
        self._faded_is_a_style()

    def _faded_is_a_style(self):
        """Moves "faded" out of each item's damage tag into its style words (F53a), keeping the rest of
        both lists; a style list that already has it, or is full (MAX_STYLES), is left as it is. Runs on
        every open: once moved, no damage holds "faded", so nothing matches again."""
        with self.lock:
            rows = self.conn.execute("SELECT id, tags FROM items").fetchall()
            with self.conn:
                for row in rows:
                    tags = json.loads(row["tags"] or "{}")
                    damage = tags.get("damage") if isinstance(tags, dict) else None
                    if not isinstance(damage, list) or FADED not in damage:
                        continue
                    tags["damage"] = [d for d in damage if d != FADED]
                    style = tags.get("style")
                    style = list(style) if isinstance(style, list) else []
                    if FADED not in style and len(style) < MAX_STYLES:
                        style.append(FADED)
                    tags["style"] = style
                    self.conn.execute("UPDATE items SET tags = ? WHERE id = ?", (json.dumps(tags), row["id"]))

    def _formality_one_to_ten(self):
        """Moves every item's formality tag from the old 1-5 scale to 1-10 (old_formality()), once: the
        settings row FORMALITY_SCALE_KEY is written in the same transaction, and a closet that has it (a new
        one too) is left alone, so a 1-10 value is never moved again."""
        with self.lock:
            done = self.conn.execute("SELECT value FROM settings WHERE key = ?", (FORMALITY_SCALE_KEY,)).fetchone()
            if done is not None:
                return
            rows = self.conn.execute("SELECT id, tags FROM items").fetchall()
            with self.conn:
                for row in rows:
                    tags = json.loads(row["tags"] or "{}")
                    if not isinstance(tags, dict) or "formality" not in tags:
                        continue
                    new = old_formality(tags["formality"])
                    if new != tags["formality"]:
                        tags["formality"] = new
                        self.conn.execute("UPDATE items SET tags = ? WHERE id = ?", (json.dumps(tags), row["id"]))
                self.conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)",
                                  (FORMALITY_SCALE_KEY, str(FORMALITY_MAX)))

    def _move_outer_layers(self):
        """Sweatshirts and hoodies are outer layers, so jackets (F39): a shirt whose subkind tag is one of
        OUTER_LAYER_SUBKINDS becomes a jacket, keeping its id and tags. Its also_as "jacket" goes (null):
        a jacket's also_as may only name the shirt slot. Runs on every open; once moved, nothing matches.
        A shirt whose kind the user set by hand ("kind" in its hand_tags, F56) stays a shirt."""
        with self.lock:
            rows = self.conn.execute("SELECT * FROM items WHERE kind = 'shirt'").fetchall()
            with self.conn:
                for row in rows:
                    tags = json.loads(row["tags"] or "{}")
                    if not isinstance(tags, dict) or tags.get("subkind") not in OUTER_LAYER_SUBKINDS:
                        continue
                    hand = json.loads(row["hand_tags"] or "[]") if "hand_tags" in row.keys() else []
                    if isinstance(hand, list) and "kind" in hand:
                        continue
                    if tags.get(ALSO_AS) == "jacket":
                        tags[ALSO_AS] = None
                    self.conn.execute("UPDATE items SET kind = 'jacket', tags = ? WHERE id = ?",
                                      (json.dumps(tags), row["id"]))

    def _allow_new_kinds(self):
        """A closet.db made before kind=auto, or before belts and watches, refuses the newer kinds (its CHECK
        lists fewer): rebuilds the items table with today's CHECK, keeping every row, id and column."""
        with self.lock:
            row = self.conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'items'").fetchone()
            old = re.search(r"CHECK \(kind IN \([^)]*\)\)", row[0]) if row is not None else None
            if old is None or old.group(0) == KIND_CHECK:
                return
            new_sql = row[0].replace(old.group(0), KIND_CHECK, 1)
            # After a rebuild's rename SQLite keeps the name quoted (CREATE TABLE "items"): match it either way.
            new_sql, renamed = re.subn(r'^CREATE TABLE\s+(?:"items"|`items`|\[items\]|items)(?=[\s(])',
                                       "CREATE TABLE items_new", new_sql, count=1, flags=re.IGNORECASE)
            if not renamed:
                raise sqlite3.DatabaseError("items table sql not understood: %r" % row[0][:80])
            with self.conn:
                self.conn.execute("BEGIN")  # the whole rebuild in one transaction, CREATE TABLE too
                self.conn.execute("DROP TABLE IF EXISTS items_new")
                seq = self.conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'items'").fetchone()
                self.conn.execute(new_sql)
                self.conn.execute("INSERT INTO items_new SELECT * FROM items")
                self.conn.execute("DROP TABLE items")
                self.conn.execute("ALTER TABLE items_new RENAME TO items")
                if seq is not None:  # ids of deleted items are never given again
                    self.conn.execute("DELETE FROM sqlite_sequence WHERE name = 'items'")
                    self.conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('items', ?)", (seq[0],))

    def _add_wear_columns(self):
        """A closet.db made before belts and watches has no belt and watch columns in wears: adds them,
        empty (null) in every old wear."""
        with self.lock:
            have = {r["name"] for r in self.conn.execute("PRAGMA table_info(wears)")}
            with self.conn:
                for kind in WEAR_KINDS:
                    if kind not in have:
                        self.conn.execute("ALTER TABLE wears ADD COLUMN %s INTEGER" % kind)

    def close(self):
        with self.lock:
            self.conn.close()

    # Items

    def _item(self, row):
        item = dict(row)
        item["tags"] = json.loads(item["tags"] or "{}")
        if "hand_tags" in item:  # the column tagging.py adds: tag keys the user set by hand
            item["hand_tags"] = json.loads(item["hand_tags"] or "[]")
        item["photo_url"] = "/photos/" + item["photo"]
        item["has_cutout"] = os.path.isfile(self.cutout_path(item))
        return item

    # Cut-outs: the piece alone on a transparent background, a PNG beside the item's photo in photos/

    def cutout_path(self, item):
        """Where the item's cut-out lives: its photo's name with .cutout.png for .jpg."""
        stem = os.path.splitext(item["photo"])[0]
        return os.path.join(self.photos_dir, stem + ".cutout.png")

    def save_cutout(self, item_id, data):
        """Keeps data (PNG bytes, checked by the caller) as the item's cut-out, replacing any before."""
        with self.lock:  # under the lock, so a delete_item cannot land between the check and the write
            path = self.cutout_path(self.get_item(item_id))
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
            return self.get_item(item_id)

    def delete_cutout(self, item_id):
        """Removes the item's cut-out. False when it had none."""
        with self.lock:
            path = self.cutout_path(self.get_item(item_id))
            try:
                os.remove(path)
            except FileNotFoundError:
                return False
            return True

    def add_item(self, kind, photo, tags=None):
        if kind not in ITEM_KINDS:
            raise Invalid("kind must be one of: " + ", ".join(ITEM_KINDS))
        tags = {} if tags is None else tags
        if not isinstance(tags, dict):
            raise Invalid("tags must be a JSON object")
        with self.lock, self.conn:
            cur = self.conn.execute(
                "INSERT INTO items (kind, photo, tags, status, created) VALUES (?, ?, ?, 'available', ?)",
                (kind, photo, json.dumps(tags), now()))
            item_id = cur.lastrowid
        return self.get_item(item_id)

    def get_item(self, item_id):
        with self.lock:
            row = self.conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise NotFound("no item %s" % item_id)
        return self._item(row)

    def list_items(self, kind=None, status=None):
        sql, args = "SELECT * FROM items", []
        where = []
        if kind is not None:
            if kind not in ITEM_KINDS:
                raise Invalid("kind must be one of: " + ", ".join(ITEM_KINDS))
            where.append("kind = ?")
            args.append(kind)
        if status is not None:
            if status not in STATUSES:
                raise Invalid("status must be one of: " + ", ".join(STATUSES))
            where.append("status = ?")
            args.append(status)
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self.lock:
            rows = self.conn.execute(sql + " ORDER BY id", args).fetchall()
        return [self._item(r) for r in rows]

    def update_item(self, item_id, tags=None, status=None):
        """Replaces the item's tags (a whole object) and/or sets its status."""
        if tags is not None and not isinstance(tags, dict):
            raise Invalid("tags must be a JSON object")
        if status is not None and status not in STATUSES:
            raise Invalid("status must be one of: " + ", ".join(STATUSES))
        with self.lock:
            self.get_item(item_id)
            with self.conn:
                if tags is not None:
                    self.conn.execute("UPDATE items SET tags = ? WHERE id = ?", (json.dumps(tags), item_id))
                if status is not None:
                    self.conn.execute("UPDATE items SET status = ? WHERE id = ?", (status, item_id))
            return self.get_item(item_id)

    def delete_item(self, item_id):
        """Removes the item, its photo and its cut-out. Past wears keep its id."""
        with self.lock:
            with self.conn:
                item = self.get_item(item_id)
                self.conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            for path in (os.path.join(self.photos_dir, item["photo"]), self.cutout_path(item)):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
        return item

    def count_items(self):
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]

    # Wears

    def add_wear(self, shirt, pants, shoes, jacket=None, day=None, belt=None, watch=None):
        """Records that the user wore these items on day (YYYY-MM-DD, default today). jacket, belt and watch
        are optional (None). A piece with also_as may be in the slot it names, never in both shirt and
        jacket."""
        day = date.today().isoformat() if day is None else day
        parsed = parse_date(day)
        if parsed is None:
            raise Invalid("date must be YYYY-MM-DD")
        if parsed > date.today():
            raise Invalid("date cannot be in the future")
        ids = {"shirt": shirt, "pants": pants, "shoes": shoes, "jacket": jacket, "belt": belt, "watch": watch}
        with self.lock, self.conn:  # check and insert under one lock, so no delete lands between
            for kind, item_id in ids.items():
                if item_id is None and kind in OPTIONAL_WEAR_KINDS:
                    continue
                if not isinstance(item_id, int) or isinstance(item_id, bool):
                    raise Invalid("%s must be an item id" % kind)
                try:
                    item = self.get_item(item_id)
                except NotFound:
                    raise Invalid("%s: no item %s" % (kind, item_id))
                if not fits_slot(item, kind):
                    raise Invalid("%s: item %s is a %s" % (kind, item_id, item["kind"]))
            if shirt is not None and shirt == jacket:
                raise Invalid("item %s cannot be both the shirt and the jacket" % shirt)
            cur = self.conn.execute(
                "INSERT INTO wears (date, shirt, pants, shoes, jacket, belt, watch, created) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (day, shirt, pants, shoes, jacket, belt, watch, now()))
            wear_id = cur.lastrowid
            row = self.conn.execute("SELECT * FROM wears WHERE id = ?", (wear_id,)).fetchone()
        return dict(row)

    def list_wears(self, days=30, today=None):
        """Wears from the last `days` days, today included, newest first."""
        if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= MAX_WEAR_DAYS:
            raise Invalid("days must be a whole number from 1 to %d" % MAX_WEAR_DAYS)
        today = date.today() if today is None else today
        since = (today - timedelta(days=days - 1)).isoformat()
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM wears WHERE date >= ? AND date <= ? ORDER BY date DESC, id DESC",
                (since, today.isoformat())).fetchall()
        return [dict(r) for r in rows]

    def delete_wear(self, wear_id):
        """Removes the wear for good (the user changed their mind): repeat windows, Forgotten and the picker no
        longer count it. NotFound when there is no such wear."""
        with self.lock, self.conn:
            cur = self.conn.execute("DELETE FROM wears WHERE id = ?", (wear_id,))
        if cur.rowcount == 0:
            raise NotFound("no wear %s" % wear_id)

    # Settings

    def get_settings(self):
        """{"repeat_days": {kind: days}, "profile": {"born", "gender"}}: the defaults with any saved
        changes on top."""
        with self.lock:
            rows = dict(self.conn.execute(
                "SELECT key, value FROM settings WHERE key IN ('repeat_days', 'profile')").fetchall())
        repeat = dict(DEFAULT_REPEAT_DAYS)
        profile = dict(DEFAULT_PROFILE)
        if "repeat_days" in rows:
            repeat.update(json.loads(rows["repeat_days"]))
        if "profile" in rows:
            profile.update(json.loads(rows["profile"]))
        return {"repeat_days": repeat, "profile": profile}

    @staticmethod
    def _check_profile(profile):
        if not isinstance(profile, dict):
            raise Invalid("profile must be a JSON object")
        unknown = set(profile) - {"born", "gender"}
        if unknown:
            raise Invalid("profile: unknown key: " + ", ".join(sorted(unknown)))
        if "born" in profile:
            parts = parse_born(profile["born"])
            if parts is None or parts > (date.today().year, date.today().month, date.today().day):
                raise Invalid("profile: born must be a past date, YYYY-MM or YYYY-MM-DD")
        if "gender" in profile and profile["gender"] not in GENDERS:
            raise Invalid("profile: gender must be one of: " + ", ".join(GENDERS))

    def _save_profile(self, profile):
        merged = self.get_settings()["profile"]
        merged.update(profile)
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES ('profile', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (json.dumps(merged),))

    def update_settings(self, changes):
        """Changes some settings (repeat_days, profile). Returns all settings."""
        if not isinstance(changes, dict):
            raise Invalid("settings must be a JSON object")
        unknown = set(changes) - {"repeat_days", "profile"}
        if unknown:
            raise Invalid("unknown setting: " + ", ".join(sorted(unknown)))
        profile = changes.get("profile")
        if profile is not None:
            self._check_profile(profile)  # before anything is saved, so a bad profile changes nothing
        repeat = changes.get("repeat_days")
        if repeat is not None:
            if not isinstance(repeat, dict):
                raise Invalid("repeat_days must be a JSON object")
            for kind, days in repeat.items():
                if kind not in KINDS:
                    raise Invalid("repeat_days: kind must be one of: " + ", ".join(KINDS))
                if not isinstance(days, int) or isinstance(days, bool) or not 0 <= days <= 365:
                    raise Invalid("repeat_days: %s must be a whole number of days, 0 to 365" % kind)
            merged = self.get_settings()["repeat_days"]
            merged.update(repeat)
            with self.lock, self.conn:
                self.conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('repeat_days', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (json.dumps(merged),))
        if profile is not None:
            self._save_profile(profile)
        return self.get_settings()
