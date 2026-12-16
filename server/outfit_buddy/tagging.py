"""Photo tagging: Claude Code looks at an item's photo and fills in its tags (PLAN.md 'How the AI works' 1).

After each upload (and on POST /items/ID/retag) a background thread runs one claude.Job on the photo.
The reply must be a JSON object with every key in REPLY_KEYS, and warmth and ok_in_rain too unless it
names a belt or watch (CLOTHES_ONLY_KEYS); it is checked and tidied by check_tags()
(a bad reply goes back to Claude once with the error, as claude.Job does). The tags are saved on the
item with tagged_by = "claude". Claude also gets close-ups of the photo (make_closeups: full-resolution
crops, made with Pillow when it is installed) to judge pattern, weave, accent colors and material.

Three columns on items hold the tagging state (added here, so db.py stays as it is):
  tagged_by   null (never tagged), "claude", or "user" (the user changed the tags with PATCH)
  tag_status  null, "tagging" (Claude is looking), "tagged", or "failed"
  tag_error   why the last tagging failed, else null

  hand_tags   a JSON list of the tag keys the user set by hand (PATCH /items/ID); null for none

The "damage" tag (DAMAGES words, [] for none) is filled by Claude from what it can see, and the user can set
it with PATCH like their flags; then it is their and a Retag keeps it. Old items without it read as undamaged.
The "also_as" tag works the same way: "jacket" on a shirt that is also a layer (an overshirt, a flannel),
"shirt" on a jacket that is also worn as the shirt (a light cardigan), else null; old items read as null.
So does "subkind": what sort of piece it is within its kind (SUBKINDS[kind], or "other"); a PATCH of the
kind clears a subkind the new kind does not list. GET /kinds gives the lists.
"cut" (how the piece is made to sit: CUTS[kind]; "fit" is how it fits the user) and "style" (a list of STYLES
words, others fine) work the same way; a kind change clears a cut the new kind does not list.

The user's tags win: the keys in hand_tags are his, and a later Claude result (a Retag) never replaces them;
it replaces the other keys and fills in missing ones. Keys Claude never gives (the user's own "flags") stay
too. Once the user has changed any tag, tagged_by is "user".
"""

import json
import logging
import os
import re
import threading

from . import app, claude, db

log = logging.getLogger("outfit_buddy.tagging")

TAG_KEYS = ("kind", "main_color", "accent_colors", "neutral", "pattern", "formality", "warmth",
            "ok_in_rain", "seasons", "vibes", "fit", "material", "print", "print_text", "print_ok_for",
            "sleeves", "collar", "wrinkles_easily", "needs_undershirt")
NEW_KEYS = TAG_KEYS[TAG_KEYS.index("fit"):]  # added by F19: old items may not have them (Retag fills them)
# F56: "kind" in hand_tags means the user set the item's kind by hand (PATCH /items/ID {"kind": ...}): tagging
# never changes it (no Retag, Regrade or B9 sweatshirt move), and Claude is told it is fixed.
KIND = "kind"
DAMAGE = "damage"  # wear Claude can see, or the user sets: a list of DAMAGES words, [] for none
DAMAGES = ("stain", "hole", "tear", "frayed", "pilling", "missing-button", "broken-zipper", "scuffed",
           "worn-sole", "other")
# F53a: real damage lowers the piece's formality a step or two (the tagging prompt says so); the picker
# still never leaves a piece out for its damage (F48). Wear made on purpose (WORN_STYLES) is a style.
REAL_DAMAGES = ("stain", "hole", "tear", "missing-button", "broken-zipper", "worn-sole")
TAG_KEYS += (DAMAGE,)  # old items may not have it (Retag fills it); a reply without it means [] (none seen)
ACCESSORY_KINDS = ("belt", "watch")  # warmth and ok_in_rain are not asked of these
CLOTHES_ONLY_KEYS = ("warmth", "ok_in_rain")  # a reply must have them unless it names a belt or watch
# The keys every reply must have (claude.Job asks again when one is missing); check_tags() asks for
# CLOTHES_ONLY_KEYS when the piece is not a belt or watch.
REPLY_KEYS = tuple(k for k in TAG_KEYS[:-1] if k not in CLOTHES_ONLY_KEYS)
# also_as (db.ALSO_AS): "jacket" on a shirt, "shirt" on a jacket, that can be worn either way; null for
# none. Like damage, the user can set it by hand and a Retag keeps it; a reply without it means null.
ALSO_AS = db.ALSO_AS
TAG_KEYS += (ALSO_AS,)  # after REPLY_KEYS: not required in a reply
# subkind: what sort of piece it is within its kind, one word from SUBKINDS[kind] or "other"; null when
# not known (a belt or watch, an item whose kind Claude cannot tell). Like also_as, the user can set it by hand,
# a Retag keeps it, and a reply without it means null. GET /kinds gives the lists to the app.
SUBKIND = "subkind"
OTHER_SUBKIND = "other"
SUBKINDS = {
    "shirt": ("t-shirt", "v-neck", "long-sleeve-tee", "henley", "polo", "button-down", "oxford", "flannel",
              "dress-shirt", "tank-top", "sweater",
              # F58: more words; the ones above stay, as saved items use them
              "crewneck", "quarter-zip", "mock-neck", "turtleneck", "rugby", "camp-collar", "linen-shirt",
              "chambray", "graphic-tee", "pocket-tee", "muscle-tee", "jersey"),
    "pants": ("jeans", "chinos", "dress-pants", "joggers", "sweatpants", "shorts", "cargo", "corduroys",
              "trousers", "pleated-trousers", "khakis", "linen-pants", "track-pants", "carpenter",
              "cargo-shorts", "chino-shorts", "athletic-shorts", "swim-trunks"),
    "shoes": ("sneakers", "running-shoes", "boots", "chelsea-boots", "dress-shoes", "loafers", "sandals",
              "slip-ons",
              "trainers", "high-tops", "derby", "oxford-shoes", "brogues", "boat-shoes", "hiking-boots",
              "work-boots", "desert-boots", "slides"),
    "jacket": ("denim-jacket", "bomber", "blazer", "rain-jacket", "puffer", "fleece", "parka", "leather-jacket",
               "overshirt", "cardigan", "coat", "sweatshirt", "hoodie",
               "windbreaker", "varsity", "field-jacket", "chore-coat", "harrington", "trucker", "quilted",
               "vest", "puffer-vest", "peacoat", "trench", "topcoat", "anorak", "softshell", "shacket",
               "track-jacket"),
    "belt": (),
    "watch": (),
}
TAG_KEYS += (SUBKIND,)
# cut: how the piece is made to sit, a word from CUTS[kind] (separate from "fit", how it fits the user); null
# when not known or for a belt or watch. style: a list of style words (STYLES, other plain words fine).
# Like subkind, both are hand-set by PATCH and kept by a Retag, and a reply without them means null / [].
CUT = "cut"
CLOTHES_CUTS = ("slim", "regular", "relaxed", "oversized", "athletic")
CUTS = {"shirt": CLOTHES_CUTS, "pants": CLOTHES_CUTS, "jacket": CLOTHES_CUTS, "shoes": ("sleek", "chunky", "regular"),
        "belt": (), "watch": ()}
