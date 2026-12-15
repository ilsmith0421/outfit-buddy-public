"""Outfit feedback and the rules screen (PLAN.md 'Feedback'; routes in docs/API.md).

Every shown outfit (picker.py saves each one with an id) takes one of three kinds of feedback:

  - POST /outfits/ID/like: a saved favorite. Likes go into the next prompt as "The user likes these".
  - POST /outfits/ID/dislike: taste only. Recent dislikes go into the prompt as "avoid these", and a
    pairing (two pieces) disliked again weighs less each time: its weight halves with each dislike.
  - POST /outfits/ID/doesnt-work {pieces, reason, text}: the outfit can't be worn. By reason:
      fit, damaged             the pieces are retired at once (undo: PATCH /items/ID {"status": ...})
      stained, lent            the pieces are unavailable at once
      colors-clash, patterns-clash   a never-pair rule is saved at once
      too-dressy, too-casual, too-warm, too-cold   a one-step formality or warmth tag change is
                               proposed, and only made on POST /rules/confirm
      other                    Claude turns the user's text into one of the above or a short preference
                               note, proposed and only saved on POST /rules/confirm

Each feedback reply holds a fresh outfit from picker.pick() with the change applied: the outfit the
feedback was about is never picked again in that reply, and the pieces of a proposal the user has not
confirmed yet are left out of it.

Rows: the feedback table holds {"type": "like"|"dislike"|"doesnt_work", "outfit_id", shirt, pants,
shoes, jacket, ...}, and {"type": "unlike", "outfit_id"} when the user takes an outfit off their favorites
(a like after it puts the outfit back); the rules table holds {"type": "never_pair", "items": [a, b]} and
{"type": "note", "text": "..."}. picker.py reads both through taste() and saved_rules().
"""

import json
import logging
import os
from datetime import date, timedelta
from itertools import combinations

from . import app, claude, db, picker, rules, tagging, weather

log = logging.getLogger("outfit_buddy.feedback")

# Every kind an outfit may hold: belt and watch too, so likes, favorites and doesn't-work keep them.
PIECES = rules.KINDS
# Kinds that don't count toward an outfit's warmth, with their plural for the skipped sentence.
NO_WARMTH = {"shoes": "shoes", "belt": "belts", "watch": "watches"}
REASONS = ("fit", "damaged", "stained", "lent", "colors-clash", "patterns-clash", "too-dressy", "too-casual",
           "too-warm", "too-cold", "other")
RETIRE = ("fit", "damaged")
UNAVAILABLE = ("stained", "lent")
CLASH = ("colors-clash", "patterns-clash")
TAG_STEP = {"too-dressy": ("formality", 1), "too-casual": ("formality", -1),
            "too-warm": ("warmth", 1), "too-cold": ("warmth", -1)}
TAG_MAX = {"formality": db.FORMALITY_MAX, "warmth": 5}  # the tags a tag change sets go from 1 to this
MAX_TEXT = 500  # characters of the user's own words
MAX_NOTE = 300  # characters of a preference note
DISLIKE_DAYS = 30  # how far back "recent dislikes" go in the prompt
MAX_LIKES = 20
OTHER_TIMEOUT = 90  # seconds the "other" claude run may take

OTHER_PROMPT = """The user said an outfit from Outfit Buddy doesn't work, in their own words. Turn what they said \
into one change the app can make.

The vibe: {vibe}
The outfit (item id, kind and tags):
{pieces}
The pieces they named: {named}
What they said: {text}

Pick the one "reason" that fits best:
- "fit": a piece doesn't fit anymore (it is retired)
- "damaged": a piece is damaged (it is retired)
- "stained": a piece is stained (it goes into unavailable until cleaned)
- "lent": a piece is lent out or at someone else's house (unavailable)
- "colors-clash" or "patterns-clash": two pieces must never be put together
- "too-dressy" or "too-casual": a piece is dressier or more casual than its formality tag says
- "too-warm" or "too-cold": a piece is warmer or cooler than its warmth tag says
- "note": none of those; a general preference for future picks

Reply with a JSON object:
- "reason": one of the words above
- "pieces": the kinds it is about, from the pieces they named (e.g. ["shoes"])
- "note": when "reason" is "note", the preference as one short sentence for future picks \
(e.g. "no white shoes with shorts"); else a few words saying what you understood"""


