"""The outfit picker: Claude Code picks an outfit for a vibe, and rules.py checks it (PLAN.md 'Picking').

pick() builds one prompt for claude.py with:
  - the vibe (a preset from VIBES or the user's own words),
  - the closet as JSON: every available item's tags, days since worn, and whether its kind's repeat
    window lets it be worn today (no photos),
  - the weather target from weather.py, each kind's repeat window, the last 7 days worn,
  - liked outfits, recent dislikes, saved rules and preference notes,
  - the color rules (COLOR_RULES) and when a jacket is wanted,
  - the style rules (STYLE_RULES): the formality the vibe wants (formality_range(): VIBE_FORMALITY for a
    preset, FORMALITY_WORDS for the user's own words, on the 1-10 tag) with every piece within two steps of the others, a
    balanced cut, one style family, materials for each other and the season, shoes setting the level and
    a belt matching them. These are asked of Claude, not checked by the server, but for one rule (B13):
    a vibe whose range tops out at DRESS_SHOES_TOP or below takes no dress shoes (dress_shoes_broken()).
    B14: a piece above the vibe's top is sent back when the closet has one in range for that slot
    (too_formal_broken()); a vibe topping out at DRESS_SHOES_TOP or below takes no button-down, oxford or
    dress shirt when another shirt in range can be worn (dressy_shirt_broken()); a vibe whose range starts
    at TEE_LOW or below has a tee in one of its three outfits (tee_broken(), with the variety rules).
    Pants with belt loops take a belt when the closet has one (F64, belt_broken()).

Pieces whose fit tag is not good are left out (leave_out()) unless no outfit is possible without them,
and pieces whose print is not for the vibe (print_ok_for) are left out; the prompt asks Claude to
follow the user's flags and to mention wrinkles_easily and needs_undershirt in the why. The damage tag is only a
marker for the user: it never changes a pick and is not shown to Claude (closet_json() drops it).

A piece with the also_as tag (db.also_as(): a shirt that is also a layer, or a jacket also worn as the
shirt) may fill that other slot (slot_view()), never both slots of one outfit, and keeps the repeat
window of the slot it was worn in (also_as_broken()).

Claude answers {shirt, pants, shoes, jacket (or null), why, alternates: [2 more like it]}. Every pick is
checked with rules.check(), plus one picker rule: a jacket when the weather needs a layer or the vibe
calls for one on a day that is not hot, and the closet has one; and the fashion rules (fashion.py: the
REQUIRED rules of docs/fashion-rules.md, all in the prompt as FASHION_RULES, 1-7 also checked). When any pick breaks a rule (or fewer
than 3 different valid outfits came back), the broken rules go back to Claude and it picks again, up to
MAX_RETRIES times. The three outfits shown together are three different looks (F50, VARIETY_NOTE asks
for one dressed up, one everyday, one relaxed): variety_broken() sends a set back when two share shoes,
or all three shirts are one subkind, while the closet has other pieces for the vibe. A reply whose own
three outfits keep every rule is shown as it is. Else Claude's first valid main pick is shown, else the
best valid outfit seen (the one of pieces not worn in the longest, rules.freshness_score()), with up to 2
other valid outfits as alternates, varied ones first (varied_pick()); with none valid, pick() raises
NoValidOutfit. The OPTIONAL fashion rules 11-17 (SOFT_RULES) are in the prompt to weigh, not checked:
Claude marks each one for every outfit (soft_marks(): met, not met or can't tell, with a short reason); a
shown outfit missing a mark is asked again like a broken rule, within MAX_RETRIES, then shown with the
marks it has (never an error). Of the outfits shown, the one meeting the most optional rules is the main
pick (soft_rules.py: the server's own marks for rules 13, 15 and 16 from tags, Claude's for the rest; a
tie keeps Claude's order). Each pick is one claude.Job, which itself
asks once more when a reply is not usable JSON, so a pick is 1 to 6 claude runs.

The user's chosen pieces (POST /outfits "with": item ids, at most one per kind) are in every outfit of the
pick: the prompt asks Claude to build around them, a pick that drops one is sent back (chosen_broken()),
and a chosen piece is never left out (fit, print) and may be worn inside its repeat window. A
chosen jacket makes every outfit take that jacket. The saved outfit keeps "with", so feedback's fresh
pick keeps the same pieces.

So a reroll is not the same outfit again, the prompt lists the outfits shown for the same vibe lately
(recent_outfits(): up to RECENT_MAX different ones from the last RECENT_HOURS, main picks and alternates)
and asks for a clearly different one, changing at least two of shirt, pants, shoes, jacket (RECENT_NOTE).
This is asked of Claude, not checked: the hard rules and the chosen pieces come first. The closet is also
listed in a new random order on each prompt, and a reroll adds one random style direction (DIRECTIONS).

Each outfit shown (the main one and each alternate) is saved in the outfits table (added here, so
db.py stays as it is) with an id that feedback can name. POST /outfits {vibe, with} is the route.
"""

import json
import logging
import os
import random
import re
from datetime import date, datetime, timedelta

from . import app, claude, db, fashion, rules, soft_rules, tagging, weather

log = logging.getLogger("outfit_buddy.picker")

# Presets in the app's order (casual ones first, dressy last; F51); any other words are fine too.
VIBES = ("casual", "laid-back", "lounge", "outdoors", "gym", "athletic", "school", "night out",
         "smart casual", "work", "date night", "semi-formal", "church", "formal")
# The formality (the 1-10 tag, tagging.FORMALITY_SCALE) each preset wants, as (low, high): the prompt asks
# for pieces in this range. Each range starts low enough to take pieces still on their old 1-5 tag, moved
# to x*2-1 (db.old_formality()) until a Retag. Casual (B7) starts at 1: plain tees were tagged 1 on the
# old scale and stay 1 until a Retag, and casual takes them as well as newly tagged tees (3-4), polos (5) and casual button-ups (6).
VIBE_FORMALITY = {"athletic": (1, 2), "gym": (1, 2), "casual": (1, 6), "school": (3, 6), "date night": (5, 7),
                  "semi-formal": (5, 8), "church": (7, 8), "formal": (9, 10),
                  # F51: lounge is a tee and sweats, laid-back a plain tee and jeans, outdoors a hike or the yard
                  "lounge": (1, 3), "laid-back": (3, 5), "outdoors": (2, 5), "night out": (4, 7),
                  "smart casual": (5, 7), "work": (5, 7)}
# Words in the user's own vibe that give a formality, tried in this order (whole words; "semi-formal" before
# "formal"). A vibe naming none of them leaves the level to Claude.
FORMALITY_WORDS = (("semi-formal", (5, 8)), ("semi formal", (5, 8)), ("smart casual", (5, 7)),
                   ("black tie", (9, 10)), ("formal", (9, 10)), ("wedding", (7, 10)), ("funeral", (7, 10)),
                   ("interview", (7, 8)), ("church", (7, 8)), ("date", (5, 7)), ("dinner", (5, 7)),
                   ("night out", (4, 7)), ("laid-back", (3, 5)), ("laid back", (3, 5)),
                   ("outdoors", (2, 5)), ("yard", (2, 5)),
                   ("work out", (1, 2)), ("working out", (1, 2)), ("work", (5, 7)), ("office", (5, 7)),
                   ("school", (3, 6)), ("class", (3, 6)),
                   ("casual", (1, 6)), ("gym", (1, 2)), ("athletic", (1, 2)), ("workout", (1, 2)),
                   ("running", (1, 2)), ("hike", (1, 4)), ("lounge", (1, 3)))
DRESSY_WORDS = ("church", "date", "formal", "wedding", "dinner", "interview", "funeral", "dressy")
JACKET_WORDS = ("church", "formal", "wedding", "interview", "funeral")  # vibes that call for a jacket
MAX_VIBE = 200  # characters
MAX_RETRIES = 2  # times broken rules go back to Claude after the first pick
ALTERNATES = 2
LAST_DAYS = 7  # days of wears the prompt lists
PICK_TIMEOUT = 90  # seconds one claude run may take (a real pick took about 20 s)
HOT_TOP = 2  # a weather warmth target topping out here is a hot day: a jacket vibe takes no jacket
COLD_LOW = 4  # a weather warmth target starting here counts as cold: it needs a layer
SET_ASIDE = "set aside for this pick"  # the status a pick gives pieces feedback asked to leave out
DISLIKE_PENALTY = 100  # freshness points a pairing disliked many times can lose (fallback choice only)

NOT_AGAIN_NOTE = """The user just gave feedback on this outfit, so don't pick it again: {outfits}."""

RECENT_MAX = 10  # different outfits of one vibe the next prompt lists as already suggested
RECENT_HOURS = 4  # how long a suggested outfit counts as recent
RECENT_NOTE = """Already suggested for this vibe in the last few hours (newest first): {outfits}. The user asked \
again, so give a clearly different outfit: the main pick and each alternate should change at least two of \
shirt, pants, shoes, jacket from every one of these. The hard rules above and the user's chosen pieces still \
come first: keep them even when that means repeating a piece."""

