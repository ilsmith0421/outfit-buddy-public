"""Basic fashion rules for the picker (docs/fashion-rules.md, R2; tasks F40 and F54).

broken(outfit, items) gives the code checks of the REQUIRED rules R2 marks code or partial, rules 1-7, as
broken-rule dicts like rules.check()'s ({"rule", "kind", "item", "message"}, plus "items": every piece the
rule is about). picker.Context.broken() adds them, so an outfit that breaks one goes back to Claude through
the retry loop. Each check only flags the clear cases it can read from the tags; a piece without the tag
a check needs is skipped (no guessing), and the fuzzy rest stays in the prompt (FASHION_RULES).

  1 same_color       shirt and pants with the same main_color, unless material or pattern differ
  2 belt_shoes       a leather belt and leather dress shoes of different color families (black vs brown)
  3 leather_mix      black and brown leather mixed across the belt, the shoes and the watch strap
  4 two_patterns     two or more pieces with a loud (not solid, not subtle) pattern
  5 formality_spread the clothes more than FORMALITY_SPREAD apart, or the shoes more than SHOE_SPREAD from them
  6 shoes_bottom     shoe subkinds that do not go with the pants or the jacket (SHOE_CLASHES)
  7 denim_on_denim   jeans with a denim shirt or jacket of the same color (no different wash)

Colors are compared by name: lowercased, with wear words ("washed", "faded", "heather") dropped, so a
"faded black" is black; a shade word ("light", "dark") is kept, so light blue and blue differ (a tonal look).
"""

import re

from . import tagging

# The pieces each check looks at, by outfit slot.
CLOTHES = ("shirt", "pants", "jacket")
PATTERN_SLOTS = ("shirt", "pants", "jacket", "shoes")

# Rule 1 and 7: words that describe wear or a heathered weave, not a different color.
COLOR_NOISE = ("washed", "faded", "distressed", "heather", "heathered", "vintage", "worn")

# Rules 2 and 3: leather color families. A color in neither (burgundy, cream) is not compared.
BLACK_WORDS = ("black", "jet", "onyx", "ebony")
BROWN_WORDS = ("brown", "tan", "cognac", "chestnut", "chocolate", "camel", "walnut", "mahogany",
               "espresso", "caramel", "saddle", "whiskey")
LEATHER_WORDS = ("leather", "suede", "nubuck", "patent")
# Shoes that do not set a leather color: a belt of any kind goes with them (R2 rule 2: canvas with sneakers).
CASUAL_SHOES = ("sneakers", "running-shoes", "sandals", "slip-ons")

# Rule 4: patterns that count as plain, and quiet ones (small scale, texture) that may sit beside a loud one.
SOLID_PATTERNS = ("solid", "plain", "none")
# A pattern is quiet only when its whole tag is one of these (so "tonal plaid" is still loud).
SUBTLE_PATTERNS = ("heathered", "heather", "slub", "ribbed", "textured", "twill", "waffle", "pique",
                   "herringbone", "pinstripe", "pin-stripe", "micro-check", "melange", "marled")

# Rule 5 (1-10 formality tag): the clothes within two steps of each other, as the prompt's style rules
# ask; the shoes may sit one step further out, as the user likes dress shoes with casual clothes (F50), and
# shoe-and-bottom clashes are rule 6's. The belt and watch are left out: rules 2 and 3 cover them.
FORMALITY_SPREAD = 2
SHOE_SPREAD = 3

# Rule 6: (slot, its subkinds, shoe subkinds that do not go with them).
SHOE_CLASHES = (
    ("pants", ("shorts",), ("dress-shoes", "chelsea-boots")),
    ("pants", ("joggers", "sweatpants"), ("dress-shoes", "loafers")),
    ("jacket", ("blazer",), ("running-shoes", "sandals")),
)

# The REQUIRED rules of docs/fashion-rules.md (1-10), for the Claude prompt as hard rules. "(checked)"
# marks the ones broken() checks, so Claude knows a pick that breaks one comes back.
FASHION_RULES = """Fashion rules (required: every outfit, the main pick and each alternate, must follow all \
of them; the server checks the ones marked "checked" and sends a pick that breaks one back):
1. The shirt and the pants are not the same color (checked: the same "main_color" is sent back unless their \
"material" or "pattern" differ). A tonal look needs the two clearly different in shade or texture.
2. The belt matches the shoes in color and leather: brown with brown, black with black; a casual canvas or \
woven belt with sneakers (checked for a leather belt with leather shoes that are not sneakers).
3. Never mix black and brown leather: black shoes get a black belt and watch strap, brown gets brown \
(checked across the belt, the shoes and a leather watch strap). Black pants with brown shoes only as a \
deliberate casual look.
4. At most one loud pattern; a second pattern must be a different, smaller scale or a subtle texture, and \
the rest stays solid (checked: two loud patterns are sent back).
5. Keep the formality together: shirt, pants and jacket within {spread} steps of each other on the 1-10 \
"formality" tag, and the shoes within {shoe_spread} steps of each of them (checked).
6. The shoes fit the pants: no dress shoes or chelsea boots with shorts, no dress shoes or loafers with \
joggers or sweatpants, no running shoes or sandals with a blazer (checked by "subkind"); no sandals with a \
jacket or for a dressy vibe.
7. Denim on denim only when the washes clearly differ (dark with light): jeans with a denim shirt or denim \
jacket of the same "main_color" are sent back (checked).
8. A jacket goes with the other colors, and the one bold color or pattern is not repeated across the \
jacket, the shirt and the pants.
9. Athletic pieces (gym shorts, a tank, running shoes) are not worn beside dress pieces: the athletic and \
the dressy sets stay apart.
10. For a dressy vibe the shoes are not lighter than the pants (match them or go darker; black, navy and \
brown shoes are always safe).""".format(spread=FORMALITY_SPREAD, shoe_spread=SHOE_SPREAD)