# Reading the tables

def _feedback_rows(closet):
    """The feedback table's rows as dicts (created plus the parsed data), newest first."""
    with closet.lock:
        rows = closet.conn.execute("SELECT id, created, data FROM feedback ORDER BY id DESC").fetchall()
    out = []
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            continue
        if isinstance(data, dict):
            out.append(dict(data, created=row["created"]))
    return out


def _feedback_outfit(closet, data):
    """The outfit a feedback row is about: its own pieces, else its saved outfit's."""
    if any(data.get(kind) is not None for kind in ("shirt", "pants", "shoes")):
        return {kind: data.get(kind) for kind in rules.KINDS}
    outfit_id = data.get("outfit_id")
    if isinstance(outfit_id, int):
        try:
            return picker.get_outfit(closet, outfit_id).get("outfit")
        except db.NotFound:
            return None
    return None


def _liked_id(data):
    """A like or unlike row's outfit id, or None when it names none."""
    outfit_id = data.get("outfit_id")
    if isinstance(outfit_id, int) and not isinstance(outfit_id, bool):
        return outfit_id
    return None


def _like_dropped(data, verdict, latest):
    """For like and unlike rows read newest first: True when the row is not a standing like.

    An unlike row is never a like; a like row stands only when no newer unlike took its outfit off the
    favorites list. latest maps outfit id -> its newest "like" or "unlike", filled in as rows are read."""
    outfit_id = _liked_id(data)
    if outfit_id is None:
        return verdict == "unlike"
    latest.setdefault(outfit_id, verdict)
    return verdict == "unlike" or latest[outfit_id] == "unlike"


def pairings(outfit):
    """Every pair of pieces in an outfit, as sorted (id, id) tuples."""
    ids = sorted({outfit.get(kind) for kind in rules.KINDS if isinstance(outfit.get(kind), int)})
    return list(combinations(ids, 2))


def pair_weight(dislikes):
    """A pairing's weight: 1 when never disliked, halved by each dislike."""
    return 0.5 ** dislikes


def taste(closet, today=None):
    """(likes, dislikes, disliked_pairs) for the picker's prompt.

    likes: liked outfits ({shirt, pants, shoes, jacket}), newest first, at most MAX_LIKES, no repeats.
    dislikes: outfits disliked in the last DISLIKE_DAYS days.
    disliked_pairs: {(id, id): times disliked}, every dislike ever, for pairings disliked 2+ times.
    A row says "like" or "dislike" in "type" (or "verdict") and names the outfit by "outfit_id" or its pieces."""
    today = date.today() if today is None else today
    since = (today - timedelta(days=DISLIKE_DAYS)).isoformat()
    likes, dislikes, counts = [], [], {}
    latest = {}
    for data in _feedback_rows(closet):
        verdict = data.get("type") or data.get("verdict")
        if verdict in ("like", "unlike") and _like_dropped(data, verdict, latest):
            continue
        if verdict not in ("like", "dislike"):
            continue
        outfit = _feedback_outfit(closet, data)
        if not outfit:
            continue
        if verdict == "like":
            if len(likes) < MAX_LIKES and outfit not in likes:
                likes.append(outfit)
            continue
        for pair in pairings(outfit):
            counts[pair] = counts.get(pair, 0) + 1
        if str(data.get("created", ""))[:10] >= since:
            dislikes.append(outfit)
    return likes, dislikes, {pair: n for pair, n in counts.items() if n >= 2}


def disliked_pairs_text(pairs):
    """Prompt lines for pairings disliked more than once, the lowest weight first."""
    lines = []
    for (a, b), n in sorted(pairs.items(), key=lambda p: (-p[1], p[0])):
        lines.append("- items %s and %s together: disliked %d times (weight %s; avoid this pairing most)"
                     % (a, b, n, ("%.3f" % pair_weight(n)).rstrip("0").rstrip(".")))
    return "\n".join(lines)