# Rerolls, part 2: the closet's pieces are listed in a new order on each prompt (shuffled_closet()), and
# a reroll (an outfit was suggested for the vibe lately) adds one style direction picked at random, so
# Claude does not settle on the same outfit. RANDOM is replaced by a seeded one in tests.
RANDOM = random.Random()
DIRECTION_NOTE = "Style direction for this reroll: {direction}. Follow it only as far as the rules above allow."
DIRECTIONS = (
    "lean on contrast: pair a light piece with a dark one",
    "build the outfit around the shoes",
    "try a piece not worn lately",
    "go tonal but textured: close colors in different materials",
    "let one piece with color or pattern lead and keep the rest quiet",
    "go a step dressier than last time, within the vibe's formality",
    "go a step more relaxed than last time, within the vibe's formality",
    "change the pants first and build the rest around them",
)


def shuffled_closet(closet, rng=None):
    """A copy of the closet list in a random order."""
    out = list(closet)
    (rng or RANDOM).shuffle(out)
    return out


def direction_text(rng=None):
    """The reroll's style direction line, one of DIRECTIONS at random."""
    return DIRECTION_NOTE.format(direction=(rng or RANDOM).choice(DIRECTIONS))

CHOSEN_NOTE = """Build around the user's chosen pieces: The user chose {pieces} to wear. Put every one of them in the \
main pick and in every alternate, in its own slot (or the slot its "also_as" names), and pick the rest to go \
with them (colors, formality, cut, style, materials). They can be worn today even inside their repeat \
window, and say in "why" how the outfit is built around them. An outfit without one is sent back."""
MAX_CHOSEN = len(rules.KINDS)  # at most one chosen piece per kind

COLOR_RULES = """Color rules:
- At most one bold color or pattern per outfit; the rest should be quiet.
- Neutrals (black, white, grey, navy, tan, beige, denim, brown) go with anything.
- No two clashing patterns (e.g. plaid with stripes, or two busy prints).
- For dressy vibes, the shoes match the pants or are darker than them.
- For church: browns with browns and blacks with blacks (belt-and-shoes thinking: don't mix brown \
and black leather), nothing loud.
- A jacket has to go with the colors of the rest, like any other piece."""

STYLE_RULES = """Style rules (how the pieces go together):
- Formality: {formality}
- Every piece (shirt, pants, shoes, jacket, belt, watch) within two steps of the others on the 1-10 \
"formality" tag: no 2 beside a 5.
- Balance the cut ("cut" tag): a relaxed or oversized top with slim or regular pants, or a slim top with \
relaxed pants; not baggy on baggy (relaxed or oversized top and pants) unless the pieces are "streetwear" \
in their "style" tag.
- One style family: the pieces share a "style" word or sit next to each other (athletic with casual, \
casual with streetwear, outdoor, workwear, preppy or classic, classic with preppy or smart-casual, \
smart-casual with dressy, dressy with formal). No hoodie or joggers \
with dress shoes, no blazer with running shoes.
- Materials that suit each other and the season ("material", "seasons"): wool, flannel, corduroy and \
fleece for cold days, linen and light cotton for hot ones; no linen with a heavy wool coat, no mesh \
or athletic nylon with dressy pieces; pick pieces whose "seasons" include today's season.
- The shoes set the outfit's level: pick them first for the vibe, then the rest to match their formality \
and style ("cut": "sleek" shoes are dressier, "chunky" ones more casual).
- The belt matches the shoes: brown leather with brown shoes, black with black, a casual canvas or \
woven belt with sneakers.
- Use every tag: colors ("main_color", "accent_colors", "neutral"), "pattern", "material", \
"formality", "cut", "style", "fit", "sleeves", "collar", "seasons", "vibes" and the user's "flags"."""

PROMPT = """You pick today's outfit for the user from their real closet, for Outfit Buddy.

Who the user is: {who}

The vibe: {vibe}{dressy}{chosen}

{color_rules}

{style_rules}

{fashion_rules}

{soft_rules}

Season: {season}. Weather today: {weather}

Jacket: {jacket_note}

Belt and watch: {accessory_note}

Hard rules the server checks (a pick that breaks one is sent back):
- Use only ids from the closet below, each in its own kind (a shirt id as "shirt", ...), or in the slot \
its "also_as" tag names; never one id in two slots.
- Only items in the closet below can be worn (the laundry and put-away items are left out).
- Each kind has a repeat window in days: a piece worn within its kind's window can't be picked. \
Windows: {windows}. 0 means any day. Items marked "can_wear_today": false are inside their window \
(for a piece with "also_as", the window of the slot it was worn in).
- Not the same full outfit as the last one worn, and not the same full outfit as any worn in the last \
{full_days} days. Full outfits worn in the last {full_days} days: {full_worn}.
- The outfit's warmth (1-5, the shirt and pants averaged, a jacket adds to it) must be in the weather's \
warmth range.
- On a rainy day, no shoes with "ok_in_rain": false.
- Saved never-pair rules below can't be broken.

Item notes in the tags: "flags" are the user's own notes on a piece (e.g. "itchy", "only with boots"): follow \
them. A piece with "wrinkles_easily": true may need ironing or steaming, so say so in "why" when you pick \
it; with "needs_undershirt": true, say it wants a shirt under it. "print_text" is what is printed on it. \
"also_as": "jacket" on a shirt means it also works open as a layer (an overshirt, a flannel): it may be the "jacket", over a different shirt; "also_as": "shirt" on a \
jacket (a light cardigan) means it may be the "shirt". Such a piece fills one slot of an outfit, never both.
A "sweatshirt" or "hoodie" (its "subkind") is a layer: it is only ever the "jacket", always over a separate \
shirt (a tee, a henley, a long-sleeve) as the "shirt".

Prefer items that haven't been worn in a while ("days_since_worn"; null means never worn) when they fit \
the vibe and the weather, mostly shirts and jackets. Say so in "why" when it is a reason (e.g. "haven't \
worn the green flannel in 3 weeks").

Last {last_days} days worn (newest first, item ids):
{last_worn}

Outfits the user liked (use these pairings as a guide to their taste):
{likes}

Recent dislikes (avoid these outfits and pairings):
{dislikes}

Saved rules and preference notes:
{saved}

The closet (available items only; tags only):
{closet}

Reply with a JSON object with these keys:
- "shirt", "pants", "shoes": item ids (numbers)
- "jacket": an item id, or null for no jacket
- "belt", "watch": an item id each, or null for none (a belt is required only with belt-loop pants, as below)
- "why": one or two plain sentences for the user: why these go together for the vibe and the weather, \
naming the details you used (the colors, the formality, the cut, the style, the materials, the shoes \
and belt), e.g. "the slim navy chinos balance the relaxed flannel, and the brown boots and belt keep \
it smart-casual\"
{soft_reply_key}
- "alternates": a list of {alternates} more outfits, each an object with the same keys \
("shirt", "pants", "shoes", "jacket", "belt", "watch", "why", "soft_rules"), each different from the main pick and from each other

{variety_note}"""

# F50: the three outfits shown are three clearly different looks, not one look three times. Asked here,
# and checked by variety_broken() (a set that breaks it goes back through RETRY_PROMPT).
VARIETY_NOTE = """Three directions: make the main pick and the {alternates} alternates three clearly different \
looks, all within the vibe's formality and the style rules: e.g. one dressed up ({dressed_up}), one everyday \
(sneakers), one relaxed (built on a tee or another easy shirt). \
The server checks two things when the closet has pieces for it: no two outfits with the same shoes, and the \
three shirts not all the same "subkind" (not three button-downs). The user's chosen pieces are exempt: they are in \
every outfit.{relaxed}"""
# B13: the dressed-up look's shoes. Dress shoes are named only when the vibe's range allows them (tops out
# above DRESS_SHOES_TOP, or no range); else dress_shoes_broken() would send them back.
# B14: nor are a button-down, oxford or polo for such a vibe: dressy_shirt_broken() sends those shirts back.
DRESSED_UP_SHOES = "dress shoes or the dressiest shoes in range, with a button-down, oxford or polo"
DRESSED_UP_IN_RANGE = "the dressiest pieces in range (formality {span})"
DRESS_SHOES_TOP = 5  # a vibe whose formality range tops out here or below takes no dress shoes (B13)
DRESS_SHOES = "dress-shoes"  # the shoes subkind (tagging.SUBKINDS)

RETRY_PROMPT = """Your last picks could not all be used; these broke the server's hard rules:
{problems}
Pick again with these fixed: a main outfit and {alternates} alternates, all different, that keep every rule above."""

# F55a: the OPTIONAL rules 11-17 of docs/fashion-rules.md. Claude weighs each one and marks it for every
# outfit (soft_marks()); a reply missing a mark is asked again within MAX_RETRIES, then shown anyway.
SOFT_RULES = (
    (11, "Color wheel pairings: neutrals go with anything; complementary colors (blue and orange) only with "
         "one of them a darker shade."),
    (12, "The 60-30-10 split: about 60% of the outfit a base color, 30% a second color, 10% an accent."),
    (13, "One statement piece per outfit (a bold color or pattern); the rest quiet."),
    (14, "Light and dark contrast suits the wearer's skin tone (e.g. a dark top with light pants for pale skin). "
         "The user's skin tone is not stored, so mark this one \"can't tell\" unless the closet or notes say it."),
    (15, "Mix textures (knit with cotton, denim with wool) so a solid-color outfit does not look flat."),
    (16, "Seasonal palettes: earth tones and heavy fabrics in fall and winter; light colors and linen in summer."),
    (17, "The third piece: a jacket, overshirt or cardigan makes a plain shirt-and-pants look finished."),
)
SOFT_RULE_IDS = tuple(n for n, _ in SOFT_RULES)
MARKS = ("met", "not_met", "cant_tell")