STYLE = "style"
# Wear made on purpose (washed or ripped jeans, a raw hem) is a style, not damage (F53a): "faded" left
# DAMAGES, and db.Closet moves it from an old item's damage to its style once.
WORN_STYLES = (db.FADED, "washed", "distressed")
STYLES = ("athletic", "casual", "streetwear", "preppy", "classic", "workwear", "outdoor", "smart-casual", "dressy",
          "formal") + WORN_STYLES  # examples; other plain words are fine
MAX_STYLES = db.MAX_STYLES  # 10
MAX_STYLE = 30  # characters
TAG_KEYS += (CUT, STYLE)
SEASONS = ("spring", "summer", "fall", "winter")
VIBES = ("casual", "church", "school", "date", "gym", "work", "formal", "outdoors", "lounge", "party")
FITS = ("good", "loose", "tight", "short", "long", "unknown")
BAD_FITS = ("loose", "tight", "short", "long")  # the picker leaves these out when it can
PRINTS = ("none", "words", "logo", "team", "graphic")
SLEEVES = ("short", "long", "none")
COLLARS = ("crew", "v-neck", "polo", "button-down", "dress", "hood", "none")
MATERIALS = ("cotton", "linen", "wool", "denim", "polyester", "fleece", "leather", "suede", "knit", "nylon",
             "canvas", "corduroy", "flannel", "silk", "rubber", "mesh", "metal")  # examples; other words are fine
NO_SLEEVES_OR_COLLAR = ("pants", "shoes", "belt", "watch")
MAX_PRINT_TEXT = 60  # characters of print_text kept
FLAGS = "flags"  # the user's own short notes on an item ("itchy", "only with boots"); only the user sets them
MAX_FLAGS = 10
MAX_FLAG = 40  # characters
MAX_AT_ONCE = 2  # claude runs tagging may have going at the same time
# F49: tags drive the outfit picks, so tagging takes more care than other jobs: a stronger model, higher
# effort, and a longer time limit for the closer look (claude.DEFAULT_TIMEOUT is 60 s).
TAG_MODEL = "opus"
TAG_EFFORT = "high"
TAG_TIMEOUT = 240  # seconds
# The formality scale's anchors (F47: 1-10, db.FORMALITY_MAX), for the tagging prompt and the picker's
# "judge the formality" note.
FORMALITY_SCALE = ("1 gym wear, 2 lounge or sweats, 3 a graphic tee, 4 a plain tee or jeans, 5 a polo or "
                   "henley, 6 a casual button-up or chinos, 7 an oxford shirt with chinos (date night), "
                   "8 a blazer (church), 9 a suit, 10 black tie")
SHOE_FORMALITY = "running shoes 1-2, sneakers 3-4, boots 5-6, loafers 7, dress shoes 8-9"