def saved_rules(closet):
    """The rules table for the picker: never-pair rules and preference notes."""
    return rules.saved_rules(closet)


def _rule_out(closet, row):
    """A rules row for the API: {id, created, type, ...data, pieces (never_pair: the items that still exist)}."""
    data = row["data"] if isinstance(row["data"], dict) else {}
    out = dict(data, id=row["id"], created=row["created"])
    if data.get("type") == "never_pair":
        pieces = []
        for item_id in data.get("items") or []:
            try:
                pieces.append(closet.get_item(item_id))
            except (db.NotFound, TypeError, ValueError):
                pass
        out["pieces"] = pieces
    return out


def list_rules(closet):
    return [_rule_out(closet, r) for r in rules.saved_rules(closet)]


def get_rule(closet, rule_id):
    for row in rules.saved_rules(closet):
        if row["id"] == rule_id:
            return row
    raise db.NotFound("no rule %s" % rule_id)


# Writing

def add_feedback(closet, data):
    with closet.lock, closet.conn:
        cur = closet.conn.execute("INSERT INTO feedback (created, data) VALUES (?, ?)",
                                  (db.now(), json.dumps(data)))
        return cur.lastrowid


def _find_never_pair(closet, a, b):
    for row in rules.saved_rules(closet):
        data = row["data"]
        if isinstance(data, dict) and data.get("type") == "never_pair" \
                and sorted(data.get("items") or []) == sorted([a, b]):
            return row
    return None


def add_rule(closet, data):
    """Saves a rule (a never-pair already saved is not saved twice); the rule as the API shows it."""
    if data.get("type") == "never_pair":
        same = _find_never_pair(closet, *data["items"])
        if same is not None:
            return dict(_rule_out(closet, same), already=True)
    with closet.lock, closet.conn:
        cur = closet.conn.execute("INSERT INTO rules (created, data) VALUES (?, ?)", (db.now(), json.dumps(data)))
        rule_id = cur.lastrowid
    return _rule_out(closet, get_rule(closet, rule_id))


def update_rule(closet, rule_id, data):
    get_rule(closet, rule_id)
    with closet.lock, closet.conn:
        closet.conn.execute("UPDATE rules SET data = ? WHERE id = ?", (json.dumps(data), rule_id))
    return _rule_out(closet, get_rule(closet, rule_id))


def delete_rule(closet, rule_id):
    get_rule(closet, rule_id)
    with closet.lock, closet.conn:
        closet.conn.execute("DELETE FROM rules WHERE id = ?", (rule_id,))


# What each reason does

def _named_items(outfit, pieces):
    """{kind: item id} of the pieces the user named ("all" is every piece in the outfit)."""
    kinds = [k for k in PIECES if outfit.get(k) is not None] if "all" in pieces else pieces
    return {kind: outfit[kind] for kind in kinds}


def _clash_pairs(outfit, named):
    """The never-pair rules a clash saves: every pair of the named pieces, or the one named piece
    with each other piece of the outfit."""
    ids = list(named.values())
    if len(ids) >= 2:
        return [sorted(p) for p in combinations(ids, 2)]
    others = [outfit[k] for k in PIECES if outfit.get(k) is not None and outfit[k] != ids[0]]
    return [sorted([ids[0], other]) for other in others]