SOFT_RULES_TEXT = """Optional fashion rules (weigh each of these; they make an outfit better but the required rules \
come first, and the server does not send a pick back for one):
%s
Mark each optional rule for every outfit (the main pick and each alternate) in its "soft_rules": "met", \
"not met" with a short reason, or "can't tell" with a short reason (e.g. rule 14: no skin tone is stored).""" % (
    "\n".join("%d. %s" % rule for rule in SOFT_RULES))

SOFT_REPLY_KEY = """- "soft_rules": an object with one key per optional rule ({ids}), each \
{{"mark": "met" | "not met" | "can't tell", "reason": a few words, or null when met}}"""

SOFT_RETRY_LINE = "- %s: no mark (or a \"not met\" with no reason) for optional rule%s %s"
SOFT_RETRY_NOTE = ("Give every outfit its \"soft_rules\" marks: one for each optional rule, "
                   "\"met\", \"not met\" or \"can't tell\".")


class PickError(Exception):
    """The picker could not give an outfit; message says why. status is the HTTP status to answer."""

    status = 502


class NoValidOutfit(PickError):
    """Claude's picks all broke rules, even after the retries."""

    status = 422

    def __init__(self, message, broken):
        super().__init__(message)
        self.broken = broken


class ClosetTooSmall(PickError):
    status = 409


# The outfits table

def prepare(closet):
    """Adds the outfits table when missing."""
    with closet.lock, closet.conn:
        closet.conn.execute(
            "CREATE TABLE IF NOT EXISTS outfits (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, "
            "vibe TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}')")


def save_outfit(closet, vibe, outfit, why, extra=None):
    """Saves one shown outfit; its id."""
    prepare(closet)
    data = {"outfit": outfit, "why": why}
    data.update(extra or {})
    with closet.lock, closet.conn:
        cur = closet.conn.execute("INSERT INTO outfits (created, vibe, data) VALUES (?, ?, ?)",
                                  (db.now(), vibe, json.dumps(data)))
        return cur.lastrowid


def get_outfit(closet, outfit_id):
    """A saved outfit: {id, created, vibe, outfit: {shirt, pants, shoes, jacket}, why, ...}."""
    prepare(closet)
    with closet.lock:
        row = closet.conn.execute("SELECT * FROM outfits WHERE id = ?", (outfit_id,)).fetchone()
    if row is None:
        raise db.NotFound("no outfit %s" % outfit_id)
    out = {"id": row["id"], "created": row["created"], "vibe": row["vibe"]}
    out.update(json.loads(row["data"] or "{}"))
    return out


def recent_outfits(closet, vibe, now=None, hours=RECENT_HOURS, limit=RECENT_MAX):
    """The outfits shown for this vibe (any case) in the last `hours`, main picks and alternates, rerolls
    included: up to `limit` different ones, newest first, each {shirt, pants, shoes, jacket, belt, watch}."""
    prepare(closet)
    now = datetime.now() if now is None else now
    since = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
    with closet.lock:
        rows = closet.conn.execute("SELECT data FROM outfits WHERE created >= ? AND lower(vibe) = lower(?) "
                                   "ORDER BY id DESC", (since, vibe)).fetchall()
    out, seen = [], set()
    for row in rows:
        outfit = (json.loads(row["data"] or "{}")).get("outfit")
        if not isinstance(outfit, dict):
            continue
        outfit = {kind: outfit.get(kind) for kind in rules.KINDS}
        if _key(outfit) in seen:
            continue
        seen.add(_key(outfit))
        out.append(outfit)
        if len(out) >= limit:
            break
    return out


# What the prompt is made of

def is_dressy(vibe):
    vibe = vibe.lower()
    return any(word in vibe for word in DRESSY_WORDS)


def formality_range(vibe):
    """(low, high) on the 1-10 formality tag for the vibe: a preset's from VIBE_FORMALITY, else the first
    FORMALITY_WORDS word the user's own words name as a whole word; None when they name none."""
    vibe = " ".join(vibe.lower().split())
    if vibe in VIBE_FORMALITY:
        return VIBE_FORMALITY[vibe]
    for word, level in FORMALITY_WORDS:
        if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(word), vibe):
            return level
    return None


def formality_text(vibe):
    """The style rules' formality line: the range the vibe wants, or a note to judge it from the words."""
    level = formality_range(vibe)
    if level is None:
        return ("judge the formality on the 1-10 scale (%s) from the vibe's words, and keep the pieces "
                "near it." % tagging.FORMALITY_SCALE)
    low, high = level
    span = "%d" % low if low == high else "%d-%d" % (low, high)
    return "this vibe wants formality %s on the 1-10 scale: pick pieces in that range." % span


def season_of(today):
    """The northern season of a date (meteorological: spring is March to May)."""
    return ("winter", "winter", "spring", "spring", "spring", "summer", "summer", "summer", "fall", "fall",
            "fall", "winter")[today.month - 1]


def vibe_wants_jacket(vibe):
    vibe = vibe.lower()
    return any(word in vibe for word in JACKET_WORDS)


def weather_needs_layer(weather_target):
    """True when the weather needs a jacket: a big swing between the high and low, or a cold day."""
    if not weather_target or not weather_target.get("available", True):
        return False
    target = weather_target.get("warmth") or [1, 5]
    return bool(weather_target.get("layer")) or target[0] >= COLD_LOW


def hot_day(weather_target):
    """True when the weather's warmth target tops out at HOT_TOP: no room for a jacket."""
    if not weather_target or not weather_target.get("available", True):
        return False
    target = weather_target.get("warmth") or [1, 5]
    return target[1] <= HOT_TOP


def jacket_required(vibe, weather_target):
    """Why the outfit must have a jacket (when the closet has one), or None.

    The weather needs a layer, or the vibe calls for one (e.g. church) on a day that is not hot."""
    if weather_needs_layer(weather_target):
        return "the weather needs a layer (cold, or a big swing between the high and low)"
    if vibe_wants_jacket(vibe) and not hot_day(weather_target):
        return "the vibe calls for a jacket"
    return None


PRINT_LEFT_OUT = "left out: its print is not for this vibe"  # statuses a pick gives (this pick only)
FIT_LEFT_OUT = "left out: it does not fit well"


def bad_fit(item):
    """True when the item's fit tag says it fits badly (loose, tight, short or long)."""
    return (item.get("tags") or {}).get("fit") in tagging.BAD_FITS


def print_ok(item, vibe):
    """False when the item has a print whose print_ok_for leaves out the vibe. Items with no print, no
    print tags (old items), or a vibe in the user's own words that names no known vibe are fine."""
    tags = item.get("tags") or {}
    ok_for = tags.get("print_ok_for")
    if tags.get("print") in (None, "none") or not isinstance(ok_for, list):
        return True
    def names(word):  # the vibe has this word as a whole word ("work" is not in "workout")
        return bool(word) and re.search(r"\b%s\b" % re.escape(word), vibe.lower()) is not None

    known = tagging.VIBES + DRESSY_WORDS  # vibe words a print's print_ok_for can name
    if not any(names(word) for word in known):
        return True  # Claude judges the print from its tags
    return any(isinstance(v, str) and names(v.strip().lower()) for v in ok_for)


def leave_out(items, vibe, weather_target, wearable=None, chosen=()):
    """The items with this pick's left-out statuses: a print not for the vibe, and a fit that is not
    good, unless no piece of a kind the outfit needs fits well and can be worn today (then the bad fits
    of that kind stay in). wearable: the ids that can be worn today (their repeat window allows it);
    None counts every available item. chosen: ids of the user's chosen pieces, never left out."""
    chosen = set(chosen)

    def available(item):
        return item.get("status", "available") == "available"

    def may_leave(item):
        return available(item) and item["id"] not in chosen

    out = [dict(i, status=PRINT_LEFT_OUT) if may_leave(i) and not print_ok(i, vibe) else i for i in items]
    keep = set()  # bad fits that stay in: a slot they fit (also_as counts) is needed and has no good piece
    for kind in rules.KINDS:
        pieces = [i for i in out if db.fits_slot(i, kind) and available(i)]
        good = [i for i in pieces if i["id"] in chosen
                or (not bad_fit(i) and (wearable is None or i["id"] in wearable))]
        needed = kind in rules.REQUIRED_KINDS or (kind == "jacket" and bool(jacket_required(vibe, weather_target)))
        if not good and needed:
            keep |= {i["id"] for i in pieces}
    bad = {i["id"] for i in out if i["kind"] in rules.KINDS and may_leave(i) and bad_fit(i)} - keep
    return [dict(i, status=FIT_LEFT_OUT) if i["id"] in bad else i for i in out]


# Pieces that work both as a shirt and as a layer (the also_as tag, db.also_as())

def _is_id(value):
    return isinstance(value, int) and not isinstance(value, bool)