PROMPT = """You tag one piece of clothing for Outfit Buddy, an app that picks the user's outfit each day.
The photo shows the user wearing it (or the piece on its own). {uploaded}{closeups}
These tags decide which outfits the user is offered, so take care: look closely at every photo you are given
before you judge "formality", "cut" and "style" (the fabric, the collar, the seams and stitching, how
structured or slouchy it is, how it sits on them), and do not guess from the kind alone.

Reply with a JSON object with exactly these keys:
- "kind": what the piece in the photo is: "shirt", "pants", "shoes", "jacket", "belt" or "watch"
  ({kind_note}); a sweatshirt or hoodie is a "jacket" (an outer layer), a sweater a "shirt"
- "main_color": its main color, one or two plain words ("navy", "olive green", "white")
- "accent_colors": a list of other colors on it, [] when none
- "neutral": true when the main color is a neutral (black, white, grey, navy, tan, beige, denim,
  brown), else false
- "pattern": "solid", "striped", "plaid", "checked", "floral", "graphic", "camo", "polka dot" or
  another plain word
- "formality": how dressy it is, a whole number 1 to 10: {formality_scale}; for shoes
  {shoe_formality}; real damage ({real_damages}) lowers it a step or two from what the
  piece would be whole
- "warmth": a whole number 1 (light, for hot days) to 5 (heavy, for freezing days){warmth_note};
  leave it out for a belt or watch
- "ok_in_rain": false when rain would spoil it or soak through (suede, light canvas, mesh), else true;
  leave it out for a belt or watch
- "seasons": a list of the seasons it suits, from "spring", "summer", "fall", "winter"
- "vibes": a list of the occasions it fits, from {vibes} (other plain words are fine too)
- "fit": how it fits the user in the photo: "good", "loose" (baggy, too big), "tight" (too small, pulling),
  "short" (sleeves or hem or legs too short) or "long" (too long, bunching); "unknown" when they is
  not wearing it (a flat lay, a hanger, shoes on the floor)
- "material": what it is made of, one plain word ({materials}, ...); let it guide "warmth" (linen
  and mesh are light, wool and fleece are warm) and "ok_in_rain" (suede, canvas and mesh are not)
- "print": "none", "words" (text on it), "logo" (a brand logo), "team" (a sports team) or "graphic"
  (a picture or design)
- "print_text": the words printed on it, short (at most {max_print_text} characters); "" when none
- "print_ok_for": a list of the vibes the print suits, from {vibes}; leave out the ones where it
  would look wrong (a joke or a big logo is not for church, work or an interview); [] when "print" is "none"
- "sleeves": "short", "long" or "none" (sleeveless); "none" for pants and shoes
- "collar": "crew", "v-neck", "polo", "button-down", "dress", "hood" or "none"; "none" for pants and shoes
- "wrinkles_easily": true when it creases and wants ironing or steaming (linen, dress shirts), else false
- "needs_undershirt": true when it is see-through or thin enough to want a shirt under it, else false
- "damage": a list of the damage you can see on it, from {damages}; only damage the photo or a
  close-up clearly shows (a mark, a hole, a pulled thread), never a guess; [] when you see none.
  Wear made on purpose (washed, faded, distressed or ripped jeans, a raw hem) is a style, not damage:
  put it in "style" ({worn_styles}), not here
- "also_as": for a shirt that also works open as a layer over another shirt (an overshirt, a flannel,
  an open button-up, a shacket), "jacket"; for a jacket that also works on its own as the shirt (a
  light cardigan, an overshirt), "shirt"; else null (a T-shirt, a dress shirt, a hoodie, a coat, and
  anything that is not a shirt or jacket)
- "subkind": what sort of piece it is within its kind, one word from the list for its kind:
{subkinds}
  "other" when none of them fits; null for a belt or watch. Pick the closest word, not the widest:
  a sweatshirt is fleece-backed knit fabric (soft and fuzzy inside) with ribbed cuffs and hem, a jacket;
  a lighter knit pullover with a round neck is a "crewneck" (or a "long-sleeve-tee" when it is plain
  T-shirt fabric), a shirt, and a heavier knit one a "sweater"; a "quarter-zip" has a short zip at the
  neck, a "mock-neck" a short stand-up collar, a "turtleneck" a tall folded one; a "rugby" is a heavy
  long-sleeve polo with a sturdy collar; a "camp-collar" shirt has a flat open collar; "chambray" is
  light denim-looking cotton and a "linen-shirt" is linen; a "graphic-tee" has a printed picture or
  words, a "pocket-tee" a chest pocket, a "muscle-tee" no sleeves cut wide at the arms, and a
  "jersey" is a sports team shirt (only that: not a shirt made of jersey fabric). For pants: "khakis"
  are tan cotton twill pants, "chinos" the same cut in any color; "trousers" are tailored pants with a
  crease, "pleated-trousers" with pleats at the waist; "carpenter" pants have a hammer loop and tool
  pockets; "track-pants" are smooth nylon or polyester sports pants, often with side stripes,
  "joggers" are cuffed at the ankle, "sweatpants" are fleece-backed; "cargo-shorts", "chino-shorts"
  and "athletic-shorts" (light sports shorts) before "cargo" or plain "shorts", which is any other
  shorts. For shoes: "trainers" are gym or cross-training shoes (everyday lace-up sneakers stay
  "sneakers"), "running-shoes" are built for running; "high-tops" are sneakers over the ankle;
  "oxford-shoes" have closed lacing, a "derby" open lacing, "brogues" are dress shoes with punched
  holes; "boat-shoes" are leather moccasins with a lace around the top, "loafers" have no laces;
  "slides" are one strap over the toes with an open heel, "sandals" have straps around the foot;
  "desert-boots" are ankle suede boots with two or three eyelets, "hiking-boots" have a lugged sole
  and padded collar, "work-boots" a tall sturdy leather build, "boots" any other. For a jacket: a
  "vest" has no sleeves (a "puffer-vest" when padded); "puffer" is a thick padded coat, "quilted" a
  thin flat stitched one; a "windbreaker" is a thin light shell, a "rain-jacket" a waterproof one
  (often hooded with taped seams), a "softshell" a stretchy smooth shell with a soft inside; a
  "track-jacket" is a zip sports top with a stand collar and stripes, a "varsity" has wool body and
  leather sleeves or contrast snaps and a letter, a "bomber" a ribbed collar, cuffs and hem; a
  "shacket" is a heavy shirt worn as a jacket, an "overshirt" a lighter one; a "trucker" is a denim or
  cord jacket with chest pockets and waist tabs (else "denim-jacket"); a "chore-coat" is a boxy work jacket with patch pockets; a
  "harrington" is a short zip jacket with a checked lining; a "field-jacket" has four front pockets; an
  "anorak" pulls over the head; a "trench", "topcoat" or "peacoat" is a long or tailored coat, "coat"
  any other
- "cut": how the piece is made to sit, whatever its size on the user ("fit" is that): for a shirt, pants or
  jacket one of {clothes_cuts}; for shoes one of {shoe_cuts}; null for a belt or watch
- "style": a list of the styles it belongs to, from {styles} (other plain words are fine too){accessory_note}"""

ACCESSORY_NOTE = """

For a belt or a watch: "main_color" is the strap's or band's color (and the buckle's or case's
metal, such as "silver" or "gold", goes in "accent_colors"); "material" is the strap's or band's:
"leather", "canvas", "metal", "rubber", "nylon", ...; "formality" is how dressy it is (a canvas
belt or a sports watch 2-4, a plain leather belt 6, a thin dress belt or a dress watch 8-9).
"sleeves" and "collar" are "none", "wrinkles_easily" and "needs_undershirt" false, and "fit"
"unknown" unless they are wearing it and it plainly fits badly."""

UPLOADED = """He uploaded it as a {kind}: one of shirt,
pants, shoes, jacket, belt or watch (a jacket is an outer layer: hoodie, sweatshirt, coat, blazer, ...). Tag only
that piece, not the rest of what they are wearing."""
KIND_NOTE = "say what you see, even when it is not a {kind}"
UPLOADED_AUTO = """He added it without saying what kind of piece it
is: find the one piece the photo is about, one of shirt, pants, shoes, jacket, belt or watch (a jacket
is an outer layer: hoodie, sweatshirt, coat, blazer, ...), and tag only that piece, not the rest of what they is
wearing."""
KIND_NOTE_AUTO = 'or "unknown" when you cannot tell which piece the photo is about'
# F56: The user set the kind by hand, so it is fixed: Claude keeps it and names a subkind of that kind.
UPLOADED_HAND = """The user set its kind by hand: it is a {kind}, and that is fixed,
even if it looks like another kind to you (a sweatshirt or hoodie he calls a shirt stays a shirt). Tag only
that piece, not the rest of what he is wearing, and judge the other tags as for a {kind}."""
KIND_NOTE_HAND = 'always "{kind}": The user set it by hand; "subkind" must be one of the words for a {kind}'