def changes_for(closet, reason, outfit, named, outfit_id=None):
    """(changes, skipped): the changes a reason makes to the named pieces, not yet made.

    A change is {"type": "status", "item", "kind", "status", "was"}, {"type": "never_pair", "items"},
    or {"type": "tag_change", "item", "kind", "tag", "from", "to"}. skipped lists plain sentences for
    pieces a tag change can't step (already at 1 or 5, untagged, or shoes for warmth)."""
    changes, skipped = [], []
    if reason in RETIRE + UNAVAILABLE:
        status = "retired" if reason in RETIRE else "unavailable"
        for kind, item_id in named.items():
            item = closet.get_item(item_id)
            changes.append({"type": "status", "item": item_id, "kind": kind, "status": status,
                            "was": item["status"]})
    elif reason in CLASH:
        for pair in _clash_pairs(outfit, named):
            rule = {"type": "never_pair", "items": pair, "reason": reason}
            if outfit_id is not None:
                rule["outfit_id"] = outfit_id
            changes.append(rule)
    elif reason in TAG_STEP:
        tag, step = TAG_STEP[reason]
        for kind, item_id in named.items():
            if tag == "warmth" and kind in NO_WARMTH:
                skipped.append("%s %s: %s don't count toward warmth" % (kind, item_id, NO_WARMTH[kind]))
                continue
            value = (closet.get_item(item_id).get("tags") or {}).get(tag)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                skipped.append("%s %s has no %s tag yet; set it in the closet" % (kind, item_id, tag))
                continue
            new = int(value) + step
            if not 1 <= new <= TAG_MAX[tag]:
                skipped.append("%s %s is already at %s %d" % (kind, item_id, tag, int(value)))
                continue
            changes.append({"type": "tag_change", "item": item_id, "kind": kind, "tag": tag,
                            "from": int(value), "to": new, "reason": reason})
    return changes, skipped


def apply_change(closet, change):
    """Makes one change; what it made: {"type", "rule"} or {"type", "item"} (with "undo" for a status)."""
    kind = change.get("type")
    if kind in ("never_pair", "note"):
        return {"type": kind, "rule": add_rule(closet, change)}
    if kind == "status":
        item = closet.update_item(change["item"], status=change["status"])
        was = change.get("was") or "available"
        return {"type": "status", "item": item, "was": was,
                "undo": {"method": "PATCH", "path": "/items/%d" % item["id"], "body": {"status": was}}}
    if kind == "tag_change":
        with closet.lock:
            item = closet.get_item(change["item"])
            current = (item.get("tags") or {}).get(change["tag"])
            if change.get("from") is not None and current != change["from"]:
                raise app.ApiError(409, "item %s's %s is %r now, not %r: ask again" % (
                    item["id"], change["tag"], current, change["from"]))
            tags = dict(item.get("tags") or {}, **{change["tag"]: change["to"]})
            closet.update_item(item["id"], tags=tags)
            item = tagging.mark_hand(closet, item["id"], [change["tag"]])  # the user's tags now: a retag never replaces them
        return {"type": "tag_change", "item": item}
    raise app.ApiError(400, "unknown change type: %r" % kind)


def _items_of(changes):
    return {c["item"] for c in changes if "item" in c} | {i for c in changes for i in c.get("items", ())}


# Other: Claude reads the user's words

def _check_other(reply):
    if reply.get("reason") not in REASONS[:-1] + ("note",):
        raise ValueError('"reason" must be one of: ' + ", ".join(REASONS[:-1] + ("note",)))
    if not isinstance(reply.get("pieces", []), list):
        raise ValueError('"pieces" must be a list of kinds')
    note = reply.get("note")
    if reply["reason"] == "note" and (not isinstance(note, str) or not note.strip()):
        raise ValueError('"note" must be a short sentence when "reason" is "note"')


def read_other(closet, saved, named, text, timeout=OTHER_TIMEOUT):
    """(proposals, understood, error): Claude turns the user's text into changes to confirm. When Claude
    fails, the proposal is a note with the user's own words, and error says why."""
    lines = []
    for kind in PIECES:
        item_id = saved["outfit"].get(kind)
        if item_id is not None:
            try:
                tags = closet.get_item(item_id).get("tags") or {}
            except db.NotFound:
                tags = {}
            lines.append("- %s %s: %s" % (kind, item_id, json.dumps(tags)))
    prompt = OTHER_PROMPT.format(vibe=saved.get("vibe", ""), pieces="\n".join(lines),
                                 named=", ".join("%s %s" % kv for kv in named.items()), text=text)
    job = claude.Job(prompt, required=("reason",), check=_check_other, timeout=timeout,
                     folder=os.path.join(closet.data_dir, "jobs"))
    try:
        reply = job.run()
    except (claude.ClaudeError, OSError) as e:
        log.info("other reason not read: %s", e)
        return [{"type": "note", "text": text[:MAX_NOTE]}], None, "Claude could not read the reason: %s" % e
    reason = reply["reason"]
    understood = reply.get("note").strip() if isinstance(reply.get("note"), str) else None
    if reason == "note":
        return [{"type": "note", "text": reply["note"].strip()[:MAX_NOTE]}], understood, None
    kinds = [k for k in reply.get("pieces") or [] if k in named] or list(named)
    changes, _ = changes_for(closet, reason, saved["outfit"], {k: named[k] for k in kinds}, saved["id"])
    if not changes:  # e.g. a tag already at its end: keep what the user said as a note
        return [{"type": "note", "text": (understood or text)[:MAX_NOTE]}], understood, None
    for change in changes:
        change["reason"] = reason
    return changes, understood, None