def inside_slot_window(item_id, wears, windows, today):
    """For a piece with also_as: (slot, days ago, window) of a wear still inside the repeat window of the
    slot it was worn in then (worn as a jacket, the jacket window), newest first; None when it can be
    worn today."""
    for wear in rules._sorted_wears(wears):
        ago = (today - date.fromisoformat(str(wear["date"]))).days
        for slot in rules.KINDS:
            window = windows.get(slot, 0)
            if wear.get(slot) == item_id and window and 0 <= ago < window:
                return slot, ago, window
    return None


def slot_view(outfit, items):
    """The items as rules.check() sees them for this outfit: a piece in the other slot its also_as names
    is given that slot as its kind (a copy, for this outfit only). A piece in both shirt and jacket is
    not moved (rules.check() then finds it in the wrong kind)."""
    by_id = {i["id"]: i for i in items}
    ids = {slot: outfit.get(slot) for slot in db.ALSO_AS_SLOTS}
    moved = {}
    for slot, other in db.ALSO_AS_SLOTS.items():
        item = by_id.get(ids[slot]) if _is_id(ids[slot]) else None
        if item is not None and ids[other] != item["id"] and item["kind"] != slot and db.also_as(item) == slot:
            moved[item["id"]] = slot
    return [dict(i, kind=moved[i["id"]]) if i["id"] in moved else i for i in items]


def also_as_broken(outfit, items, wears, settings, today):
    """The also_as rules beside rules.check(): one piece never fills both shirt and jacket, and a piece
    with also_as keeps the repeat window of the slot it was worn in (not the slot it is picked for)."""
    broken = []
    shirt, jacket = outfit.get("shirt"), outfit.get("jacket")
    if _is_id(shirt) and shirt == jacket:
        broken.append({"rule": "same_piece_twice", "kind": "jacket", "item": shirt,
                       "message": "item %s is both the shirt and the jacket: a piece fills one slot" % shirt})
    windows = rules.repeat_days(settings)
    also = {i["id"] for i in items if db.also_as(i)}
    for slot in rules.KINDS:
        item_id = outfit.get(slot)
        hit = inside_slot_window(item_id, wears, windows, today) if _is_id(item_id) and item_id in also else None
        if hit:
            worn_as, ago, window = hit
            when = "today" if ago == 0 else "yesterday" if ago == 1 else "%d days ago" % ago
            broken.append({"rule": "repeat_window", "kind": slot, "item": item_id,
                           "message": "%s %s was worn as a %s %s; a piece worn as a %s can't be worn again "
                                      "within %d days" % (slot, item_id, worn_as, when, worn_as, window)})
    return broken


def full_worn_text(wears, today, days=rules.FULL_REPEAT_DAYS):
    since = today - timedelta(days=days - 1)
    outfits = [_outfit_line(w) for w in rules._sorted_wears(wears)
               if since <= date.fromisoformat(str(w["date"])) <= today]
    return "; ".join("(%s)" % o for o in outfits) or "none"


def closet_json(items, wears, settings, today, chosen=()):
    """The available items for the prompt: id, kind, tags, days since worn (None for never) and
    whether the kind's repeat window lets it be worn today. The user's chosen pieces (chosen: ids) can always
    be worn today and carry "chosen": true. The damage tag is left out: it is a marker for the user only, and so is
    the "kind" tag (the kind Claude saw when tagging): the entry's own "kind" is the slot it fills, and a
    sweatshirt moved to jacket may still have "shirt" there (B9)."""
    since = rules.days_since_all(items, wears, today)
    windows = rules.repeat_days(settings)
    out = []
    for item in items:
        if item.get("status", "available") != "available":
            continue
        days = since[item["id"]]
        never = days >= rules.NEVER_WORN
        window = windows.get(item["kind"], 0)
        if db.also_as(item):  # the window of the slot each wear had
            can_wear = inside_slot_window(item["id"], wears, windows, today) is None
        else:
            can_wear = never or not window or days >= window
        tags = {k: v for k, v in (item.get("tags") or {}).items() if k not in (tagging.DAMAGE, "kind")}
        entry = {"id": item["id"], "kind": item["kind"], "tags": tags,
                 "days_since_worn": None if never else days, "can_wear_today": can_wear}
        if item["id"] in chosen:
            entry.update(can_wear_today=True, chosen=True)
        out.append(entry)
    return out


def _outfit_line(o):
    parts = ["%s %s" % (kind, o.get(kind)) for kind in rules.KINDS if o.get(kind) is not None]
    return ", ".join(parts)


def last_worn_lines(wears, today, days=LAST_DAYS):
    since = today - timedelta(days=days - 1)
    lines = []
    for wear in rules._sorted_wears(wears):
        day = date.fromisoformat(str(wear["date"]))
        if since <= day <= today:
            lines.append("- %s: %s" % (wear["date"], _outfit_line(wear)))
    return "\n".join(lines) or "- nothing recorded"


def taste(closet, today):
    """(likes, dislikes, disliked_pairs), read by feedback.py (feedback.taste)."""
    from . import feedback  # here, not at the top: feedback.py imports this module
    return feedback.taste(closet, today)


def saved_lines(saved):
    """Saved rules and preference notes as prompt lines."""
    lines = []
    for rule in saved:
        data = rule.get("data", rule)
        if not isinstance(data, dict):
            continue
        if data.get("type") == "never_pair":
            ids = data.get("items") or []
            lines.append("- Never put items %s together." % " and ".join(str(i) for i in ids))
        elif data.get("text") or data.get("note"):
            lines.append("- " + str(data.get("text") or data.get("note")))
        else:
            lines.append("- " + json.dumps(data))
    return "\n".join(lines) or "- none"


def weather_text(weather_target):
    if not weather_target or not weather_target.get("available", True):
        reason = (weather_target or {}).get("reason", "unknown")
        return "no forecast today (%s); dress for the season and leave warmth to the vibe." % reason
    return "warmth target %d-%d on the 1-5 scale. %s" % (
        weather_target["warmth"][0], weather_target["warmth"][1], " ".join(weather_target.get("notes") or []))


def jacket_note(vibe, weather_target, have_jacket):
    if not have_jacket:
        return "no jacket is available, so set \"jacket\" to null."
    why = jacket_required(vibe, weather_target)
    if why:
        return ("%s: add a jacket that goes with the colors of the rest and keeps the warmth in range. "
                "An outfit without one is sent back." % why)
    if vibe_wants_jacket(vibe):
        return "this vibe would take a jacket, but today is too hot for one: set \"jacket\" to null."
    return "optional: add one only if it suits the vibe and keeps the warmth in range, else null."


# F64: pants subkinds (tagging.SUBKINDS) with belt loops. With one of these, and a belt in the closet that
# can be worn today, the outfit needs a belt (belt_broken()). Not joggers, sweatpants, track-pants,
# athletic-shorts or swim-trunks, nor the unclear plain shorts and linen-pants.
BELT_LOOP_PANTS = ("jeans", "chinos", "dress-pants", "trousers", "pleated-trousers", "khakis", "cargo",
                   "corduroys", "carpenter", "cargo-shorts", "chino-shorts")
BELT_NOTE = ("a belt is required when the pants have belt loops (subkind %s): an outfit with those pants and "
             "no belt is sent back; none is needed with joggers, sweatpants, track pants, athletic shorts or "
             "swim trunks. The belt goes with the shoes: brown leather with brown shoes, black with black"
             % ", ".join(BELT_LOOP_PANTS))
WATCH_NOTE = "add a watch when it suits the vibe (a dress watch for dressy vibes, a sports watch for the gym)"


def accessory_note(items):
    """The prompt's belt and watch line: which ones the closet has; a belt is required with belt-loop
    pants when the closet has one (BELT_NOTE), the watch never."""
    kinds = {item["kind"] for item in items if item.get("status", "available") == "available"}
    parts = [note for kind, note in (("belt", BELT_NOTE), ("watch", WATCH_NOTE)) if kind in kinds]
    missing = [kind for kind in tagging.ACCESSORY_KINDS if kind not in kinds]
    text = "; ".join(parts)
    if missing:
        text += ("; " if text else "") + "no %s is available, so set %s to null" % (
            " or ".join(missing), " and ".join('"%s"' % k for k in missing))
    if "belt" in kinds:
        return text + (". The watch is optional, and so is the belt with pants that have no belt loops: "
                       "null is fine there.")
    return text + ". Both are optional: null is always fine, and an outfit without them is never sent back."


def belt_broken(outfit, items, wearable=None, chosen=()):
    """The belt rule (F64): pants with belt loops (BELT_LOOP_PANTS) take a belt when the closet has an
    available belt that can be worn today (wearable: ids; None counts every available item; the user's chosen
    belt always counts). The user's chosen pants are not exempt. Returns broken-rule dicts (rule "needs_belt")."""
    pants_id = outfit.get("pants")
    if outfit.get("belt") is not None or not _is_id(pants_id):
        return []
    pants = next((i for i in items if i["id"] == pants_id), None)
    sub = _subkind(pants)
    if sub not in BELT_LOOP_PANTS:
        return []
    if not any(i.get("status", "available") == "available" and db.fits_slot(i, "belt")
               and (wearable is None or i["id"] in wearable or i["id"] in set(chosen)) for i in items):
        return []
    return [{"rule": "needs_belt", "kind": "belt", "item": None,
             "message": "pants %d are %s, which have belt loops: add a belt that goes with the shoes"
                        % (pants_id, sub)}]


