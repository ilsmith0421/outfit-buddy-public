"""Hard outfit rules, checked in code (PLAN.md 'Picking').

check() takes a candidate {shirt, pants, shoes, jacket, belt, watch (the last three optional)} of item
ids, the closet's items,
the wear history, the saved rules and the weather target, and returns the list of broken rules (empty
when the outfit is fine). Each broken rule is a dict:

    {"rule": "repeat_window", "kind": "shirt", "item": 4, "message": "shirt 4 was worn 3 days ago; ..."}

The messages are plain sentences the picker can hand back to Claude. check_outfit() does the same,
reading everything from a Closet.

Repeat windows are per kind, in days, and live in the data dir's closet.db settings table
(Closet.get_settings(), changed with PATCH /settings). A window of N means a piece can't be picked if
it was worn in the last N days, today included, the same count GET /wears?days=N uses: pants 2 blocks
yesterday's pants but allows every other day. 0 means no limit.

Also here: days_since_worn() (never worn counts as the longest), the forgotten list (items not worn
in 30+ days, shoes left out) and freshness_score(), which the picker uses to prefer pieces that have
not been worn in a while, mostly shirts and jackets.
"""

import json
from datetime import date

from . import db

KINDS = db.KINDS
REQUIRED_KINDS = ("shirt", "pants", "shoes")
DEFAULT_REPEAT_DAYS = db.DEFAULT_REPEAT_DAYS
FULL_REPEAT_DAYS = 14  # the exact same full outfit can't come back within this many days
FORGOTTEN_DAYS = 30
NEVER_WORN = 100000  # days_since_worn() of an item never worn: longer than any real gap
# How much each kind's days since worn counts in freshness_score(): mostly shirts and jackets.
FRESHNESS_WEIGHT = {"shirt": 1.0, "jacket": 1.0, "pants": 0.3, "shoes": 0.0, "belt": 0.0, "watch": 0.0}
# The kinds that make an outfit "the same" for same_as_last and repeat_full: a belt or watch alone
# does not make a worn outfit new.
CLOTHES_KINDS = ("shirt", "pants", "shoes", "jacket")
FRESHNESS_CAP = 60  # days; past this an item is simply "not worn in a while"

RULES = ("unknown_item", "wrong_kind", "not_available", "same_as_last", "repeat_full",
         "repeat_window", "warmth", "rain_shoes", "never_pair")


def _broken(rule, message, kind=None, item=None):
    return {"rule": rule, "kind": kind, "item": item, "message": message}


def _as_date(value):
    return value if isinstance(value, date) else date.fromisoformat(value)


def _outfit_key(outfit):
    return tuple(outfit.get(kind) for kind in CLOTHES_KINDS)


def _sorted_wears(wears):
    """Wears newest first (date, then id), whatever order they came in."""
    return sorted(wears, key=lambda w: (str(w["date"]), w.get("id") or 0), reverse=True)


def repeat_days(settings=None):
    """The per-kind windows: the defaults with any saved settings on top."""
    windows = dict(DEFAULT_REPEAT_DAYS)
    if settings and settings.get("repeat_days"):
        windows.update(settings["repeat_days"])
    return windows


def last_worn(wears):
    """{item id: date it was last worn} from the wear history."""
    last = {}
    for wear in wears:
        day = _as_date(wear["date"])
        for kind in KINDS:
            item_id = wear.get(kind)
            if item_id is not None and (item_id not in last or day > last[item_id]):
                last[item_id] = day
    return last


def days_since_worn(item, wears, today=None):
    """Whole days since the item (a dict or an id) was last worn; NEVER_WORN when it never was."""
    today = date.today() if today is None else today
    item_id = item["id"] if isinstance(item, dict) else item
    day = last_worn(wears).get(item_id)
    return NEVER_WORN if day is None else (today - day).days