# The fresh outfit

def fresh_outfit(closet, saved, set_aside=(), today=None, timeout=picker.PICK_TIMEOUT):
    """(outfit, error): a new pick for the same vibe, with every saved change applied, the outfit the
    feedback was about ruled out, the set_aside pieces left out, and the pieces the user chose for it ("with")
    kept, those still available. error is {"status", "error"}."""
    vibe = saved.get("vibe") or "casual"
    weather_target = weather.get_weather(closet.data_dir, vibe=vibe)
    try:
        return picker.pick(closet, vibe, weather_target, today=today, timeout=timeout,
                           set_aside=set_aside, not_again=[saved["outfit"]],
                           chosen=saved.get("with") or ()), None
    except picker.NoValidOutfit as e:
        return None, {"status": e.status, "error": str(e), "broken": e.broken}
    except picker.PickError as e:
        return None, {"status": e.status, "error": str(e)}


def _answer(closet, saved, feedback_id, extra, set_aside=()):
    outfit, error = fresh_outfit(closet, saved, set_aside)
    out = {"feedback_id": feedback_id, "outfit_id": saved["id"]}
    out.update(extra)
    out["outfit"] = outfit
    if error:
        out["outfit_error"] = error
    return 200, out


# Routes

def _saved_outfit(req):
    return picker.get_outfit(req.closet, int(req.params["id"]))


def _row(saved, kind, **more):
    data = {"type": kind, "outfit_id": saved["id"]}
    data.update({k: saved["outfit"].get(k) for k in PIECES})
    data.update(more)
    return data


def _no_fields(req):
    if req.body.strip():
        body = req.json()
        if body not in (None, {}):
            raise app.ApiError(400, "this takes no body")


def post_like(req):
    """POST /outfits/ID/like: a saved favorite."""
    _no_fields(req)
    saved = _saved_outfit(req)
    feedback_id = add_feedback(req.closet, _row(saved, "like"))
    return _answer(req.closet, saved, feedback_id, {"type": "like"})


def post_dislike(req):
    """POST /outfits/ID/dislike: taste only. Each pairing in it weighs half as much as before."""
    _no_fields(req)
    saved = _saved_outfit(req)
    feedback_id = add_feedback(req.closet, _row(saved, "dislike"))
    counts = {}
    for data in _feedback_rows(req.closet):
        if (data.get("type") or data.get("verdict")) == "dislike":
            outfit = _feedback_outfit(req.closet, data)
            for pair in pairings(outfit or {}):
                counts[pair] = counts.get(pair, 0) + 1
    pairs = [{"items": list(p), "dislikes": counts.get(p, 0), "weight": pair_weight(counts.get(p, 0))}
             for p in pairings(saved["outfit"])]
    return _answer(req.closet, saved, feedback_id, {"type": "dislike", "pairings": pairs})