def dislikes_text(dislikes, disliked_pairs=None):
    """The prompt's dislikes: recent disliked outfits, then pairings disliked more than once."""
    from . import feedback  # here, not at the top: feedback.py imports this module
    lines = ["- " + _outfit_line(o) for o in dislikes]
    pairs = feedback.disliked_pairs_text(disliked_pairs or {})
    if pairs:
        lines.append("Pairings disliked more than once (each dislike halves a pairing's weight):")
        lines.append(pairs)
    return "\n".join(lines) or "- none"


# gender: (a ..., what they wear, his/her, him/her)
WHO_WORDS = {"male": ("man", "menswear", "his", "him"), "female": ("woman", "womenswear", "her", "her"),
             "other": ("person", "clothes", "their", "them")}


def who_text(profile, today):
    """The prompt's line on who the user is, from the profile setting: their age is worked out from "born"
    on today, so it moves on their birthday."""
    profile = dict(db.DEFAULT_PROFILE, **(profile or {}))
    person, wear, his, them = WHO_WORDS.get(profile.get("gender"), WHO_WORDS["other"])
    age = db.age_on(profile.get("born"), today)
    if age is None:
        return "a %s. Pick current %s: what people wear now, nothing dated." % (person, wear)
    return ("a %d-year-old %s. Pick what a %s %s age wears now: current %s, nothing dated and nothing "
            "that looks too old for %s." % (age, person, person, his, wear, them))


def chosen_jacket(items, chosen):
    """The user's chosen piece of the jacket kind, or None: it makes every outfit take a jacket."""
    return next((i for i in items if i["id"] in chosen and i["kind"] == "jacket"), None)


def chosen_text(items, chosen):
    """The prompt's chosen-pieces note, e.g. "shirt 4 and jacket 9"; "" with none."""
    names = ["%s %d" % (i["kind"], i["id"]) for i in items if i["id"] in chosen]
    if not names:
        return ""
    pieces = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return CHOSEN_NOTE.format(pieces=pieces)


def chosen_broken(outfit, items, chosen):
    """The chosen-pieces rule: every chosen piece is in the outfit (in any slot)."""
    worn = {outfit.get(kind) for kind in rules.KINDS}
    kinds = {i["id"]: i["kind"] for i in items}
    return [{"rule": "chosen_piece", "kind": kinds.get(item_id), "item": item_id,
             "message": "The user chose %s %s to build the outfit around: it must be in the outfit"
                        % (kinds.get(item_id, "item"), item_id)}
            for item_id in chosen if item_id not in worn]


def build_prompt(vibe, items, wears, settings, saved, weather_target, likes=(), dislikes=(), today=None,
                 disliked_pairs=None, chosen=()):
    """The picking prompt (without claude.py's JSON note). chosen: ids of the user's chosen pieces."""
    today = date.today() if today is None else today
    windows = rules.repeat_days(settings)
    closet = closet_json(items, wears, settings, today, chosen)
    have_jacket = any(db.fits_slot(item, "jacket") for item in closet)
    jacket = chosen_jacket(closet, chosen)
    note = jacket_note(vibe, weather_target, have_jacket)
    if jacket is not None:
        note = "The user chose jacket %d: it is the jacket in every outfit." % jacket["id"]
    chosen_note = chosen_text(closet, chosen)
    return PROMPT.format(
        who=who_text((settings or {}).get("profile"), today),
        vibe=vibe,
        dressy=" (a dressy vibe)" if is_dressy(vibe) else "",
        chosen=("\n\n" + chosen_note) if chosen_note else "",
        color_rules=COLOR_RULES,
        style_rules=STYLE_RULES.format(formality=formality_text(vibe)),
        fashion_rules=fashion.FASHION_RULES,
        soft_rules=SOFT_RULES_TEXT,
        soft_reply_key=SOFT_REPLY_KEY.format(ids=", ".join('"%d"' % n for n in SOFT_RULE_IDS)),
        season=season_of(today),
        weather=weather_text(weather_target),
        jacket_note=note,
        accessory_note=accessory_note(closet),
        windows=", ".join("%s %d days" % (kind, windows.get(kind, 0)) for kind in rules.KINDS),
        full_days=rules.FULL_REPEAT_DAYS,
        last_days=LAST_DAYS,
        last_worn=last_worn_lines(wears, today),
        full_worn=full_worn_text(wears, today),
        likes="\n".join("- " + _outfit_line(o) for o in likes) or "- none yet",
        dislikes=dislikes_text(dislikes, disliked_pairs),
        saved=saved_lines(saved),
        closet=json.dumps(shuffled_closet(closet), indent=None),
        alternates=ALTERNATES,
        variety_note=variety_note(vibe),
    )


# Reading and checking Claude's picks

def _as_id(value):
    """An item id from Claude: a number, or digits in a string; None for null; else as it was."""
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def read_outfit(obj):
    """({shirt, pants, shoes, jacket, belt, watch}, why) from one outfit object in a reply; a missing
    jacket, belt or watch is None."""
    if not isinstance(obj, dict):
        raise ValueError("each outfit must be a JSON object")
    outfit = {kind: _as_id(obj.get(kind)) for kind in rules.KINDS}
    why = obj.get("why")
    return outfit, why.strip() if isinstance(why, str) else ""


def check_reply(reply):
    """claude.Job's check: the reply has the shape asked for (the rules come after)."""
    read_outfit(reply)
    if not isinstance(reply.get("alternates", []), list):
        raise ValueError('"alternates" must be a list of outfit objects')
    for alt in reply.get("alternates") or []:
        read_outfit(alt)


def _mark_word(text):
    """One of MARKS from Claude's words for a mark ("met", "not met", "can't tell", ...); None otherwise."""
    if not isinstance(text, str):
        return None
    word = " ".join(text.lower().replace("_", " ").replace("-", " ").replace("'", "").replace("’", "").split())
    if word in ("met", "yes", "kept"):
        return "met"
    if word in ("not met", "unmet", "no", "broken"):
        return "not_met"
    if word in ("cant tell", "cannot tell", "can not tell", "unknown", "unsure", "n/a", "na"):
        return "cant_tell"
    return None


def _one_mark(value):
    """{"mark", "reason"} from one rule's value: {"mark", "reason"} or a string like "not met: too bright";
    None when it names no mark."""
    reason = None
    if isinstance(value, dict):
        mark, reason = value.get("mark"), value.get("reason")
    elif isinstance(value, str):
        mark, _, rest = value.partition(":")
        reason = rest
    else:
        return None
    mark = _mark_word(mark)
    if mark is None:
        return None
    reason = " ".join(reason.split()) if isinstance(reason, str) else ""
    return {"mark": mark, "reason": reason or None}


def soft_marks(obj):
    """{rule number: {"mark", "reason"}} for the optional rules (SOFT_RULES) one outfit object marks; a rule
    with no usable mark is missing. Never raises: a reply without marks is still a pick."""
    raw = obj.get("soft_rules") if isinstance(obj, dict) else None
    if isinstance(raw, list):  # [{"rule": 11, "mark": ..., "reason": ...}, ...]
        raw = {str(r.get("rule")): r for r in raw if isinstance(r, dict)}
    if not isinstance(raw, dict):
        return {}
    marks = {}
    for key, value in raw.items():
        number = _as_id(key.strip().lstrip("#") if isinstance(key, str) else key)
        if number in SOFT_RULE_IDS:
            mark = _one_mark(value)
            if mark:
                marks[number] = mark
    return marks


def missing_marks(marks):
    """The optional rule numbers marks has no full mark for, in order: no mark, or "not met" with no reason."""
    return [n for n in SOFT_RULE_IDS
            if n not in marks or (marks[n]["mark"] == "not_met" and not marks[n]["reason"])]


def marks_list(marks):
    """The marks as the API gives them: [{"rule", "mark", "reason"}] in rule order, marked rules only."""
    return [dict(marks[n], rule=n) for n in SOFT_RULE_IDS if n in marks]


def picker_broken(outfit, items, weather_target, vibe=""):
    """The picker's own rule beside rules.check(): a jacket when the weather needs a layer, or the
    vibe calls for one on a day that is not hot, and the closet has one available."""
    have_jacket = any(db.fits_slot(i, "jacket") and i.get("status", "available") == "available" for i in items)
    why = jacket_required(vibe, weather_target)
    if have_jacket and outfit.get("jacket") is None and why:
        return [{"rule": "needs_jacket", "kind": "jacket", "item": None, "message": why + ": add a jacket"}]
    return []


# No dress shoes for a vibe whose formality tops out at DRESS_SHOES_TOP or below (B13)

def no_dress_shoes_range(vibe):
    """The vibe's formality range when it takes no dress shoes (tops out at DRESS_SHOES_TOP or below:
    laid-back, lounge, outdoors, gym, athletic, hike), else None."""
    level = formality_range(vibe)
    return level if level is not None and level[1] <= DRESS_SHOES_TOP else None