def days_since_all(items, wears, today=None):
    """{item id: days since worn} for every item, from one pass over the wears."""
    today = date.today() if today is None else today
    last = last_worn(wears)
    return {item["id"]: (today - last[item["id"]]).days if item["id"] in last else NEVER_WORN
            for item in items}


def forgotten(items, wears, today=None, days=FORGOTTEN_DAYS):
    """Available items (not shoes) not worn in `days`+ days, the longest-forgotten first."""
    since = days_since_all(items, wears, today)
    found = [dict(item, days_since_worn=since[item["id"]]) for item in items
             if item["kind"] != "shoes" and item.get("status", "available") == "available"
             and since[item["id"]] >= days]
    found.sort(key=lambda item: (-item["days_since_worn"], item["id"]))
    return found


def freshness_score(candidate, items, wears, today=None):
    """Higher for outfits of pieces not worn in a while, mostly shirts and jackets.

    The picker uses it to choose among valid outfits; it is not a rule."""
    since = days_since_all(items, wears, today)
    score = 0.0
    for kind in KINDS:
        item_id = candidate.get(kind)
        if item_id in since:
            score += FRESHNESS_WEIGHT[kind] * min(since[item_id], FRESHNESS_CAP)
    return score


def _warmth(item):
    value = (item.get("tags") or {}).get("warmth")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def outfit_warmth(pieces):
    """The outfit's warmth on the 1-5 scale, or None when nothing is tagged.

    The shirt and pants average; a jacket counts toward it, so the outfit is at least as warm as
    the jacket and one step warmer than the base when the jacket is lighter than that. Shoes don't
    count."""
    base = [w for w in (_warmth(pieces[k]) for k in ("shirt", "pants") if k in pieces) if w is not None]
    jacket = _warmth(pieces["jacket"]) if "jacket" in pieces else None
    if not base:
        return jacket
    warmth = sum(base) / len(base)
    if jacket is not None:
        warmth = min(5, max(jacket, warmth + 1))
    return int(warmth + 0.5)  # round half up


def _rain_ok(item):
    tags = item.get("tags") or {}
    for key in ("ok_in_rain", "rain_ok"):
        if key in tags:
            return tags[key] is not False
    return True  # not tagged: assume fine


def _never_pairs(saved_rules):
    """[(a, b)] item-id pairs from saved rules: {"type": "never_pair", "items": [a, b]}.

    A rule may also be a rules-table row whose "data" holds that object (as a dict or JSON)."""
    pairs = []
    for rule in saved_rules or ():
        data = rule.get("data", rule) if isinstance(rule, dict) else None
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                continue
        if not isinstance(data, dict) or data.get("type") != "never_pair":
            continue
        ids = data.get("items")
        if isinstance(ids, (list, tuple)) and len(ids) == 2:
            pairs.append((ids[0], ids[1]))
    return pairs