def _tags(item):
    tags = (item or {}).get("tags")
    return tags if isinstance(tags, dict) else {}


def _text(value):
    """A tag as lowercased words: a string, or a list of strings joined; "" for anything else."""
    if isinstance(value, (list, tuple)):
        value = " ".join(v for v in value if isinstance(v, str))
    return value.strip().lower() if isinstance(value, str) else ""


def _words(value):
    return re.findall(r"[a-z]+", _text(value))


def color_name(item):
    """The item's main_color for comparing: lowercased words without wear words ("faded black" is
    "black"); "" when it has none."""
    return " ".join(w for w in _words(_tags(item).get("main_color")) if w not in COLOR_NOISE)


def color_family(item):
    """"black" or "brown" for a leather color family, else None (another color, or no color)."""
    words = set(_words(_tags(item).get("main_color")))
    black, brown = bool(words & set(BLACK_WORDS)), bool(words & set(BROWN_WORDS))
    if black == brown:  # neither, or a mix like "black and brown"
        return None
    return "black" if black else "brown"


def _material(item):
    return _text(_tags(item).get("material"))


def is_leather(item):
    material = _material(item)
    return any(word in material for word in LEATHER_WORDS)


def _subkind(item):
    sub = _text(_tags(item).get(tagging.SUBKIND))
    return sub.replace(" ", "-") if sub and sub != tagging.OTHER_SUBKIND else ""


def _pattern(item):
    return _text(_tags(item).get("pattern")).replace("_", " ")


def loud_pattern(item):
    """True when the item has a pattern that is not solid and not a subtle texture; False with none."""
    pattern = _pattern(item)
    if not pattern or pattern in SOLID_PATTERNS:
        return False
    return pattern.replace(" ", "-") not in SUBTLE_PATTERNS


def is_denim(item):
    return "denim" in _material(item) or _subkind(item) in ("jeans", "denim-jacket")


def _formality(item):
    value = _tags(item).get("formality")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _broken(rule, message, kind, pieces):
    ids = [p["id"] for p in pieces]
    return {"rule": rule, "kind": kind, "item": ids[0] if ids else None, "items": ids, "message": message}


def _name(slot, item):
    color = color_name(item)
    return "%s %s%s" % (slot, item["id"], " (%s)" % color if color else "")


# The checks, one per rule. Each takes {slot: item} of the outfit's pieces and gives a list of broken rules.

def same_color_broken(pieces):
    """Rule 1: the shirt and the pants are not the same main_color, unless material or pattern differ."""
    shirt, pants = pieces.get("shirt"), pieces.get("pants")
    if not shirt or not pants:
        return []
    color = color_name(shirt)
    if not color or color != color_name(pants):
        return []
    if _material(shirt) and _material(pants) and _material(shirt) != _material(pants):
        return []
    if (_pattern(shirt) or "solid") != (_pattern(pants) or "solid"):
        return []
    return [_broken("same_color", "shirt %s and pants %s are both %s: pick pants or a shirt of another color"
                    % (shirt["id"], pants["id"], color), "pants", [shirt, pants])]


def _dress_leather_shoes(pieces):
    shoes = pieces.get("shoes")
    if shoes and is_leather(shoes) and _subkind(shoes) not in CASUAL_SHOES:
        return shoes
    return None


def belt_shoes_broken(pieces):
    """Rule 2: a leather belt has the color family of leather shoes (not sneakers): black or brown."""
    belt, shoes = pieces.get("belt"), _dress_leather_shoes(pieces)
    if not belt or not shoes or not is_leather(belt):
        return []
    a, b = color_family(belt), color_family(shoes)
    if a is None or b is None or a == b:
        return []
    return [_broken("belt_shoes", "belt %s is %s leather but shoes %s are %s: the belt matches the shoes"
                    % (belt["id"], a, shoes["id"], b), "belt", [belt, shoes])]