def _formality(item):
    value = ((item or {}).get("tags") or {}).get("formality")
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _is_dress_shoes(item, level):
    """Shoes too dressy for the range: subkind dress-shoes, or formality above the range's top."""
    formality = _formality(item)
    return _subkind(item) == DRESS_SHOES or (formality is not None and formality > level[1])


def variety_note(vibe):
    """VARIETY_NOTE for the vibe: the dressed-up look names dress shoes only when the range allows them."""
    level = no_dress_shoes_range(vibe)
    if level is None:
        dressed_up = DRESSED_UP_SHOES
    else:
        low, high = level
        dressed_up = DRESSED_UP_IN_RANGE.format(span="%d" % low if low == high else "%d-%d" % (low, high))
    return VARIETY_NOTE.format(alternates=ALTERNATES, dressed_up=dressed_up, relaxed=relaxed_text(vibe))


def dress_shoes_broken(outfit, items, vibe, wearable=None, chosen=()):
    """The no-dress-shoes rule: for a vibe whose range tops out at DRESS_SHOES_TOP or below, the outfit's
    shoes are not dress shoes (_is_dress_shoes()). The user's chosen shoes are exempt, and so is a closet with
    no shoes in range (not dress shoes, not below the range) that can be worn today (wearable: ids; None counts every available item),
    so it still gets an outfit. Returns broken-rule dicts (rule "dress_shoes")."""
    level = no_dress_shoes_range(vibe)
    shoes_id = outfit.get("shoes")
    if level is None or not _is_id(shoes_id) or shoes_id in set(chosen):
        return []
    by_id = {i["id"]: i for i in items}
    shoes = by_id.get(shoes_id)
    if shoes is None or not _is_dress_shoes(shoes, level):
        return []

    low, high = level

    def in_range(item):  # untagged formality counts as in range, unless the subkind is dress-shoes
        formality = _formality(item)
        return (item.get("status", "available") == "available" and db.fits_slot(item, "shoes")
                and (wearable is None or item["id"] in wearable) and not _is_dress_shoes(item, level)
                and (formality is None or formality >= low))

    if not any(in_range(i) for i in items):
        return []
    name = " ".join(vibe.lower().split())
    name = name if name in VIBE_FORMALITY else "this vibe"
    return [{"rule": "dress_shoes", "kind": "shoes", "item": shoes_id,
             "message": "shoes %d are dress shoes: %s wants formality %d-%d, so pick shoes in that range"
                        % (shoes_id, name, low, high)}]


# Relaxed vibes stay relaxed (B14): nothing above the vibe's formality top, no button-downs for a vibe
# topping out at DRESS_SHOES_TOP or below, and a tee in the set for a vibe whose range starts at TEE_LOW or below.
DRESSY_SHIRTS = ("button-down", "oxford", "dress-shirt")  # shirt subkinds (tagging.SUBKINDS)
TEE_SHIRTS = ("t-shirt", "v-neck", "long-sleeve-tee")
TEE_LOW = 4  # a vibe whose range starts here or below has a tee in one of its three outfits
TEE_NOTE = (" For this vibe at least one of the three outfits is built on a tee (subkind %s) when the closet has "
            "one in range: the server checks this too, and the nicer shirts must not crowd the tees out."
            % ", ".join(TEE_SHIRTS))


def relaxed_text(vibe):
    """The variety note's tee sentence (B14) for a vibe whose range starts at TEE_LOW or below, else ""."""
    level = formality_range(vibe)
    return TEE_NOTE if level is not None and level[0] <= TEE_LOW else ""


def _vibe_name(vibe):
    """A preset's name for a message, or "this vibe" for the user's own words."""
    name = " ".join(vibe.lower().split())
    return name if name in VIBE_FORMALITY else "this vibe"


def _span(level):
    return "%d" % level[0] if level[0] == level[1] else "%d-%d" % level


def _in_range(item, slot, level, wearable, chosen):
    """True when the item is available, can be worn today (wearable: ids, None counts every available item;
    The user's chosen pieces always can), fits the slot and is in the range (untagged formality counts)."""
    formality = _formality(item)
    return (item.get("status", "available") == "available" and db.fits_slot(item, slot)
            and (wearable is None or item["id"] in wearable or item["id"] in chosen)
            and (formality is None or level[0] <= formality <= level[1]))


def too_formal_broken(outfit, items, vibe, wearable=None, chosen=()):
    """The formality-top rule: a piece above the vibe's range is sent back when the closet has another piece
    in range for that slot (_in_range()). The user's chosen pieces are exempt; a vibe with no range is not checked,
    and shoes of a vibe topping out at DRESS_SHOES_TOP or below are dress_shoes_broken()'s. Returns
    broken-rule dicts (rule "too_formal")."""
    level = formality_range(vibe)
    if level is None:
        return []
    chosen = set(chosen)
    by_id = {i["id"]: i for i in items}
    out = []
    for slot in rules.KINDS:
        piece_id = outfit.get(slot)
        if not _is_id(piece_id) or piece_id in chosen or (slot == "shoes" and no_dress_shoes_range(vibe)):
            continue
        formality = _formality(by_id.get(piece_id))
        if formality is None or formality <= level[1]:
            continue
        if any(i["id"] != piece_id and _in_range(i, slot, level, wearable, chosen) for i in items):
            out.append({"rule": "too_formal", "kind": slot, "item": piece_id,
                        "message": "%s %d is formality %d: %s wants formality %s, so pick a %s in that range"
                                   % (slot, piece_id, formality, _vibe_name(vibe), _span(level), slot)})
    return out


def dressy_shirt_broken(outfit, items, vibe, wearable=None, chosen=()):
    """The no-button-down rule: for a vibe whose range tops out at DRESS_SHOES_TOP or below, the shirt is not
    a DRESSY_SHIRTS subkind when another shirt in range, not one of those, can be worn. The user's chosen shirt is
    exempt; one above the range is left to too_formal_broken(). Returns broken-rule dicts (rule "dressy_shirt")."""
    level = no_dress_shoes_range(vibe)
    shirt_id = outfit.get("shirt")
    chosen = set(chosen)
    if level is None or not _is_id(shirt_id) or shirt_id in chosen:
        return []
    shirt = next((i for i in items if i["id"] == shirt_id), None)
    sub = _subkind(shirt)
    formality = _formality(shirt)
    if sub not in DRESSY_SHIRTS or (formality is not None and formality > level[1]):
        return []
    if not any(_in_range(i, "shirt", level, wearable, chosen) and _subkind(i) not in DRESSY_SHIRTS
               for i in items):
        return []
    return [{"rule": "dressy_shirt", "kind": "shirt", "item": shirt_id,
             "message": "shirt %d is a %s: %s (formality %s) takes no button-down, oxford or dress shirt, "
                        "so pick another shirt in range" % (shirt_id, sub, _vibe_name(vibe), _span(level))}]


def tee_broken(outfits, items, vibe, wearable=None, chosen=()):
    """The tee rule over the outfits shown together: for a vibe whose range starts at TEE_LOW or below, a full
    set has at least one outfit whose shirt is a TEE_SHIRTS subkind, when the closet has a tee in range that
    can be worn today (_in_range()). A set with the user's chosen shirt is exempt. Returns broken-rule dicts
    (rule "tee")."""
    level = formality_range(vibe)
    shirts = [o.get("shirt") for o in outfits]
    chosen = set(chosen)
    if level is None or level[0] > TEE_LOW or len(shirts) < 1 + ALTERNATES or chosen & set(shirts):
        return []
    by_id = {i["id"]: i for i in items}
    if any(_subkind(by_id.get(s)) in TEE_SHIRTS for s in shirts if _is_id(s)):
        return []
    tees = sorted({_subkind(i) for i in items
                   if _in_range(i, "shirt", level, wearable, chosen) and _subkind(i) in TEE_SHIRTS})
    if not tees:
        return []
    return [{"rule": "tee", "kind": "shirt", "item": None,
             "message": "none of the %d outfits is built on a tee: make at least one a tee (the closet has "
                        "%s that suit the vibe)" % (len(shirts), ", ".join(tees))}]


def _key(outfit):
    return tuple(outfit.get(kind) for kind in rules.KINDS)


# Variety across the outfits shown (F50)

def _subkind(item):
    """The item's subkind tag, or None when it has none or is "other" (nothing to compare)."""
    sub = (item or {}).get("tags", {}) or {}
    sub = sub.get(tagging.SUBKIND) if isinstance(sub, dict) else None
    return sub if isinstance(sub, str) and sub and sub != tagging.OTHER_SUBKIND else None