def check(candidate, items, wears, saved_rules=(), weather=None, settings=None, today=None):
    """The broken rules of a candidate outfit; [] when it can be worn.

    candidate: {"shirt": id, "pants": id, "shoes": id, "jacket": id or None, "belt": id or None,
        "watch": id or None}; a missing optional kind counts as None
    items: the closet (Closet.list_items(), every status)
    wears: the wear history (Closet.list_wears()), any order
    saved_rules: never-pair rules, see _never_pairs()
    weather: the weather target from weather.get_weather() ({"warmth": [low, high], "rain": bool});
        None or {"available": False} skips the warmth and rain rules
    settings: {"repeat_days": {kind: days}} (Closet.get_settings()); missing kinds use the defaults
    """
    today = date.today() if today is None else today
    by_id = {item["id"]: item for item in items}
    broken = []

    # Unknown id or wrong kind; the pieces that pass go on to the other rules.
    pieces = {}
    for kind in KINDS:
        item_id = candidate.get(kind)
        if item_id is None:
            if kind in REQUIRED_KINDS:
                broken.append(_broken("unknown_item", "the outfit needs a %s" % kind, kind))
            continue
        item = by_id.get(item_id) if isinstance(item_id, int) and not isinstance(item_id, bool) else None
        if item is None:
            broken.append(_broken("unknown_item", "%s: there is no item %r in the closet" % (kind, item_id),
                                  kind, item_id))
        elif item["kind"] != kind:
            broken.append(_broken("wrong_kind", "%s: item %s is a %s, not a %s" % (
                kind, item_id, item["kind"], kind), kind, item_id))
        else:
            pieces[kind] = item

    # Not available: laundry, unavailable, retired.
    for kind, item in pieces.items():
        status = item.get("status", "available")
        if status != "available":
            broken.append(_broken("not_available", "%s %s is %s" % (
                kind, item["id"], "in the laundry" if status == "laundry" else status), kind, item["id"]))

    # Full-outfit repeats: the last outfit worn, then the same one within 14 days.
    key = _outfit_key(candidate)
    history = _sorted_wears(wears)
    if history and _outfit_key(history[0]) == key:
        broken.append(_broken("same_as_last", "this is the same outfit as the last one worn (%s)"
                              % history[0]["date"]))
    else:
        for wear in history:
            ago = (today - _as_date(wear["date"])).days
            if 0 <= ago < FULL_REPEAT_DAYS and _outfit_key(wear) == key:
                broken.append(_broken("repeat_full", "this exact outfit was worn %d days ago (%s); not "
                                      "again within %d days" % (ago, wear["date"], FULL_REPEAT_DAYS)))
                break

    # Each piece's repeat window.
    windows = repeat_days(settings)
    last = last_worn(wears)
    for kind, item in pieces.items():
        window = windows.get(kind, 0)
        day = last.get(item["id"])
        if window and day is not None:
            ago = (today - day).days
            if 0 <= ago < window:
                when = "today" if ago == 0 else "yesterday" if ago == 1 else "%d days ago" % ago
                broken.append(_broken("repeat_window", "%s %s was worn %s; a %s can't be worn again "
                                      "within %d days" % (kind, item["id"], when, kind, window),
                                      kind, item["id"]))

    # Weather: warmth in the target range, and shoes that are ok in rain on a rainy day.
    if weather and weather.get("available", True):
        target = weather.get("warmth")
        warmth = outfit_warmth(pieces)
        if target and warmth is not None and not target[0] <= warmth <= target[1]:
            broken.append(_broken("warmth", "the outfit's warmth is %d but the weather needs %d-%d%s" % (
                warmth, target[0], target[1],
                " (add or swap the jacket)" if warmth < target[0] else " (too warm)")))
        shoes = pieces.get("shoes")
        if weather.get("rain") and shoes is not None and not _rain_ok(shoes):
            broken.append(_broken("rain_shoes", "shoes %s are not ok in rain, and rain is likely today"
                                  % shoes["id"], "shoes", shoes["id"]))

    # Saved never-pair rules.
    chosen = {item["id"] for item in pieces.values()}
    for a, b in _never_pairs(saved_rules):
        if a in chosen and b in chosen and a != b:
            broken.append(_broken("never_pair", "items %s and %s are saved as never put together" % (a, b)))

    return broken


def saved_rules(closet):
    """The rules table's rows as dicts with their data parsed."""
    with closet.lock:
        rows = closet.conn.execute("SELECT id, created, data FROM rules ORDER BY id").fetchall()
    rules = []
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            continue
        rules.append({"id": row["id"], "created": row["created"], "data": data})
    return rules


def check_outfit(closet, candidate, weather=None, today=None):
    """check() with the closet, full wear history, saved rules and settings read from a Closet."""
    today = date.today() if today is None else today
    return check(candidate, closet.list_items(), closet.list_wears(days=db.MAX_WEAR_DAYS, today=today),
                 saved_rules(closet), weather, closet.get_settings(), today)