def leather_mix_broken(pieces):
    """Rule 3: no black leather beside brown leather across the belt, the shoes (not sneakers) and the
    watch strap. The belt against the shoes is rule 2's, so this one is about the watch."""
    watch = pieces.get("watch")
    if not watch or not is_leather(watch) or color_family(watch) is None:
        return []
    family = color_family(watch)
    others = [(slot, p) for slot, p in (("belt", pieces.get("belt")), ("shoes", _dress_leather_shoes(pieces)))
              if p and is_leather(p) and color_family(p) not in (None, family)]
    if not others:
        return []
    names = " and ".join("%s %s" % (slot, p["id"]) for slot, p in others)
    return [_broken("leather_mix", "watch %s has a %s leather strap but %s %s %s leather: don't mix black "
                    "and brown leather" % (watch["id"], family, names, "are" if len(others) > 1 else "is",
                                           color_family(others[0][1])),
                    "watch", [watch] + [p for _, p in others])]


def two_patterns_broken(pieces):
    """Rule 4: at most one loud pattern (a subtle texture beside it is fine)."""
    loud = [(slot, pieces[slot]) for slot in PATTERN_SLOTS if pieces.get(slot) and loud_pattern(pieces[slot])]
    if len(loud) < 2:
        return []
    names = ", ".join("%s %s (%s)" % (slot, p["id"], _pattern(p)) for slot, p in loud)
    return [_broken("two_patterns", "%s: two loud patterns compete; keep one and make the rest solid" % names,
                    loud[1][0], [p for _, p in loud])]


def formality_broken(pieces):
    """Rule 5: the clothes within FORMALITY_SPREAD steps of each other, the shoes within SHOE_SPREAD of each."""
    clothes = [(slot, pieces[slot], _formality(pieces[slot])) for slot in CLOTHES if pieces.get(slot)]
    clothes = [c for c in clothes if c[2] is not None]
    out = []
    if clothes:
        low = min(clothes, key=lambda c: c[2])
        high = max(clothes, key=lambda c: c[2])
        if high[2] - low[2] > FORMALITY_SPREAD:
            out.append(_broken("formality_spread", "%s %s is formality %s but %s %s is %s: keep the pieces "
                               "within %d steps" % (low[0], low[1]["id"], low[2], high[0], high[1]["id"], high[2],
                                                    FORMALITY_SPREAD), high[0], [low[1], high[1]]))
    shoes = pieces.get("shoes")
    level = _formality(shoes)
    if shoes and level is not None:
        far = [c for c in clothes if abs(c[2] - level) > SHOE_SPREAD]
        if far:
            worst = max(far, key=lambda c: abs(c[2] - level))
            out.append(_broken("formality_spread", "shoes %s are formality %s but %s %s is %s: the shoes are "
                               "too %s for it" % (shoes["id"], level, worst[0], worst[1]["id"], worst[2],
                                                  "dressy" if level > worst[2] else "casual"),
                               "shoes", [shoes, worst[1]]))
    return out


def shoes_bottom_broken(pieces):
    """Rule 6: shoe subkinds that do not go with the pants or jacket subkind (SHOE_CLASHES)."""
    shoes = pieces.get("shoes")
    sub = _subkind(shoes)
    if not sub:
        return []
    out = []
    for slot, subkinds, bad_shoes in SHOE_CLASHES:
        other = pieces.get(slot)
        if other and _subkind(other) in subkinds and sub in bad_shoes:
            out.append(_broken("shoes_bottom", "shoes %s are %s, which don't go with %s %s (%s)"
                               % (shoes["id"], sub, slot, other["id"], _subkind(other)), "shoes", [shoes, other]))
    return out


def denim_broken(pieces):
    """Rule 7: denim pants with a denim shirt or jacket of the same color (the washes must differ)."""
    pants = pieces.get("pants")
    if not pants or not is_denim(pants) or not color_name(pants):
        return []
    out = []
    for slot in ("shirt", "jacket"):
        top = pieces.get(slot)
        if top and is_denim(top) and color_name(top) == color_name(pants):
            out.append(_broken("denim_on_denim", "%s %s and pants %s are the same %s denim: denim on denim "
                               "needs clearly different washes" % (slot, top["id"], pants["id"], color_name(pants)),
                               slot, [top, pants]))
    return out


CHECKS = (same_color_broken, belt_shoes_broken, leather_mix_broken, two_patterns_broken, formality_broken,
          shoes_bottom_broken, denim_broken)
RULES = ("same_color", "belt_shoes", "leather_mix", "two_patterns", "formality_spread", "shoes_bottom",
         "denim_on_denim")


def pieces_of(outfit, items):
    """{slot: item} for each slot of the outfit whose id is in items (an unknown id is rules.check()'s)."""
    by_id = {i["id"]: i for i in items}
    out = {}
    for slot, item_id in outfit.items():
        if isinstance(item_id, int) and not isinstance(item_id, bool) and item_id in by_id:
            out[slot] = by_id[item_id]
    return out


def broken(outfit, items, exempt=()):
    """The fashion rules the outfit breaks; [] when it keeps them all. items: the closet (as the outfit
    sees it, picker.slot_view()). exempt: item ids (the user's chosen pieces); a rule only about exempt pieces
    is not counted, as the user chose them together."""
    pieces = pieces_of(outfit, items)
    exempt = set(exempt)
    out = []
    for check in CHECKS:
        out += [b for b in check(pieces) if not (exempt and set(b["items"]) <= exempt)]
    return out