def variety_broken(outfits, items, vibe, wearable=None, chosen=()):
    """The variety rules over the outfits shown together (the main pick and its alternates): no two with
    the same shoes, and with a full set, the shirts not all one subkind. Each only counts when the closet
    has the pieces for it: enough available shoes, or a shirt of another subkind, that can be worn today
    (wearable: ids; None counts every available item) and suit the vibe's formality. The user's chosen shoes or
    shirt are in every outfit, so they are exempt. Returns broken-rule dicts (rule "variety")."""
    chosen = set(chosen)
    by_id = {i["id"]: i for i in items}
    level = formality_range(vibe)

    def usable(item, slot):
        if item.get("status", "available") != "available" or not db.fits_slot(item, slot):
            return False
        if wearable is not None and item["id"] not in wearable and item["id"] not in chosen:
            return False
        formality = (item.get("tags") or {}).get("formality")
        if level is None or not isinstance(formality, (int, float)) or isinstance(formality, bool):
            return True
        return level[0] <= formality <= level[1]

    out = []
    shoes = [o.get("shoes") for o in outfits if _is_id(o.get("shoes"))]
    if shoes and not chosen & set(shoes):
        pairs = {i["id"] for i in items if usable(i, "shoes")}
        if len(set(shoes)) < min(len(shoes), len(pairs)):
            twice = sorted({s for s in shoes if shoes.count(s) > 1})
            out.append({"rule": "variety", "kind": "shoes", "item": twice[0],
                        "message": "shoes %s %s in more than one outfit: give each outfit its own shoes "
                                   "(the closet has %d pairs that suit the vibe)"
                                   % (" and ".join(map(str, twice)), "are" if len(twice) > 1 else "is",
                                      len(pairs))})
    shirts = [o.get("shirt") for o in outfits]
    if len(shirts) >= 1 + ALTERNATES and not chosen & set(shirts):
        subs = {_subkind(by_id.get(s)) if _is_id(s) else None for s in shirts}
        if len(subs) == 1 and None not in subs:
            same = subs.pop()
            others = sorted({_subkind(i) for i in items if usable(i, "shirt")} - {None, same})
            if others:
                out.append({"rule": "variety", "kind": "shirt", "item": None,
                            "message": "all %d shirts are a %s: make at least one a different kind of shirt "
                                       "(the closet has %s that suit the vibe)"
                                       % (len(shirts), same, ", ".join(others))})
    return out


def varied_pick(first, rest, broken):
    """Up to ALTERNATES of rest to show beside first, in their order, skipping one that would break the
    variety rules (broken(outfits) gives the problems) while others are left; skipped ones fill any gap."""
    chosen, skipped = [], []
    for v in rest:
        if len(chosen) >= ALTERNATES:
            break
        if broken([first[2]] + [c[2] for c in chosen] + [v[2]]):
            skipped.append(v)
        else:
            chosen.append(v)
    return chosen + skipped[:ALTERNATES - len(chosen)]


class Context:
    """Everything one pick reads from the closet, read once."""

    def __init__(self, closet, vibe, weather_target, today, set_aside=(), not_again=(), chosen=()):
        from . import feedback  # here, not at the top: feedback.py imports this module
        self.vibe = vibe
        self.weather = weather_target
        self.today = today
        # set_aside: pieces left out of this pick only (feedback's unconfirmed proposals).
        self.closet_items = [dict(item, status=SET_ASIDE) if item["id"] in set(set_aside) else item
                             for item in closet.list_items()]
        # chosen: The user's chosen pieces, in every outfit of this pick; one no longer available (set aside,
        # in the laundry, retired since) is dropped.
        available = {i["id"] for i in self.closet_items if i.get("status", "available") == "available"}
        self.chosen = tuple(i for i in chosen if i in available)
        self.not_again = [_key(o) for o in not_again]  # outfits this pick must not give (just had feedback)
        self.recent = recent_outfits(closet, vibe)  # suggested lately: the prompt asks for something else
        self.wears = closet.list_wears(days=db.MAX_WEAR_DAYS, today=today)
        self.settings = closet.get_settings()
        # Pieces whose fit is not good, or whose print is not for the vibe, are left out too.
        wearable = {i["id"] for i in closet_json(self.closet_items, self.wears, self.settings, today)
                    if i["can_wear_today"]}
        self.wearable = wearable
        self.items = leave_out(self.closet_items, vibe, weather_target, wearable, self.chosen)
        self.saved = feedback.saved_rules(closet)
        self.likes, self.dislikes, self.disliked_pairs = feedback.taste(closet, today)

    def prompt(self):
        text = build_prompt(self.vibe, self.items, self.wears, self.settings, self.saved, self.weather,
                            self.likes, self.dislikes, self.today, self.disliked_pairs, self.chosen)
        if self.not_again:
            text += "\n\n" + NOT_AGAIN_NOTE.format(outfits="; ".join(
                "(%s)" % _outfit_line(dict(zip(rules.KINDS, k))) for k in self.not_again))
        if self.recent:
            text += "\n\n" + RECENT_NOTE.format(outfits="; ".join(
                "(%s)" % _outfit_line(o) for o in self.recent))
            text += "\n\n" + direction_text()
        return text

    def put_back_bad_fits(self):
        """Puts the pieces left out for a bad fit back in this pick; False when there were none."""
        back = {i["id"]: i for i in self.closet_items}
        left = [i["id"] for i in self.items if i.get("status") == FIT_LEFT_OUT]
        self.items = [back[i["id"]] if i["id"] in left else i for i in self.items]
        return bool(left)

    def broken(self, outfit):
        # A piece with also_as in its other slot counts as that slot's kind; its repeat window is the one
        # of the slot it was worn in (also_as_broken), not the one rules.check() would give it.
        # the user's chosen pieces may be worn inside their repeat window.
        also = {i["id"] for i in self.items if db.also_as(i)}
        out = [b for b in rules.check(outfit, slot_view(outfit, self.items), self.wears, self.saved,
                                      self.weather, self.settings, self.today)
               if not (b["rule"] == "repeat_window" and (b["item"] in also or b["item"] in self.chosen))]
        out += [b for b in also_as_broken(outfit, self.items, self.wears, self.settings, self.today)
                if not (b["rule"] == "repeat_window" and b["item"] in self.chosen)]
        out += (picker_broken(outfit, self.items, self.weather, self.vibe)
                + chosen_broken(outfit, self.items, self.chosen)
                + dress_shoes_broken(outfit, self.items, self.vibe, self.wearable, self.chosen)
                + too_formal_broken(outfit, self.items, self.vibe, self.wearable, self.chosen)
                + dressy_shirt_broken(outfit, self.items, self.vibe, self.wearable, self.chosen)
                + belt_broken(outfit, self.items, self.wearable, self.chosen))
        # The fashion rules (fashion.py, docs/fashion-rules.md 1-7); one only about the user's chosen pieces is not.
        out += fashion.broken(outfit, slot_view(outfit, self.items), self.chosen)
        if _key(outfit) in self.not_again:
            out.append({"rule": "not_again", "kind": None, "item": None,
                        "message": "this is the outfit the user just gave feedback on: pick a different one"})
        return out

    def variety(self, outfits):
        """variety_broken() and tee_broken() (B14) for outfits shown together in this pick."""
        return (variety_broken(outfits, self.items, self.vibe, self.wearable, self.chosen)
                + tee_broken(outfits, self.items, self.vibe, self.wearable, self.chosen))

    def freshness(self, outfit):
        """rules.freshness_score(), less DISLIKE_PENALTY for each time a pairing in it was disliked
        more than once (a pairing's weight halves with each dislike)."""
        score = rules.freshness_score(outfit, self.items, self.wears, self.today)
        ids = {outfit.get(kind) for kind in rules.KINDS}
        for (a, b), n in self.disliked_pairs.items():
            if a in ids and b in ids:
                score -= DISLIKE_PENALTY * (1 - 0.5 ** n)
        return score


def _problems_text(problems):
    lines = []
    for label, outfit, broken in problems:
        lines.append("- %s (%s): %s" % (label, _outfit_line(outfit),
                                       "; ".join(b["message"] for b in broken)))
    return "\n".join(lines)