JACKET_NOTE = """; for a jacket, warmth matters most:
  1 a light overshirt or windbreaker, 3 a hoodie or fleece, 5 a heavy winter coat"""

CLOSEUPS_NOTE = """

The first photo below is the whole photo; the other {count} are close-ups of it: full-resolution crops
of the middle of the same piece. Judge "pattern", the weave and "accent_colors" from the close-ups (a
fine plaid, check, herringbone or pinstripe can look solid from afar), and "material" from them too
(the weave, knit, nap or grain shows there). Look for "damage" in them too (a stain, a small hole,
pilling or fraying shows best there). Judge "main_color" from the whole photo. A close-up may
also show some of another piece or the background: ignore those parts."""

# Close-ups: full-resolution crops of the photo (centre, then above and below it), so fine detail
# Claude would lose when it shrinks the whole photo still shows. Pillow makes them; without it, or
# when a crop fails, tagging uses the whole photo only.
CLOSEUP_SIDE = 900  # pixels, at most; the side is also kept to at most 60% of the photo's short side
CLOSEUP_SHARE = 0.6
CLOSEUP_SPOTS = ((0.5, 0.5), (0.5, 0.3), (0.5, 0.7))  # centres, as fractions of width and height
SUEDE_OR_MESH = ("suede", "mesh")  # never ok_in_rain, whatever the reply says
LIGHT_MATERIALS = ("linen", "mesh")  # warmth at most LIGHT_MAX_WARMTH, whatever the reply says
LIGHT_MAX_WARMTH = 2

_slots = threading.BoundedSemaphore(MAX_AT_ONCE)
_running = set()  # (closet id, item id) being tagged now
_running_lock = threading.Lock()


# The item's tagging state

def prepare(closet):
    """Adds the tagging columns to items when missing, and marks tagging a restart cut off as failed."""
    with closet.lock, closet.conn:
        have = {row[1] for row in closet.conn.execute("PRAGMA table_info(items)")}
        for column in ("tagged_by", "tag_status", "tag_error", "hand_tags"):
            if column not in have:
                closet.conn.execute("ALTER TABLE items ADD COLUMN %s TEXT" % column)
        # Items the user changed before hand_tags existed: every tag they had then was his.
        for row in closet.conn.execute(
                "SELECT id, tags FROM items WHERE tagged_by = 'user' AND hand_tags IS NULL").fetchall():
            keys = sorted(json.loads(row[1] or "{}"))
            closet.conn.execute("UPDATE items SET hand_tags = ? WHERE id = ?", (json.dumps(keys), row[0]))
        closet.conn.execute(
            "UPDATE items SET tag_status = 'failed', tag_error = 'the server stopped while tagging; retag it' "
            "WHERE tag_status = 'tagging'")


def _set_state(closet, item_id, **fields):
    """Sets tagging columns (and tags, a dict) on the item; the item afterwards. Holds the closet's lock."""
    with closet.lock:
        closet.get_item(item_id)
        with closet.conn:
            for name, value in fields.items():
                if name in ("tags", "hand_tags"):
                    value = json.dumps(value)
                closet.conn.execute("UPDATE items SET %s = ? WHERE id = ?" % name, (value, item_id))
        return closet.get_item(item_id)


def set_kind(closet, item_id, kind):
    """The user sets the item's kind by hand (PATCH /items/ID {"kind": ...}); the item afterwards. The kind is
    his from then on (F56: "kind" joins hand_tags): no tagging run, Regrade or B9 move changes it."""
    if kind not in db.KINDS:
        raise db.Invalid("kind must be one of: " + ", ".join(db.KINDS))
    with closet.lock:
        item = closet.get_item(item_id)
        tags = dict(item["tags"] or {})
        hand = hand_keys(item) | {KIND}
        state = {"hand_tags": sorted(hand)}
        if KIND in tags and tags[KIND] != kind:  # the kind tag Claude gave says the kind the user set
            tags[KIND] = kind
            state["tags"] = tags
        # A tag the new kind cannot take is cleared; else the app's next PATCH of all tags is a 400.
        if tags.get(ALSO_AS) is not None and db.ALSO_AS_SLOTS.get(kind) != tags[ALSO_AS]:
            tags[ALSO_AS] = None
            state["tags"] = tags
        for key, fits in ((SUBKIND, subkind_fits), (CUT, lambda cut, k: cut in CUTS.get(k, ()))):
            if tags.get(key) is not None and not fits(tags[key], kind):
                tags[key] = None
                state["tags"] = tags
                if key in hand:  # the user's word was for the old kind: a Retag names one for the new kind
                    hand.discard(key)
                    state["hand_tags"] = sorted(hand)
        return _set_state(closet, item_id, kind=kind, **state)


def release_kind(closet, item_id):
    """The user gives the item's kind back to Claude (PATCH /items/ID {"kind": null}, F62): "kind" leaves
    hand_tags, so the next Retag, Regrade or B9 sweatshirt move may change it again. The kind itself and
    the other keys the user set stay as they are. The item afterwards."""
    with closet.lock:
        item = closet.get_item(item_id)
        hand = hand_keys(item)
        if KIND not in hand:
            return item
        return _set_state(closet, item_id, hand_tags=sorted(hand - {KIND}))


def hand_keys(item):
    """The tag keys the user set by hand on this item (a set)."""
    keys = item.get("hand_tags")
    if isinstance(keys, str):
        keys = json.loads(keys or "[]")
    return set(keys or ())


def hand_kind(item):
    """True when the user set the item's kind by hand (F56), so tagging keeps it."""
    return KIND in hand_keys(item) and item.get("kind") in db.KINDS


