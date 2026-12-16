"""Ranking by the optional fashion rules 11-17 (docs/fashion-rules.md, F55b).

The server checks the optional rules it can read from item tags, and takes Claude's marks (F55a,
picker.soft_marks()) for the rest:

  13 one statement piece  at most one piece with a bold color (the "neutral" tag false) or a loud
                          pattern (an all-neutral outfit meets it)
  15 mixed textures       the clothes (shirt, pants, jacket) are not all one "material"
  16 season fit           each piece's "seasons" holds today's season, and no heavy fabric in summer or
                          linen in fall and winter

A mark is "met", "not_met" or "cant_tell" (a tag the rule needs is missing). The server's own mark wins
over Claude's when it can tell; when it can't, Claude's mark is used. score() counts the rules met;
"can't tell" is never a miss. picker.choose() shows the outfit with the best score as the main pick.
"""

from . import fashion

# Rule 13 looks at the pieces that carry color and pattern; rule 15 at the clothes only (shoes and
# a belt are nearly always leather or canvas beside cloth, so they would make every outfit "mixed").
STATEMENT_SLOTS = fashion.PATTERN_SLOTS
TEXTURE_SLOTS = ("shirt", "pants", "jacket")
SEASON_SLOTS = ("shirt", "pants", "jacket", "shoes")

# Rule 16: "earth tones and heavy fabrics in fall and winter; light colors and linen in summer".
HEAVY_WORDS = ("wool", "fleece", "flannel", "tweed", "corduroy", "cashmere", "sherpa", "down", "shearling")
LIGHT_WORDS = ("linen", "seersucker", "mesh")
HEAVY_OFF = ("summer",)
LIGHT_OFF = ("fall", "winter")

CHECKED = (13, 15, 16)


def _mark(mark, reason=None):
    return {"mark": mark, "reason": reason}


def _name(slot, item):
    return "%s %s" % (slot, item["id"])


def statement_piece(item):
    """True when the item is bold (a non-neutral main color, or a loud pattern), False when it is
    quiet, None when its tags cannot say."""
    tags = fashion._tags(item)
    if fashion.loud_pattern(item):
        return True
    neutral = tags.get("neutral")
    if not isinstance(neutral, bool):
        return None
    return not neutral


def one_statement(pieces):
    """Rule 13 for {slot: item}."""
    bold, unknown = [], []
    for slot in STATEMENT_SLOTS:
        if slot not in pieces:
            continue
        loud = statement_piece(pieces[slot])
        if loud is None:
            unknown.append(slot)
        elif loud:
            bold.append(_name(slot, pieces[slot]))
    if len(bold) > 1:
        return _mark("not_met", "%s are all bold" % ", ".join(bold))
    if unknown and bold:
        return _mark("cant_tell", "no color tags on the %s" % ", ".join(unknown))
    if unknown and len(unknown) > 1:  # two untagged pieces could both be bold
        return _mark("cant_tell", "no color tags on the %s" % ", ".join(unknown))
    # All quiet (or one untagged beside quiet ones) is met too: the rule is that no second piece
    # competes, and an all-neutral outfit is a classic look, not a miss.
    return _mark("met")


def mixed_textures(pieces):
    """Rule 15 for {slot: item}."""
    materials = {slot: fashion._material(pieces[slot]) for slot in TEXTURE_SLOTS if slot in pieces}
    known = {m for m in materials.values() if m}
    if len(known) > 1:
        return _mark("met")
    if len(materials) < 2:
        return _mark("cant_tell", "only one piece of clothing")
    missing = [slot for slot, material in materials.items() if not material]
    if missing:
        return _mark("cant_tell", "no material tag on the %s" % ", ".join(missing))
    return _mark("not_met", "every piece is %s" % known.pop())


def _seasons(item):
    value = fashion._tags(item).get("seasons")
    if not isinstance(value, (list, tuple)):
        return None
    seasons = {s.strip().lower() for s in value if isinstance(s, str) and s.strip()}
    return seasons or None


def season_fit(pieces, season):
    """Rule 16 for {slot: item} on a day in season ("spring", "summer", "fall" or "winter")."""
    misses, unknown = [], []
    for slot in SEASON_SLOTS:
        if slot not in pieces:
            continue
        item = pieces[slot]
        material = fashion._material(item)
        words = fashion._words(material)
        if season in HEAVY_OFF and any(w in words for w in HEAVY_WORDS):
            misses.append("%s is %s, too heavy for %s" % (_name(slot, item), material, season))
            continue
        if season in LIGHT_OFF and any(w in words for w in LIGHT_WORDS):
            misses.append("%s is %s, too light for %s" % (_name(slot, item), material, season))
            continue
        seasons = _seasons(item)
        if seasons is None:
            unknown.append(slot)
        elif season not in seasons:
            misses.append("%s is for %s, not %s" % (_name(slot, item), ", ".join(sorted(seasons)), season))
    if misses:
        return _mark("not_met", "; ".join(misses))
    if unknown:
        return _mark("cant_tell", "no seasons tag on the %s" % ", ".join(unknown))
    return _mark("met")


def checked_marks(pieces, season):
    """{rule number: {"mark", "reason"}} for the rules the server checks from tags (CHECKED)."""
    return {13: one_statement(pieces), 15: mixed_textures(pieces), 16: season_fit(pieces, season)}


def merged(server, claude):
    """The marks to rank by: the server's mark where it can tell, else Claude's (either may be missing)."""
    out = dict(claude or {})
    for rule, mark in (server or {}).items():
        if mark["mark"] != "cant_tell" or rule not in out:
            out[rule] = mark
    return out


def shown_marks(server, claude):
    """Claude's marks as shown with the outfit: each rule Claude marked, with the server's mark in its
    place where the server can tell (so the shown mark is the one the outfit was ranked by)."""
    return {rule: (server[rule] if rule in (server or {}) and server[rule]["mark"] != "cant_tell" else mark)
            for rule, mark in (claude or {}).items()}


def outfit_marks(outfit, items, season):
    """checked_marks() of one outfit ({slot: item id}) from the closet items."""
    return checked_marks(fashion.pieces_of(outfit, items), season)


def score(marks):
    """How well an outfit keeps the optional rules: (rules met, -rules not met). "can't tell" counts
    neither way, so it never lowers a score; misses only break a tie in rules met."""
    met = sum(1 for m in marks.values() if m["mark"] == "met")
    missed = sum(1 for m in marks.values() if m["mark"] == "not_met")
    return met, -missed


def outfit_score(outfit, items, season, claude_marks=None):
    """score() of one outfit ({slot: item id}) from the closet items and Claude's marks for it."""
    pieces = fashion.pieces_of(outfit, items)
    return score(merged(checked_marks(pieces, season), claude_marks))


def ranked(entries, score_of):
    """entries best first by score_of(entry), keeping their order on a tie (a stable sort)."""
    return sorted(entries, key=score_of, reverse=True) if entries else []