def choose(ctx, claude_bin=None, folder=None, timeout=PICK_TIMEOUT):
    """Asks Claude (with up to MAX_RETRIES retries) and returns
    (main, alternates, tries): main and each alternate are {"outfit", "why", "soft_rules"} dicts that keep
    every rule; soft_rules is marks_list() of Claude's marks for the optional rules (F55a). A shown outfit
    missing a mark is asked again like a broken rule, and shown with the marks it has after the retries.
    The shown outfits are ranked by soft_rules.outfit_score(): the one meeting the most optional rules is
    main, the rest alternates in that order."""
    base = ctx.prompt()
    valid = []  # (attempt, order, outfit, why, is_main), every valid pick seen, no duplicates
    seen = set()
    marks = {}  # outfit key: the fullest soft-rule marks Claude gave it
    last_problems = []
    prompt = base
    tries = 0

    def unmarked(entries):
        return [(v, missing_marks(marks.get(_key(v[2]), {}))) for v in entries
                if missing_marks(marks.get(_key(v[2]), {}))]

    for attempt in range(MAX_RETRIES + 1):
        tries += 1
        job = claude.Job(prompt, required=("shirt", "pants", "shoes", "why", "alternates"), check=check_reply,
                         timeout=timeout, claude=claude_bin, folder=folder)
        reply = job.run()
        objs = [reply] + list(reply.get("alternates") or [])
        picks = [read_outfit(o) for o in objs]
        problems = []
        own, own_keys = [], set()  # this reply's valid picks, each outfit once
        for order, ((outfit, why), obj) in enumerate(zip(picks, objs)):
            broken = ctx.broken(outfit)
            label = "main pick" if order == 0 else "alternate %d" % order
            if broken:
                problems.append((label, outfit, broken))
                continue
            got = soft_marks(obj)
            if len(got) > len(marks.get(_key(outfit), {})):
                marks[_key(outfit)] = got
            entry = (attempt, order, outfit, why, order == 0)
            if _key(outfit) not in own_keys:
                own_keys.add(_key(outfit))
                own.append(entry)
            if _key(outfit) not in seen:
                seen.add(_key(outfit))
                valid.append(entry)
        last_problems = problems
        # This reply as it is: a valid main pick and enough different valid alternates that are varied.
        if (not problems and own and own[0][1] == 0 and len(own) >= 1 + ALTERNATES
                and not ctx.variety([v[2] for v in own[:1 + ALTERNATES]])):
            shown = own[:1 + ALTERNATES]
            if not unmarked(shown):
                break
        else:
            shown = _shown_set(ctx, valid)
            if (shown and shown[0][4] and len(shown) >= 1 + ALTERNATES and not ctx.variety([v[2] for v in shown])
                    and not unmarked(shown)):
                break
        variety = ctx.variety([o for o, _ in picks])
        no_marks = "\n".join(SOFT_RETRY_LINE % ("(%s)" % _outfit_line(v[2]), "s" if len(m) > 1 else "",
                                                ", ".join(map(str, m))) for v, m in unmarked(shown))
        problems_text = "\n".join(filter(None, [
            _problems_text(problems),
            "\n".join("- the %d outfits together: %s" % (len(picks), b["message"]) for b in variety),
            no_marks])) or (
            "- not enough different outfits: %d valid so far, %d wanted" % (len(valid), 1 + ALTERNATES))
        log.info("pick %d: %s", tries, problems_text)
        prompt = base + "\n\n" + RETRY_PROMPT.format(problems=problems_text, alternates=ALTERNATES)
        if no_marks:
            prompt += "\n" + SOFT_RETRY_NOTE
    if not valid:
        broken = [dict(b, pick=label) for label, _, bs in last_problems for b in bs]
        raise NoValidOutfit("Claude's picks broke the outfit rules %d times; no outfit could be shown. %s"
                            % (tries, "; ".join(sorted({b["message"] for b in broken}))), broken)
    if ctx.variety([v[2] for v in shown]):
        log.info("showing outfits that are not varied after %d tries", tries)
    if unmarked(shown):
        log.info("showing outfits missing optional rule marks after %d tries", tries)
    # F55b: the outfit meeting the most optional rules is the main pick; a tie keeps Claude's order.
    season = season_of(ctx.today)
    shown = soft_rules.ranked(shown, lambda v: soft_rules.outfit_score(
        v[2], slot_view(v[2], ctx.items), season, marks.get(_key(v[2]), {})))
    main, *alternates = [{"outfit": v[2], "why": v[3], "soft_rules": marks_list(soft_rules.shown_marks(
        soft_rules.outfit_marks(v[2], slot_view(v[2], ctx.items), season), marks.get(_key(v[2]), {})))}
                         for v in shown]
    return main, alternates, tries


def _shown_set(ctx, valid):
    """The valid picks to show, main first: Claude's first valid main pick, else (gave up) the best valid
    outfit seen, pieces not worn in the longest first; then up to ALTERNATES others in the order Claude
    gave them, the ones that keep the variety rules first (varied_pick())."""
    if not valid:
        return []
    mains = [v for v in valid if v[4]]
    if mains:
        first = mains[0]
    else:
        first = max(valid, key=lambda v: (ctx.freshness(v[2]), -v[0], -v[1]))
    rest = [v for v in valid if v is not first]
    return [first] + varied_pick(first, rest, ctx.variety)


def _shown(closet, ctx, pick, weather_summary):
    by_id = {item["id"]: item for item in ctx.items}
    outfit = pick["outfit"]
    extra = {"weather": weather_summary}
    if ctx.chosen:  # so feedback's fresh pick keeps the same chosen pieces
        extra["with"] = list(ctx.chosen)
    outfit_id = save_outfit(closet, ctx.vibe, outfit, pick["why"], extra)
    return {"id": outfit_id, "outfit": outfit, "why": pick["why"], "soft_rules": pick.get("soft_rules", []),
            "pieces": {kind: by_id[outfit[kind]] for kind in rules.KINDS if outfit.get(kind) is not None}}


def _weather_summary(weather_target):
    if not weather_target or not weather_target.get("available", True):
        return None
    keys = ("high", "low", "feels_like", "rain_chance", "warmth", "rain", "layer", "notes")
    return {k: weather_target[k] for k in keys if k in weather_target}


def pick(closet, vibe, weather_target=None, today=None, claude_bin=None, timeout=PICK_TIMEOUT,
         set_aside=(), not_again=(), chosen=()):
    """An outfit for the vibe: {id, vibe, outfit, why, pieces, alternates: [{id, outfit, why, pieces}],
    weather, tries, with}. Raises PickError (ClosetTooSmall, NoValidOutfit, or a Claude failure).

    set_aside: item ids left out of this pick only; not_again: outfits it must not give (feedback.py);
    chosen: ids of the user's chosen pieces (POST /outfits "with"), in every outfit given; "with" lists those
    kept (one no longer available is dropped)."""
    today = date.today() if today is None else today
    prepare(closet)
    ctx = Context(closet, vibe, weather_target, today, set_aside, not_again, chosen)
    for items, message in ((ctx.closet_items, "the closet needs at least one available %s to pick an outfit"),
                           (ctx.items, "no available %s has a print that suits this vibe")):
        available = {slot for item in items if item.get("status", "available") == "available"
                     for slot in (item["kind"], db.also_as(item)) if slot}
        missing = [kind for kind in rules.REQUIRED_KINDS if kind not in available]
        if missing:
            raise ClosetTooSmall(message % ", ".join(missing))
    folder = os.path.join(closet.data_dir, "jobs")
    try:
        try:
            main, alternates, tries = choose(ctx, claude_bin, folder, timeout)
        except NoValidOutfit:
            if not ctx.put_back_bad_fits():
                raise
            # No outfit could be made without the pieces that fit badly: ask again with them in.
            log.info("no valid outfit without the bad fits; asking again with them")
            main, alternates, more = choose(ctx, claude_bin, folder, timeout)
            tries = 1 + MAX_RETRIES + more
    except claude.ClaudeError as e:
        raise PickError("Claude could not pick an outfit: %s" % e)
    except OSError as e:  # no claude program
        raise PickError("Claude could not be run: %s" % e)
    summary = _weather_summary(weather_target)
    out = _shown(closet, ctx, main, summary)
    out = dict(out, vibe=vibe, weather=summary, tries=tries, alternates=[
        _shown(closet, ctx, alt, summary) for alt in alternates], **{"with": list(ctx.chosen)})
    return out


# Route

def read_vibe(body):
    vibe = body.get("vibe")
    if not isinstance(vibe, str) or not vibe.strip():
        raise app.ApiError(400, "vibe is required: a preset (%s) or your own words" % ", ".join(VIBES))
    vibe = " ".join(vibe.split())
    if len(vibe) > MAX_VIBE:
        raise app.ApiError(400, "vibe must be at most %d characters" % MAX_VIBE)
    return vibe


def read_chosen(closet, body):
    """The ids of the user's chosen pieces from the body's optional "with": a list of item ids, any kinds, at
    most one per kind, each an available item. ApiError 400 otherwise."""
    ids = body.get("with")
    if ids is None:
        return ()
    if not isinstance(ids, list) or not all(_is_id(i) for i in ids):
        raise app.ApiError(400, '"with" must be a list of item ids')
    if len(set(ids)) != len(ids):
        raise app.ApiError(400, '"with" names an item twice')
    kinds = {}
    for item_id in ids:
        try:
            item = closet.get_item(item_id)
        except db.NotFound:
            raise app.ApiError(400, '"with": there is no item %d in the closet' % item_id)
        status = item.get("status", "available")
        if status != "available":
            raise app.ApiError(400, '"with": item %d is %s, so it can\'t be worn' % (
                item_id, "in the laundry" if status == "laundry" else status))
        if item["kind"] not in rules.KINDS:
            raise app.ApiError(400, '"with": item %d has no kind yet, so it can\'t be in an outfit' % item_id)
        if item["kind"] in kinds:
            raise app.ApiError(400, '"with": items %d and %d are both a %s; choose at most one per kind' % (
                kinds[item["kind"]], item_id, item["kind"]))
        kinds[item["kind"]] = item_id
    return tuple(ids)


def post_outfit(req):
    """POST /outfits {vibe, with}: a new outfit, its alternates and why, built around the chosen pieces
    in "with" when given. Takes 5-15 s or more (claude -p)."""
    body = req.json_object()
    unknown = set(body) - {"vibe", "with"}
    if unknown:
        raise app.ApiError(400, "unknown field: " + ", ".join(sorted(unknown)))
    vibe = read_vibe(body)
    chosen = read_chosen(req.closet, body)
    weather_target = weather.get_weather(req.closet.data_dir, vibe=vibe)
    try:
        return 200, pick(req.closet, vibe, weather_target, chosen=chosen)
    except NoValidOutfit as e:
        return e.status, {"error": str(e), "broken": e.broken}
    except PickError as e:
        return e.status, {"error": str(e)}


app.register("POST", "/outfits", post_outfit)