def read_doesnt_work(body, outfit):
    unknown = set(body) - {"pieces", "reason", "text"}
    if unknown:
        raise app.ApiError(400, "unknown field: " + ", ".join(sorted(unknown)))
    pieces = body.get("pieces")
    if not isinstance(pieces, list) or not pieces or \
            any(p not in PIECES + ("all",) for p in pieces):
        raise app.ApiError(400, "pieces must be a list of: " + ", ".join(PIECES + ("all",)))
    pieces = list(dict.fromkeys(pieces))
    for kind in pieces:
        if kind != "all" and outfit.get(kind) is None:
            raise app.ApiError(400, "this outfit has no %s" % kind)
    reason = body.get("reason")
    if reason not in REASONS:
        raise app.ApiError(400, "reason must be one of: " + ", ".join(REASONS))
    text = body.get("text")
    if text is not None and not isinstance(text, str):
        raise app.ApiError(400, "text must be a string")
    text = " ".join((text or "").split())
    if len(text) > MAX_TEXT:
        raise app.ApiError(400, "text must be at most %d characters" % MAX_TEXT)
    if reason == "other" and not text:
        raise app.ApiError(400, "text is required when the reason is other")
    return pieces, reason, text


def post_doesnt_work(req):
    """POST /outfits/ID/doesnt-work {pieces, reason, text}."""
    body = req.json_object()
    saved = _saved_outfit(req)
    pieces, reason, text = read_doesnt_work(body, saved["outfit"])
    named = _named_items(saved["outfit"], pieces)
    feedback_id = add_feedback(req.closet, _row(saved, "doesnt_work", pieces=pieces, reason=reason, text=text))
    extra = {"type": "doesnt_work", "reason": reason, "applied": [], "proposed": [], "skipped": []}
    set_aside = ()
    if reason == "other":
        proposals, understood, error = read_other(req.closet, saved, named, text)
        extra["proposed"] = proposals
        extra["understood"] = understood
        if error:
            extra["claude_error"] = error
        # The pieces a proposal is about; a note names none, so the pieces the user named.
        set_aside = tuple(_items_of(proposals)) or tuple(named.values())
    else:
        changes, extra["skipped"] = changes_for(req.closet, reason, saved["outfit"], named, saved["id"])
        if reason in TAG_STEP:
            extra["proposed"] = changes
            set_aside = tuple(_items_of(changes))  # only pieces with a proposed change, not the skipped ones
        else:
            extra["applied"] = [apply_change(req.closet, c) for c in changes]
    return _answer(req.closet, saved, feedback_id, extra, set_aside)


def read_change(body):
    """A proposal sent back to POST /rules/confirm (the user may have edited it), checked."""
    kind = body.get("type")
    if kind == "note":
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise app.ApiError(400, "a note needs text")
        text = " ".join(text.split())
        if len(text) > MAX_NOTE:
            raise app.ApiError(400, "a note is at most %d characters" % MAX_NOTE)
        out = {"type": "note", "text": text}
    elif kind == "never_pair":
        items = body.get("items")
        if not isinstance(items, list) or len(items) != 2 or len(set(map(str, items))) != 2 \
                or not all(isinstance(i, int) and not isinstance(i, bool) for i in items):
            raise app.ApiError(400, "a never_pair rule needs items: two different item ids")
        out = {"type": "never_pair", "items": sorted(items)}
    elif kind == "status":
        if body.get("status") not in ("retired", "unavailable"):
            raise app.ApiError(400, "status must be retired or unavailable")
        out = {"type": "status", "item": body.get("item"), "status": body["status"]}
    elif kind == "tag_change":
        if body.get("tag") not in ("formality", "warmth"):
            raise app.ApiError(400, "tag must be formality or warmth")
        to = body.get("to")
        high = TAG_MAX[body["tag"]]
        if isinstance(to, bool) or not isinstance(to, int) or not 1 <= to <= high:
            raise app.ApiError(400, "to must be a whole number from 1 to %d" % high)
        out = {"type": "tag_change", "item": body.get("item"), "tag": body["tag"], "to": to,
               "from": body.get("from")}
    else:
        raise app.ApiError(400, "type must be note, never_pair, status or tag_change")
    if "item" in out and (isinstance(out["item"], bool) or not isinstance(out["item"], int)):
        raise app.ApiError(400, "item must be an item id")
    if kind in ("note", "never_pair"):
        for key in ("reason", "outfit_id"):
            if key in body:
                out[key] = body[key]
    return out