def changed_keys(before, after):
    """The tag keys a PATCH set: new in after, or with another value than before."""
    return {key for key, value in after.items() if key not in before or before[key] != value}


def mark_hand(closet, item_id, keys=()):
    """The user changed the tags: keys (tag names) are their from now on, beside the ones they set before, and no
    Claude result replaces them. Keys no longer in the tags drop out (a Retag fills those again).
    Call it after saving the tags, under the same hold of closet.lock (a re-entrant lock) as the save."""
    with closet.lock:
        item = closet.get_item(item_id)
        # "kind" stays his without a kind tag: it names the item's kind (set_kind), not only a tag.
        hand = sorted((hand_keys(item) | set(keys)) & (set(item["tags"]) | {KIND}))
        return _set_state(closet, item_id, tagged_by="user", tag_status="tagged", tag_error=None, hand_tags=hand)


# Checking Claude's reply

def _whole_1_to_5(value, key):
    return _whole_1_to(value, key, 5)


def _whole_1_to(value, key, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) \
            or not 1 <= value <= high:
        raise ValueError("%r must be a whole number from 1 to %d (got %r)" % (key, high, value))
    return int(value)


def _word(value, key):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%r must be a non-empty string (got %r)" % (key, value))
    return value.strip().lower()


def _words(value, key, allowed=None, empty_ok=True):
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError("%r must be a list of strings (got %r)" % (key, value))
    out = []
    for v in value:
        v = v.strip().lower()
        if allowed is not None and v not in allowed:
            raise ValueError("%r may only hold %s (got %r)" % (key, ", ".join(allowed), v))
        if v not in out:
            out.append(v)
    if not out and not empty_ok:
        raise ValueError("%r must not be empty" % key)
    return out


def _bool(value, key):
    if not isinstance(value, bool):
        raise ValueError("%r must be true or false (got %r)" % (key, value))
    return value


def _choice(value, key, allowed):
    value = _word(value, key)
    if value not in allowed:
        raise ValueError("%r must be one of %s (got %r)" % (key, ", ".join(allowed), value))
    return value


def _text(value, key, most):
    if not isinstance(value, str):
        raise ValueError("%r must be a string (got %r)" % (key, value))
    return " ".join(value.split())[:most]


def _flags(value):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("'flags' must be a list of short notes (got %r)" % (value,))
    out = []
    for v in value:
        v = " ".join(v.split())
        if len(v) > MAX_FLAG:
            raise ValueError("each flag must be at most %d characters (got %r)" % (MAX_FLAG, v))
        if v and v.lower() not in [o.lower() for o in out]:
            out.append(v)
    if len(out) > MAX_FLAGS:
        raise ValueError("at most %d flags" % MAX_FLAGS)
    return out