def post_confirm(req):
    """POST /rules/confirm {a proposal}: saves it (a rule) or makes it (a tag or status change)."""
    change = read_change(req.json_object())
    for item_id in change.get("items", []) + ([change["item"]] if "item" in change else []):
        req.closet.get_item(item_id)  # 404 for an item that is gone
    if change["type"] == "status":
        change["was"] = req.closet.get_item(change["item"])["status"]
    done = apply_change(req.closet, change)
    return (201 if "rule" in done and not done["rule"].get("already") else 200), done


def favorites(closet):
    """The favorites list: liked outfits, newest like first, one entry per outfit (its latest like).

    Each is {outfit_id, vibe, why, ids: {shirt, pants, shoes, jacket, belt, watch}, liked: "YYYY-MM-DD"}, the
    shape the iPhone app keeps; a kind the outfit has none of is null (a like saved before belts and watches
    has null belt and watch). A like whose saved outfit is gone keeps the pieces from its own row, with no
    vibe or why."""
    out, seen, latest = [], set(), {}
    for data in _feedback_rows(closet):
        verdict = data.get("type") or data.get("verdict")
        if verdict not in ("like", "unlike") or _like_dropped(data, verdict, latest):
            continue
        outfit_id = _liked_id(data)
        if outfit_id is None or outfit_id in seen:
            continue
        seen.add(outfit_id)
        try:
            saved = picker.get_outfit(closet, outfit_id)
        except db.NotFound:
            saved = {}
        ids = saved.get("outfit") if isinstance(saved.get("outfit"), dict) else {}
        if any(data.get(k) is not None for k in PIECES):
            ids = data  # the pieces as they were when liked
        out.append({"outfit_id": outfit_id, "vibe": saved.get("vibe") or "", "why": saved.get("why") or "",
                    "ids": {k: ids.get(k) for k in PIECES}, "liked": str(data.get("created", ""))[:10]})
    return out


def get_favorites(req):
    """GET /favorites: the favorites list."""
    return 200, favorites(req.closet)


def delete_favorite(req):
    """DELETE /favorites/OUTFIT_ID: takes the outfit off the favorites list with an unlike row.

    Liking it again puts it back. 404 when the outfit is not on the favorites list."""
    _no_fields(req)
    outfit_id = int(req.params["id"])
    if not any(f["outfit_id"] == outfit_id for f in favorites(req.closet)):
        raise db.NotFound("outfit %d is not a favorite" % outfit_id)
    add_feedback(req.closet, {"type": "unlike", "outfit_id": outfit_id})
    return 200, {"deleted": outfit_id}


def get_rules(req):
    return 200, list_rules(req.closet)


def patch_rule(req):
    rule_id = int(req.params["id"])
    row = get_rule(req.closet, rule_id)
    data = dict(row["data"]) if isinstance(row["data"], dict) else {}
    body = req.json_object()
    kind = data.get("type")
    allowed = {"note": {"text"}, "never_pair": {"items"}}.get(kind, set())
    unknown = set(body) - allowed
    if unknown or not body:
        raise app.ApiError(400, "a %s rule can change only: %s" % (kind, ", ".join(sorted(allowed)) or "nothing"))
    new = read_change(dict(data, **body))
    for item_id in new.get("items", []):
        req.closet.get_item(item_id)
    data.update({k: new[k] for k in body})
    return 200, update_rule(req.closet, rule_id, data)


def delete_rule_route(req):
    rule_id = int(req.params["id"])
    delete_rule(req.closet, rule_id)
    return 200, {"deleted": rule_id}


OUTFIT_PATH = "/outfits/(?P<id>[0-9]{1,15})"
RULE_PATH = "/rules/(?P<id>[0-9]{1,15})"
app.register("POST", OUTFIT_PATH + "/like", post_like)
app.register("POST", OUTFIT_PATH + "/dislike", post_dislike)
app.register("POST", OUTFIT_PATH + "/doesnt-work", post_doesnt_work)
app.register("GET", "/favorites", get_favorites)
app.register("DELETE", "/favorites/(?P<id>[0-9]{1,15})", delete_favorite)
app.register("GET", "/rules", get_rules)
app.register("POST", "/rules/confirm", post_confirm)
app.register("PATCH", RULE_PATH, patch_rule)
app.register("DELETE", RULE_PATH, delete_rule_route)