def check_damage(value):
    """The damage tag checked and tidied: DAMAGES words only, lower case, no repeats ("missing button" is
    "missing-button"). Raises ValueError saying what is wrong."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("'damage' must be a list of strings (got %r)" % (value,))
    for v in value:
        if _hyphened(v) in WORN_STYLES:
            raise ValueError("%r is a style, not damage: put it in 'style' (got 'damage' %r)" % (_hyphened(v), value))
    return _words(["-".join(re.split(r"[\s_-]+", v.strip())) for v in value], DAMAGE, allowed=DAMAGES)


def check_also_as(value, kind, strict=True):
    """The also_as tag checked: db.ALSO_AS_SLOTS[kind] ("jacket" for a shirt, "shirt" for a jacket) or
    None (null, "", "none"). A value the kind cannot take raises ValueError when strict (the user's PATCH);
    from Claude (strict False) it reads as None, so a pants item never gets one."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("%r must be a string or null (got %r)" % (ALSO_AS, value))
    word = value.strip().lower()
    if word in ("", "none", "null"):
        return None
    if word not in db.ALSO_AS_SLOTS:
        raise ValueError("%r must be \"jacket\" (on a shirt), \"shirt\" (on a jacket) or null (got %r)"
                         % (ALSO_AS, value))
    if db.ALSO_AS_SLOTS.get(kind) != word:
        if strict:
            raise ValueError("%r may only be \"jacket\" on a shirt or \"shirt\" on a jacket (this item is a %s)"
                             % (ALSO_AS, kind))
        return None
    return word


def _hyphened(value):
    """A word lower-cased, with spaces and underscores made hyphens ("Button Down" is "button-down")."""
    return "-".join(re.split(r"[\s_-]+", value.strip().lower()))


def subkind_fits(subkind, kind):
    """True when an item of this kind may have this subkind: a word from SUBKINDS[kind], or "other" when
    the kind has a list (a belt or watch has none)."""
    words = SUBKINDS.get(kind, ())
    return bool(words) and (subkind == OTHER_SUBKIND or subkind in words)


def outer_layer(subkind):
    """True when a subkind word names an outer layer worn over a shirt (db.OUTER_LAYER_SUBKINDS: a
    sweatshirt or hoodie), which is a jacket (B9)."""
    return isinstance(subkind, str) and _hyphened(subkind) in db.OUTER_LAYER_SUBKINDS


def check_subkind(value, kind, strict=True):
    """The subkind tag checked: a word from SUBKINDS[kind] or "other" (spaces become hyphens), or None
    (null, "", "none"). A word the kind does not list raises ValueError when strict (the user's PATCH); from
    Claude (strict False) it reads as "other", and as None when the kind has no list (a belt, a watch,
    an unknown kind)."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("%r must be a string or null (got %r)" % (SUBKIND, value))
    word = _hyphened(value)
    if word in ("", "none", "null"):
        return None
    if subkind_fits(word, kind):
        return word
    if strict:
        if not SUBKINDS.get(kind):
            raise ValueError("%r must be null on a %s" % (SUBKIND, kind))
        raise ValueError("%r on a %s must be one of %s (got %r)"
                         % (SUBKIND, kind, ", ".join(SUBKINDS[kind] + (OTHER_SUBKIND,)), value))
    return OTHER_SUBKIND if SUBKINDS.get(kind) else None


def check_cut(value, kind, strict=True):
    """The cut tag checked: a word from CUTS[kind], or None (null, "", "none"). A word the kind does not
    list raises ValueError when strict (the user's PATCH); from Claude (strict False) it reads as None."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("%r must be a string or null (got %r)" % (CUT, value))
    word = _hyphened(value)
    if word in ("", "none", "null"):
        return None
    if word in CUTS.get(kind, ()):
        return word
    if strict:
        if not CUTS.get(kind):
            raise ValueError("%r must be null on a %s" % (CUT, kind))
        raise ValueError("%r on a %s must be one of %s (got %r)" % (CUT, kind, ", ".join(CUTS[kind]), value))
    return None


def check_style(value):
    """The style tag checked and tidied: a list of short words (STYLES or others), lower case, spaces made
    hyphens ("smart casual" is "smart-casual"), no repeats; null reads as []. Raises ValueError."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("%r must be a list of strings (got %r)" % (STYLE, value))
    out = []
    for v in value:
        word = _hyphened(v)
        if len(word) > MAX_STYLE:
            raise ValueError("each %r word must be at most %d characters (got %r)" % (STYLE, MAX_STYLE, v))
        if word and word not in out:
            out.append(word)
    if len(out) > MAX_STYLES:
        raise ValueError("at most %d %r words" % (MAX_STYLES, STYLE))
    return out


def check_new_tags(tags, kind):
    """F19's tags (NEW_KEYS) from tags, checked and tidied; only the keys tags has. kind is the item's kind."""
    out = {}
    checks = {
        "fit": lambda v: _choice(v, "fit", FITS),
        "material": lambda v: _word(v, "material"),
        "print": lambda v: _choice(v, "print", PRINTS),
        "print_text": lambda v: _text(v, "print_text", MAX_PRINT_TEXT),
        "print_ok_for": lambda v: _words(v, "print_ok_for"),
        "sleeves": lambda v: _choice(v, "sleeves", SLEEVES),
        "collar": lambda v: _choice(v, "collar", COLLARS),
        "wrinkles_easily": lambda v: _bool(v, "wrinkles_easily"),
        "needs_undershirt": lambda v: _bool(v, "needs_undershirt"),
    }
    for key in NEW_KEYS:
        if key in tags:
            out[key] = checks[key](tags[key])
    if out.get("print") == "none":
        out["print_text"], out["print_ok_for"] = "", []
    if kind in NO_SLEEVES_OR_COLLAR:
        for key in ("sleeves", "collar"):
            if key in out:
                out[key] = "none"
    return out


def check_hand_tags(tags, kind):
    """Tags the user sends with PATCH /items/ID: F19's tags and their flags are checked and tidied (null clears
    one and stays his); the other keys are kept as sent. Raises db.Invalid saying what is wrong."""
    if not isinstance(tags, dict):
        raise db.Invalid("tags must be a JSON object")
    try:
        given = {k: v for k, v in tags.items() if k in NEW_KEYS and v is not None}
        out = dict(tags)
        out.update(check_new_tags(given, kind))
        if tags.get(FLAGS) is not None:
            out[FLAGS] = _flags(tags[FLAGS])
        if tags.get(DAMAGE) is not None:
            out[DAMAGE] = check_damage(tags[DAMAGE])
        if tags.get(ALSO_AS) is not None:
            out[ALSO_AS] = check_also_as(tags[ALSO_AS], kind)
        if tags.get(SUBKIND) is not None:
            out[SUBKIND] = check_subkind(tags[SUBKIND], kind)
        if tags.get(CUT) is not None:
            out[CUT] = check_cut(tags[CUT], kind)
        if tags.get(STYLE) is not None:
            out[STYLE] = check_style(tags[STYLE])
    except ValueError as e:
        raise db.Invalid(str(e))
    return out


def check_tags(reply, item_kind=None, kind_fixed=False):
    """The tags from Claude's reply, checked and tidied (lower case, only TAG_KEYS).
    "kind" may be "unknown" (Claude cannot tell) only when item_kind is "unknown" (a kind=auto item).
    kind_fixed (F56: The user set item_kind by hand): the tags are for item_kind, whatever kind Claude names,
    and its subkind, cut and also_as are read against item_kind.
    Raises ValueError saying what is wrong; claude.Job sends that back to Claude once."""
    kind = _word(reply["kind"], "kind")
    kinds = db.ITEM_KINDS if item_kind == db.UNKNOWN_KIND else db.KINDS
    if kind not in kinds:
        raise ValueError("'kind' must be one of %s (got %r)" % (", ".join(kinds), kind))
    if kind_fixed and item_kind in db.KINDS:
        if kind != item_kind:
            log.info("Claude calls a %s a %s; the user set its kind by hand, so it stays", item_kind, kind)
        kind = item_kind
    tags = {
        "kind": kind,
        "main_color": _word(reply["main_color"], "main_color"),
        "accent_colors": _words(reply["accent_colors"], "accent_colors"),
        "neutral": _bool(reply["neutral"], "neutral"),
        "pattern": _word(reply["pattern"], "pattern"),
        "formality": _whole_1_to(reply["formality"], "formality", db.FORMALITY_MAX),
        "seasons": _words(reply["seasons"], "seasons", allowed=SEASONS, empty_ok=False),
        "vibes": _words(reply["vibes"], "vibes", empty_ok=False),
    }
    tags.update(check_new_tags({key: reply[key] for key in NEW_KEYS}, kind))
    tags[DAMAGE] = check_damage(reply.get(DAMAGE, []))
    # The subkind is checked against the item's kind (the one it keeps), or Claude's for kind=auto.
    slot = item_kind if item_kind in db.KINDS else kind
    if (not kind_fixed and slot in db.ALSO_AS_SLOTS and kind in db.ALSO_AS_SLOTS
            and outer_layer(reply.get(SUBKIND))):
        # B9: a sweatshirt or hoodie is a layer, so a jacket, whether it came as a shirt or Claude says shirt;
        # tag_item() moves a shirt item to the jacket kind.
        slot = kind = tags["kind"] = "jacket"
    tags[ALSO_AS] = check_also_as(reply.get(ALSO_AS), kind, strict=False)
    tags[SUBKIND] = check_subkind(reply.get(SUBKIND), slot, strict=False)
    tags[CUT] = check_cut(reply.get(CUT), slot, strict=False)
    tags[STYLE] = check_style(reply.get(STYLE))
    if kind in ACCESSORY_KINDS:  # no warmth or rain tags: a belt or watch counts toward neither
        tags["wrinkles_easily"] = tags["needs_undershirt"] = False
        return tags
    missing = [k for k in CLOTHES_ONLY_KEYS if k not in reply]
    if missing:
        raise ValueError("the JSON object is missing %s (only a belt or watch leaves them out)"
                         % ", ".join(repr(k) for k in missing))
    tags["warmth"] = _whole_1_to_5(reply["warmth"], "warmth")
    tags["ok_in_rain"] = _bool(reply["ok_in_rain"], "ok_in_rain")
    material = set(re.split(r"[^a-z]+", tags["material"]))
    if material & set(SUEDE_OR_MESH):  # rain spoils suede and soaks through mesh
        tags["ok_in_rain"] = False
    if material & set(LIGHT_MATERIALS):  # linen and mesh are for warm days
        tags["warmth"] = min(tags["warmth"], LIGHT_MAX_WARMTH)
    return tags


def closeups_dir(closet, item_id):
    """The folder an item's close-ups are saved in while it is tagged (beside the claude jobs)."""
    return os.path.join(closet.data_dir, "jobs", "closeups", "item-%d" % item_id)


def closeup_boxes(width, height):
    """The (left, top, right, bottom) pixel boxes of the close-ups of a width x height photo: squares of
    at most CLOSEUP_SIDE pixels around CLOSEUP_SPOTS, kept inside the photo, no two the same."""
    side = min(CLOSEUP_SIDE, int(min(width, height) * CLOSEUP_SHARE))
    if side < 1:
        return []
    boxes = []
    for fx, fy in CLOSEUP_SPOTS:
        left = min(max(int(width * fx) - side // 2, 0), width - side)
        top = min(max(int(height * fy) - side // 2, 0), height - side)
        box = (left, top, left + side, top + side)
        if box not in boxes:
            boxes.append(box)
    return boxes


def make_closeups(closet, item):
    """Saves the close-ups of the item's photo and returns their paths: full-resolution crops, never
    scaled down. Returns [] (tagging then uses the whole photo only) when Pillow is missing or the photo
    cannot be cropped."""
    folder = closeups_dir(closet, item["id"])
    try:
        from PIL import Image, ImageOps
        with Image.open(os.path.join(closet.photos_dir, item["photo"])) as photo:
            photo = ImageOps.exif_transpose(photo).convert("RGB")  # upright, as Claude sees the photo
            boxes = closeup_boxes(*photo.size)
            os.makedirs(folder, exist_ok=True)
            paths = []
            for n, box in enumerate(boxes, 1):
                path = os.path.join(folder, "closeup-%d.jpg" % n)
                photo.crop(box).save(path, "JPEG", quality=95)
                paths.append(path)
        return paths
    except Exception as e:  # no Pillow, an unreadable photo, a full disk: tag from the whole photo
        log.warning("item %s: no close-ups, tagging from the whole photo only: %s", item["id"], e)
        remove_closeups(closet, item["id"])
        return []


def remove_closeups(closet, item_id):
    """Deletes the item's close-ups once its tagging has ended."""
    folder = closeups_dir(closet, item_id)
    try:
        for name in os.listdir(folder):
            os.remove(os.path.join(folder, name))
        os.rmdir(folder)
    except OSError:
        pass


def _quoted(words):
    return ", ".join('"%s"' % w for w in words)


def subkinds_note():
    """The prompt's lines that list the subkinds of each kind that has some."""
    return "\n".join("  for a %s: %s" % (kind, ", ".join('"%s"' % w for w in words))
                     for kind, words in SUBKINDS.items() if words)


def make_job(closet, item, closeups=()):
    """The claude.Job that tags this item's photo; closeups are paths from make_closeups(), sent after
    the whole photo."""
    auto = item["kind"] == db.UNKNOWN_KIND
    fixed = hand_kind(item)
    if auto:
        uploaded, kind_note = UPLOADED_AUTO, KIND_NOTE_AUTO
    else:
        uploaded, kind_note = (UPLOADED_HAND, KIND_NOTE_HAND) if fixed else (UPLOADED, KIND_NOTE)
        uploaded, kind_note = uploaded.format(kind=item["kind"]), kind_note.format(kind=item["kind"])
    prompt = PROMPT.format(uploaded=uploaded, kind_note=kind_note,
                           closeups=CLOSEUPS_NOTE.format(count=len(closeups)) if closeups else "",
                           vibes=", ".join('"%s"' % v for v in VIBES),
                           warmth_note=JACKET_NOTE if item["kind"] == "jacket" else "",
                           accessory_note=ACCESSORY_NOTE if auto or item["kind"] in ACCESSORY_KINDS else "",
                           materials=", ".join(MATERIALS[:9]), max_print_text=MAX_PRINT_TEXT,
                           damages=", ".join('"%s"' % d for d in DAMAGES),
                           real_damages=", ".join(REAL_DAMAGES), worn_styles=_quoted(WORN_STYLES),
                           subkinds=subkinds_note(), clothes_cuts=_quoted(CLOTHES_CUTS),
                           shoe_cuts=_quoted(CUTS["shoes"]), styles=_quoted(STYLES),
                           formality_scale=FORMALITY_SCALE, shoe_formality=SHOE_FORMALITY)
    images = [os.path.join(closet.photos_dir, item["photo"])] + list(closeups)
    return claude.Job(prompt, images=images, required=REPLY_KEYS,
                      check=lambda reply: check_tags(reply, item["kind"], fixed),
                      folder=os.path.join(closet.data_dir, "jobs"), timeout=TAG_TIMEOUT,
                      model=TAG_MODEL, effort=TAG_EFFORT)


# Tagging

def tag_item(closet, item_id):
    """Tags one item now (blocking): runs Claude on its photo and saves the result. Returns the item,
    or None when it was deleted meanwhile. A failed run leaves the tags as they were, with
    tag_status "failed" and the reason in tag_error."""
    try:
        item = closet.get_item(item_id)
    except db.NotFound:
        return None
    try:
        try:
            tags = check_tags(make_job(closet, item, make_closeups(closet, item)).run(), item["kind"],
                              hand_kind(item))
        finally:
            remove_closeups(closet, item_id)
    except Exception as e:  # ClaudeError, a missing claude program, a photo gone: all leave it untagged
        log.warning("tagging item %s failed: %s", item_id, e)
        try:
            return _set_state(closet, item_id, tag_status="failed", tag_error=str(e) or type(e).__name__)
        except db.NotFound:
            return None
    if tags["kind"] != item["kind"] and item["kind"] != db.UNKNOWN_KIND:
        log.warning("item %s was uploaded as a %s but Claude sees a %s", item_id, item["kind"], tags["kind"])
    with closet.lock:  # read and write under one lock, so a PATCH by the user cannot land in between
        try:
            current = closet.get_item(item_id)
        except db.NotFound:
            return None
        state = {}
        if current["kind"] == db.UNKNOWN_KIND and tags["kind"] in db.KINDS:  # kind=auto: Claude names it
            state["kind"] = tags["kind"]
        merged = merge(current, tags)
        if hand_kind(current):  # F56: The user's kind stays, whatever this run (or one started before it) says
            state.pop("kind", None)
            merged[KIND] = current["kind"]
            if current["kind"] != item["kind"]:  # he set it while Claude looked: drop words for the old kind
                if merged.get(SUBKIND) is not None and not subkind_fits(merged[SUBKIND], current["kind"]):
                    merged[SUBKIND] = None
                if merged.get(CUT) is not None and merged[CUT] not in CUTS.get(current["kind"], ()):
                    merged[CUT] = None
                if merged.get(ALSO_AS) is not None and db.ALSO_AS_SLOTS.get(current["kind"]) != merged[ALSO_AS]:
                    merged[ALSO_AS] = None
        elif current["kind"] == "shirt" and outer_layer(merged.get(SUBKIND)):
            # B9: a sweatshirt or hoodie uploaded as a shirt is a jacket, worn over a shirt (the user's own subkind
            # wins: one they set to "sweater" keeps it a shirt). A jacket's also_as may only name the shirt slot.
            state["kind"] = "jacket"
            if merged.get(ALSO_AS) == "jacket":
                merged[ALSO_AS] = None
        return _set_state(closet, item_id, tags=merged, tag_status="tagged", tag_error=None,
                          tagged_by="user" if current["tagged_by"] == "user" else "claude", **state)


def merge(item, tags):
    """Claude's new tags for the item, with the user's hand-set tags (and keys Claude never gives, like his
    flags) kept as they are."""
    hand = hand_keys(item)
    merged = dict(tags)
    for key, value in (item.get("tags") or {}).items():
        if key in hand or key not in TAG_KEYS:
            merged[key] = value
    return merged


def enabled():
    """False when OUTFIT_BUDDY_TAGGING is "off": uploads and retags then start no claude run."""
    return os.environ.get("OUTFIT_BUDDY_TAGGING", "").strip().lower() != "off"


def start(closet, item_id):
    """Tags the item in a background thread; returns the thread, or None when it is already being
    tagged or tagging is off."""
    if not enabled():
        return None
    key = (id(closet), item_id)
    with _running_lock:
        if key in _running:
            return None
        _running.add(key)
    try:
        _set_state(closet, item_id, tag_status="tagging", tag_error=None)
    except Exception:
        with _running_lock:
            _running.discard(key)
        raise

    def work():
        try:
            with _slots:
                tag_item(closet, item_id)
        except Exception:
            log.exception("tagging item %s broke", item_id)
        finally:
            with _running_lock:
                _running.discard(key)

    thread = threading.Thread(target=work, name="tag-item-%s" % item_id, daemon=True)
    thread.start()
    return thread


# Routes

def post_retag(req):
    """POST /items/ID/retag: tag the item again in the background. 202 with the item."""
    item_id = int(req.params["id"])
    req.closet.get_item(item_id)  # 404 when there is no such item
    if not enabled():
        raise app.ApiError(503, "tagging is off on this server (OUTFIT_BUDDY_TAGGING=off)")
    start(req.closet, item_id)
    return 202, req.closet.get_item(item_id)


def post_retag_kind(req):
    """POST /items/retag {"kind": KIND}: Regrade: tag every item of that kind again in the background
    (retired ones are left as they are). Hand-set tags are kept, as with one item's retag. 202 with
    {"kind", "queued": the ids, "items": those items}; an item already being tagged is listed too (its run
    goes on, and none is started twice)."""
    kind = req.json_object().get("kind")
    if kind not in db.KINDS:
        raise app.ApiError(400, "kind must be one of: " + ", ".join(db.KINDS))
    if not enabled():
        raise app.ApiError(503, "tagging is off on this server (OUTFIT_BUDDY_TAGGING=off)")
    ids = [item["id"] for item in req.closet.list_items(kind=kind) if item["status"] != "retired"]
    items = []
    for item_id in ids:
        try:
            start(req.closet, item_id)  # one already being tagged is not started twice
            items.append(req.closet.get_item(item_id))
        except db.NotFound:  # deleted meanwhile
            pass
    return 202, {"kind": kind, "queued": [it["id"] for it in items], "items": items}


def get_kinds(req):
    """GET /kinds: the kinds an item may have, and each kind's subkinds (ending in "other"; [] for a kind
    with none), each kind's cuts ([] for a belt or watch) and the style words, so the app need not copy
    the lists."""
    return 200, {"kinds": list(db.KINDS),
                 "subkinds": {kind: list(SUBKINDS[kind]) + [OTHER_SUBKIND] if SUBKINDS[kind] else []
                              for kind in db.KINDS},
                 "cuts": {kind: list(CUTS.get(kind, ())) for kind in db.KINDS},
                 "styles": list(STYLES)}


app.register("POST", app.ITEM_PATH + "/retag", post_retag)
app.register("POST", "/items/retag", post_retag_kind)
app.register("GET", "/kinds", get_kinds)
