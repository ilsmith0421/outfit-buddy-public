"""Draw Outfit Buddy's pixel art scenes (F61b): the header banner and the empty-state spots.

    python3 tools/pixelart/scenes.py                  # writes app/OutfitBuddy/Resources/art/banner* and empty*
    python3 tools/pixelart/scenes.py --sheets DIR     # also writes a contact sheet PNG per theme to DIR

The same rules as build.py (F61a): every sprite is hand-placed pixels at native size, written as rows of palette
keys ('.' is see-through), scaled nearest-neighbour to @2x and @3x, every pixel fully opaque or fully see-through,
no people. A scene is put together by placing hand-drawn sprites on a see-through canvas; a sprite's digit keys
('1' cloth, '2' cloth shadow) are swapped for a real colour pair when it is placed, so one drawn shirt hangs in
several colours.

Scenes need more than wood and brass, so each theme gets seven scene colours on top of its frame palette
(SCENE_PALETTES below: cloth, rust, leaf and lamp light). An asset may use only its theme's colours.

The pieces:
  banner_<theme>          180x60 native: a wooden clothing rack of shirts on hangers, a warm hanging lamp, a
                          potted plant, a crate of folded sweaters and a THRIFT price tag, on floorboards.
  empty_<spot>_<theme>    64x64 native, one per empty-state spot (SPOTS): an empty hanger, a stack of folded
                          shirts, a shoe box, a laundry basket, a magnifier over a shirt tag.
banner.json and empty.json beside the PNGs give the sizes in points for the screens.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build import ART, PIXEL_PT, ROOT, SCALES, png_bytes  # noqa: E402
from palettes import KEYS as FRAME_KEYS, PALETTES, THEMES, colours as frame_colours, rgb  # noqa: E402

# ---------------------------------------------------------------------------------------------------------------
# The scene colours, per theme, added to the frame palette's keys (o s w m l g B b y).
#   c  cloth cream      C  cloth cream shadow (also the tag's paper shadow)
#   r  rust (cloth, the plant pot, the tag's text)      R  rust shadow
#   v  leaf / sage cloth      V  leaf shadow
#   L  lamp light (the bulb, its rays, the magnifier's glass)

SCENE_KEYS = "cCrRvVL"

SCENE_PALETTES = {
    "thrift": {"c": "efe2c8", "C": "c9b48f", "r": "b5502e", "R": "7e3420", "v": "6f8f3e", "V": "45602a",
               "L": "fff1c4"},
    "backroom": {"c": "cdbb9a", "C": "927f62", "r": "a2472a", "R": "5e2817", "v": "5b7a36", "V": "33481f",
                 "L": "ffd98a"},
    "linen": {"c": "fbf8ef", "C": "d8d0bc", "r": "c47d5e", "R": "8f5440", "v": "8fa37a", "V": "5f7352",
              "L": "fffbe6"},
}

KEYS = FRAME_KEYS + SCENE_KEYS


def colours(theme):
    """Every colour a scene may use in this theme, key -> (r, g, b): the frame palette plus the scene colours."""
    out = dict(frame_colours(theme))
    out.update({k: rgb(v) for k, v in SCENE_PALETTES[theme].items()})
    return out


# Cloth colour pairs for the '1'/'2' keys of a sprite: (cloth, its shadow).
CREAM, RUST, MUSTARD, SAGE, BROWN = ("c", "C"), ("r", "R"), ("b", "B"), ("v", "V"), ("l", "m")


# ---------------------------------------------------------------------------------------------------------------
# Canvas helpers. A canvas is a list of lists of keys; sprites are lists of strings.

def blank(width, height):
    return [["."] * width for _ in range(height)]


def place(canvas, sprite, x, y, cloth=None):
    """Draw sprite on canvas with its top-left at (x, y). '.' leaves the canvas as it is; '1'/'2' become cloth."""
    for dy, row in enumerate(sprite):
        for dx, k in enumerate(row):
            if k == ".":
                continue
            if k in "12":
                k = cloth[int(k) - 1]
            canvas[y + dy][x + dx] = k


def rows_of(canvas):
    return ["".join(r) for r in canvas]


# ---------------------------------------------------------------------------------------------------------------
# The banner: 180x60 native. Left to right: the potted plant, the clothing rack (five shirts on hangers, the price
# tag hanging off the end of its rail), and the crate of sweaters under the hanging lamp. Floorboards along the
# bottom; everything stands on the floor's top outline (y 55). The rest is see-through, so the theme's page shows.

BANNER_W, BANNER_H = 180, 60
FLOOR_Y = 55

# A shirt on a hanger, 15 wide. The brass hook (rows 0-6) curls over the rack's rail (rows 2-5 of the sprite sit on
# the rail) and the hanger's wooden neck shows in the collar. The body is SHIRT_BODY repeated `length` times.
SHIRT_HOOK = [
    "........bb.....",
    ".......b..b....",
    ".......b.......",
    ".......b.......",
    ".......b.......",
    ".......b.......",
    ".......b.......",
]
SHIRT_TOP = [
    "...oooo" + "l" + "oooo...",
    ".oo1111o1111oo.",
    "o1111112111111o",
    "o1111112111111o",
    "o2111112111112o",
    "oooo1112111oooo",
]
SHIRT_BODY = "...o1112112o..."
SHIRT_HEM = [
    "...o2222222o...",
    "...ooooooooo...",
]


def shirt(length):
    return SHIRT_HOOK + SHIRT_TOP + [SHIRT_BODY] * length + SHIRT_HEM


# The rail's brass end knob, 3 wide, its last row on the rail's bottom outline.
KNOB = [
    ".o.",
    "oyo",
    "oyo",
    "obo",
    "ooo",
]
# A foot of the rack, 10 wide; its upright (4 wide, "olmo") stands on columns 3-6.
RACK_FOOT = [
    "oooolmoooo",
    "olllmmmmwo",
]
RACK_UPRIGHT = "olmo"

# The potted plant, 19 wide: five snake-plant blades of different heights, then a terracotta pot over their feet.
PLANT_LEAVES = [
    "..........o........",
    ".........ovo.......",
    "........ovVo.......",
    ".......oovVo.......",
    "......ovovVo.......",
    ".....ovVovVo.o.....",
    ".....ovVovVoovo....",
    ".....oVVovVovVo....",
    ".....ovVoVVovVo....",
    "...o.ovVovVoVVo....",
    "..ovoovVovVovVo..o.",
    "..ovVovVovVovVo.ovo",
    "..ovVovVoVVovVoovVo",
    "..ovVovVovVovVovVo.",
    "..oVVovVovVoVVovVo.",
    "..ovVovVovVovVovVo.",
    "..ovVoVVovVovVoVVo.",
    "..ovVovVovVovVovVo.",
    "..oVVovVoVVovVovVo.",
    "..ovVovVovVovVovVo.",
    "..ovVovVovVovVovVo.",
]
PLANT_POT = [
    "ooooooooooooooo",
    "orrrrrrrrrrrrRo",
    "ooooooooooooooo",
    ".orrrrrrrrrrRo.",
    ".orrrrrrrrrrRo.",
    ".orrrrrrrrrRRo.",
    "..orrrrrrrrRo..",
    "..orrrrrrrRRo..",
    "..oRrrrrrrRRo..",
    "...oRRRRRRRo...",
    "...ooooooooo...",
]

# The hanging lamp, 15 wide: a rust shade with a brass cap and rim on a cord, a warm bulb, and rays of brass-light
# dots below (brass light, not the bulb's colour, so they show on the light themes' pages too).
LAMP = [
    ".....ooooo.....",
    "....obbbbBo....",
    "...orrrrrrRo...",
    "..orrrrrrrrRo..",
    ".oyyyyyyyyyyyo.",
    "ooooooooooooooo",
    "....oLLLLLo....",
    ".....oLLLo.....",
    "......ooo......",
    "...............",
    "..y.........y..",
    "...............",
    "y...y.....y...y",
    "...............",
    "..y.........y..",
]
LAMP_CORD = 6     # rows of cord above the shade

# A folded sweater, 12 wide: the top face, the sleeves folded in, the ribbed hem.
SWEATER = [
    ".oooooooooo.",
    "o1111111111o",
    "o1111111111o",
    "o1o111111o1o",
    "o2121212121o",
    ".oooooooooo.",
]


def crate():
    """The wooden crate, 36x16: three slats (the top one dithered in the lamp's light) between two corner posts."""
    def slat(fill):
        return "olmo" + fill * 28 + "omwo"
    line = "o" * 36
    return [
        line,
        "olmo" + "gl" * 14 + "omwo",
        slat("l"),
        slat("m"),
        line,
        slat("l"),
        "oBmo" + "m" * 28 + "omBo",
        slat("w"),
        line,
        slat("m"),
        slat("w"),
        slat("s"),
        line,
        "oBmo" + "w" * 28 + "omBo",
        slat("s"),
        line,
    ]


# The THRIFT price tag, 32x11: cream paper with a pointed end and a string hole, the word in rust.
TAG_POINT = ["....", "...o", "..oc", ".occ", "occc", "occo", "occc", ".occ", "..oc", "...o", "...."]
FONT = {  # 3x5 capitals
    "T": ["ooo", ".o.", ".o.", ".o.", ".o."],
    "H": ["o.o", "o.o", "ooo", "o.o", "o.o"],
    "R": ["oo.", "o.o", "oo.", "o.o", "o.o"],
    "I": ["ooo", ".o.", ".o.", ".o.", "ooo"],
    "F": ["ooo", "o..", "oo.", "o..", "o.."],
}


def tag():
    body = ["o" * 28] + ["c" * 26 + "Co"] * 8 + ["C" * 27 + "o"] + ["o" * 28]
    rows = [list(p + b) for p, b in zip(TAG_POINT, body)]
    rows[0][3] = rows[10][3] = "."
    x = 7
    for ch in "THRIFT":
        for dy, line in enumerate(FONT[ch]):
            for dx, k in enumerate(line):
                if k == "o":
                    rows[3 + dy][x + dx] = "R"
        x += len(FONT[ch][0]) + 1
    return ["".join(r) for r in rows]


def banner_rows():
    c = blank(BANNER_W, BANNER_H)
    # Floorboards: an outline, a lit board, then darker wood, with staggered joints.
    c[FLOOR_Y] = ["o"] * BANNER_W
    for y, k in ((56, "l"), (57, "m"), (58, "w"), (59, "s")):
        c[y] = [k] * BANNER_W
    for x in range(150, 178, 2):           # the lamp's light on the boards under it
        c[56][x] = "g"
    for x, ys in ((44, (56, 57)), (98, (56, 57, 58, 59)), (131, (58, 59)), (20, (58, 59))):
        for y in ys:
            c[y][x] = "o"

    # The plant at the far left.
    place(c, PLANT_LEAVES, 2, FLOOR_Y - len(PLANT_POT) - len(PLANT_LEAVES) + 1)   # the blades end on the rim
    place(c, PLANT_POT, 4, FLOOR_Y - len(PLANT_POT) + 1)

    # The rack: a rail from x 23 to 131 (y 10-13), two uprights, a low crossbar, feet on the floor.
    rail_y, left, right = 10, 23, 131
    for x in range(left, right + 1):
        c[rail_y][x], c[rail_y + 1][x], c[rail_y + 2][x], c[rail_y + 3][x] = "o", "g", "m", "o"
    place(c, KNOB, left - 3, rail_y - 1)
    place(c, KNOB, right + 1, rail_y - 1)
    for ux in (26, 118):
        for y in range(rail_y + 4, FLOOR_Y - 2):
            place(c, [RACK_UPRIGHT], ux, y)
        place(c, RACK_FOOT, ux - 3, FLOOR_Y - 2)
    for x in range(30, 118):
        c[44][x], c[45][x], c[46][x] = "o", "m", "o"
    # Five shirts on hangers, their hooks over the rail.
    for i, (cloth, length) in enumerate(((CREAM, 12), (RUST, 15), (MUSTARD, 10), (SAGE, 18), (BROWN, 13))):
        place(c, shirt(length), 32 + 17 * i, rail_y - 2, cloth)

    # The price tag, on a string from the end of the rail.
    place(c, tag(), 125, 15)
    for y in range(rail_y + 4, 20):
        c[y][128] = "o"

    # The crate of sweaters on the right, under the lamp.
    for x, y, cloth in ((142, 35, RUST), (153, 35, MUSTARD), (164, 35, SAGE), (148, 31, CREAM)):
        place(c, SWEATER, x, y, cloth)
    place(c, crate(), 140, FLOOR_Y - 15)
    for y in range(LAMP_CORD):
        c[y][168] = "o"
    place(c, LAMP, 161, LAMP_CORD)
    return rows_of(c)


# ---------------------------------------------------------------------------------------------------------------
# The empty-state spots: 64x64 native each, the subject in the middle, the rest see-through.

SPOT = 64

# An empty wooden hanger hooked over a short brass rail.
HANGER = [
    ".....................bbb",
    "....................b...b",
    "....................b...b",
    "....................B...b",
    "........................b",
    "........................b",
    ".......................oBo",
    "......................oooo",
    "....................oolllloo",
    "..................oollmmmmlloo",
    "................oollmmoooommlloo",
    "..............oollmmoo....oommlloo",
    "............oollmmoo........oommlloo",
    "..........oollmmoo............oommlloo",
    "........oollmmoo................oommlloo",
    "......oollmmoo....................oommlloo",
    "....oollmmoo........................oommlloo",
    "..oollmmoo............................oommlloo",
    "oollmmoo................................oommlloo",
    "olllllll" + "o" * 32 + "lllllllo",
    "o" + "m" * 46 + "o",
    "o" + "w" * 46 + "o",
    "." + "o" * 46 + ".",
]


def spot_hanger():
    c = blank(SPOT, SPOT)
    for x in range(6, 58):                       # the rail, under the hook's curl
        c[21][x], c[22][x], c[23][x], c[24][x] = "o", "y", "B", "o"
    place(c, ["o", "o", "o", "o"], 5, 21)
    place(c, ["o", "o", "o", "o"], 58, 21)
    place(c, HANGER, 8, 20)
    return rows_of(c)


# A stack of folded shirts, 40 wide each; the top one shows its collar.
FOLDED = [
    ".oooooooooooooooooooooooooooooooooooooo.",
    "o" + "1" * 38 + "o",
    "o" + "1" * 38 + "o",
    "o111o" + "1" * 30 + "o111o",
    "o" + "2" * 38 + "o",
    "o" + "2" * 38 + "o",
    ".oooooooooooooooooooooooooooooooooooooo.",
]
COLLAR = [  # sits on the top shirt's front edge: the back of the collar stands up, its points lie on the face
    "..oooooooo..",
    ".o11222211o.",
    "o11o2222o11o",
    ".oo.2222.oo.",
]


def spot_shirts():
    c = blank(SPOT, SPOT)
    y = 50 - len(FOLDED) + 1
    for i, (cloth, dx) in enumerate(((SAGE, 0), (RUST, 2), (MUSTARD, -1), (CREAM, 1))):
        place(c, FOLDED, 12 + dx, y - 6 * i, cloth)
    place(c, COLLAR, 12 + 1 + (len(FOLDED[0]) - len(COLLAR[0])) // 2, y - 18 - 1, CREAM)
    return rows_of(c)


# An open shoe box, 44 wide: the lid stands up behind it, tissue paper in it, a label on the front.
SHOEBOX_LID = [
    "oooooooooooooooooooooooooooooooooooo",
    "o" + "gl" * 17 + "o",
    "o" + "l" * 34 + "o",
    "o" + "l" * 34 + "o",
    "o" + "r" * 34 + "o",
    "o" + "R" * 34 + "o",
    "o" + "l" * 34 + "o",
    "o" + "m" * 34 + "o",
    "o" + "m" * 34 + "o",
]
SHOEBOX = [
    "....oooooooooooooooooooooooooooooooooooo....",
    "...ommmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmmo...",
    "..owwccCcccCCccccCcccCCcccccCcccCCccCccwwo..",
    ".owscCCcCcCCCcCcCCcCcCCcCccCCCcCcCCcCCcCswo.",
    "owssssssssssssssssssssssssssssssssssssssssso",
    "oooooooooooooooooooooooooooooooooooooooooooo",
    "o" + "g" * 42 + "o",
    "o" + "l" * 42 + "o",
    "o" + "l" * 14 + "oooooooooooooo" + "l" * 14 + "o",
    "o" + "l" * 13 + "occcccccccccccco" + "l" * 13 + "o",
    "o" + "m" * 13 + "ocRRRcRRcRRRcCo" + "m" * 13 + "o",
    "o" + "m" * 13 + "occcccccccccccCo" + "m" * 13 + "o",
    "o" + "m" * 13 + "ocCCCCcCCCcCCCo" + "m" * 13 + "o",
    "o" + "m" * 13 + "oCCCCCCCCCCCCCCo" + "m" * 13 + "o",
    "o" + "m" * 14 + "oooooooooooooo" + "m" * 14 + "o",
    "o" + "w" * 42 + "o",
    "o" + "w" * 42 + "o",
    "o" + "s" * 42 + "o",
    "oooooooooooooooooooooooooooooooooooooooooooo",
]


def spot_shoebox():
    c = blank(SPOT, SPOT)
    top = 50 - len(SHOEBOX) + 1
    place(c, SHOEBOX_LID, 14, top - len(SHOEBOX_LID) + 2)
    place(c, SHOEBOX, 10, top)
    return rows_of(c)


# A wicker laundry basket, 52 wide: the open top, a rim with two handle holes, a woven body that narrows down.
BASKET_TOP = [
    "....oooooooooooooooooooooooooooooooooooooooooooo....",
    "..oo" + "w" * 44 + "oo..",
    ".ow" + "s" * 46 + "wo.",
    "." + "o" * 50 + ".",
    "o" + "gl" * 25 + "o",
    "o" + "l" * 4 + "oooo" + "l" * 34 + "oooo" + "l" * 4 + "o",
    "o" + "l" * 3 + "o" + "ssss" + "o" + "l" * 32 + "o" + "ssss" + "o" + "l" * 3 + "o",
    "o" + "m" * 4 + "oooo" + "m" * 34 + "oooo" + "m" * 4 + "o",
    "o" + "w" * 50 + "o",
    "." + "o" * 50 + ".",
]
WEAVE = [  # 8x4, tiled across the body: two rows of strands, their stakes staggered
    "llllllmo",
    "mmmmmmwo",
    "llmollll",
    "mmwommmm",
]
BASKET_BODY = 22


def basket():
    rows = list(BASKET_TOP)
    for k in range(BASKET_BODY):
        inset = 1 + k // 4
        inner = "".join(WEAVE[k % 4][x % 8] for x in range(inset + 1, 52 - inset - 1))
        # A stake never touches the side or the bottom outline (outlines stay 1px): it shows as shadow there.
        if k == BASKET_BODY - 1:
            inner = inner.replace("o", "w")
        inner = ("w" if inner[0] == "o" else inner[0]) + inner[1:-1] + ("w" if inner[-1] == "o" else inner[-1])
        rows.append("." * inset + "o" + inner + "o" + "." * inset)
    inset = 1 + BASKET_BODY // 4
    rows.append("." * (inset + 1) + "o" * (52 - 2 * inset - 2) + "." * (inset + 1))
    return rows


def spot_basket():
    c = blank(SPOT, SPOT)
    rows = basket()
    place(c, rows, 6, 52 - len(rows) + 1)
    return rows_of(c)


# A magnifier over a shirt tag: a strip of shirt collar with the tag sewn on, the brass-ringed lens over its size.
COLLAR_STRIP = [
    "o" * 44,
    "o" + "v" * 42 + "o",
    "o" + "vvvCv" * 8 + "vv" + "o",
    "o" + "V" * 42 + "o",
    "o" * 44,
]
SHIRT_TAG = [  # 30 wide, wider than the lens so their outlines never run side by side
    "o" * 30,
    "o" + "c" * 26 + "CCo",
    "oc" + "o" * 25 + "CCo",
    "o" + "c" * 26 + "CCo",
    "o" + "cCCCcCCCCcCCCcCCCCCcCCcccc" + "CCo",
    "o" + "c" * 26 + "CCo",
    "o" + "cCCCCCcCCCCcCCCCCCcccccccc" + "CCo",
    "o" + "c" * 26 + "CCo",
    "o" + "cCCcCCCCcCCCCcCCCcCCcccccc" + "CCo",
] + ["o" + "c" * 26 + "CCo"] * 10 + [
    "o" + "C" * 28 + "o",
    "o" * 30,
]
# Through the glass: the tag's paper and its size, M, blown up, with a glint of lamp light top left. Drawn with
# L for the paper and c for the glint, then the two keys are swapped.
LENS = [r.translate(str.maketrans("Lc", "cL")) for r in [
    ".........ooooooo.........",
    ".......oooyyyyyooo.......",
    ".....ooyyybbbbbyyyoo.....",
    "....ooybbbooooobbbyoo....",
    "...oyybbooLLLLLoobbyyo...",
    "..ooybooLLLLLLLLLoobyoo..",
    "..oybooLLLLLLLLLLLoobyo..",
    ".oybboLLcLLLLLLLLLLobbyo.",
    ".oyboLLcLLLLLLLLLLLLobyo.",
    "ooyboLcLLRRLLLLLRRLLobyoo",
    "oyboLLLLLRRRLLLRRRLLLobyo",
    "oyboLLLLLRRRRLRRRRLLLobyo",
    "oyboLLLLLRRLRRRLRRLLLobyo",
    "oyboLLLLLRRLLRLLRRLLLobyo",
    "oyboLLLLLRRLLLLLRRLLLobyo",
    "ooyboLLLLRRLLLLLRRLLobyoo",
    ".oyboLLLLRRLLLLLRRLLobyo.",
    ".oybboLLLLLLLLLLLLLobbyo.",
    "..oybooLLLLLLLLLLLoobyo..",
    "..ooybooLLLLLLLLLoobyoo..",
    "...oyybbooLLLLLoobbyyo...",
    "....ooybbbooooobbbyoo....",
    ".....ooyyybbbbbyyyoo.....",
    ".......oooyyyyyooo.......",
    ".........ooooooo.........",
]]
HANDLE = [  # leaves the lens's lower right at 45 degrees
    "obb...",
    "oBBo..",
    ".olmo.",
    "..olmo",
    "...olmo",
    "....olmo",
    ".....olmo",
    "......olmo",
    ".......olmo",
    "........olwo",
    ".........owwo",
    "..........ooo",
]


def spot_magnifier():
    c = blank(SPOT, SPOT)
    lens_x, lens_y = 16, 20                      # over the lower half of the tag
    place(c, COLLAR_STRIP, 10, 8)
    place(c, SHIRT_TAG, 13, 11)
    place(c, HANDLE, lens_x + 20, lens_y + 20)   # drawn first, so the lens's ring covers where it joins
    place(c, LENS, lens_x, lens_y)
    return rows_of(c)


SPOTS = {
    "hanger": spot_hanger,
    "shirts": spot_shirts,
    "shoebox": spot_shoebox,
    "basket": spot_basket,
    "magnifier": spot_magnifier,
}

# ---------------------------------------------------------------------------------------------------------------


def pieces():
    """name -> rows of keys at native size, for the banner and every spot."""
    out = {"banner": banner_rows()}
    for name, fn in SPOTS.items():
        out["empty_" + name] = fn()
    return out


def check(name, rows):
    width = len(rows[0])
    for r in rows:
        if len(r) != width:
            raise ValueError("%s: ragged row %r" % (name, r))
        bad = set(r) - set(KEYS) - {"."}
        if bad:
            raise ValueError("%s: unknown keys %s" % (name, "".join(sorted(bad))))
    return rows


def native(name):
    """One piece's rows of palette keys at native size (name: 'banner' or 'empty_<spot>')."""
    return check(name, pieces()[name])


def render(rows, theme, scale):
    """Rows of keys -> (width, height, rows of RGBA tuples), each native pixel a scale x scale block."""
    pal = colours(theme)
    out = []
    for r in rows:
        line = []
        for k in r:
            line.extend([(0, 0, 0, 0) if k == "." else pal[k] + (255,)] * scale)
        for _ in range(scale):
            out.append(list(line))
    return len(out[0]), len(out), out


def file_name(name, theme, scale):
    return "%s_%s@%dx.png" % (name, theme, scale)


def manifests():
    banner = native("banner")
    return {
        "banner": {
            "piece": "banner",
            "pixel_pt": PIXEL_PT,
            "size_pt": [len(banner[0]) * PIXEL_PT, len(banner) * PIXEL_PT],
            "resizing": "none",
            "themes": list(THEMES),
            "files": "banner_<theme>@2x.png, banner_<theme>@3x.png",
        },
        "empty": {
            "piece": "empty",
            "pixel_pt": PIXEL_PT,
            "size_pt": [SPOT * PIXEL_PT, SPOT * PIXEL_PT],
            "resizing": "none",
            "spots": list(SPOTS),
            "themes": list(THEMES),
            "files": "empty_<spot>_<theme>@2x.png, empty_<spot>_<theme>@3x.png",
        },
    }


def build(out_dir=ART):
    """Write the banner and every spot for every theme at @2x and @3x, and the two manifests."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, rows in pieces().items():
        check(name, rows)
        for theme in THEMES:
            for s in SCALES:
                w, h, px = render(rows, theme, s * PIXEL_PT)
                path = os.path.join(out_dir, file_name(name, theme, s))
                with open(path, "wb") as f:
                    f.write(png_bytes(w, h, px))
                written.append(path)
    for name, m in manifests().items():
        path = os.path.join(out_dir, name + ".json")
        with open(path, "w") as f:
            json.dump(m, f, indent=2)
            f.write("\n")
        written.append(path)
    return written


# ---------------------------------------------------------------------------------------------------------------
# Contact sheets: the banner, then the five spots in a row, at 3x on the theme's paper.

def contact_sheet(theme, zoom=3):
    paper = rgb(PALETTES[theme]["paper"]) + (255,)
    p = pieces()
    banner = p["banner"]
    spots = [p["empty_" + n] for n in SPOTS]
    strip = ["....".join(s[y] for s in spots) for y in range(SPOT)]
    width = max(len(banner[0]), len(strip[0])) + 8
    lines = ["." * width] * 4
    lines += ["...." + r + "." * (width - 4 - len(r)) for r in banner]
    lines += ["." * width] * 6
    lines += ["...." + r + "." * (width - 4 - len(r)) for r in strip]
    lines += ["." * width] * 4
    _, _, px = render(lines, theme, zoom)
    px = [[paper if q[3] == 0 else q for q in row] for row in px]
    return len(px[0]), len(px), px


def write_sheets(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for theme in THEMES:
        w, h, px = contact_sheet(theme)
        path = os.path.join(out_dir, "scenes-%s.png" % theme)
        with open(path, "wb") as f:
            f.write(png_bytes(w, h, px))
        paths.append(path)
    return paths


def main(argv):
    for p in build():
        print(os.path.relpath(p, ROOT))
    if "--sheets" in argv:
        for p in write_sheets(argv[argv.index("--sheets") + 1]):
            print(p)


if __name__ == "__main__":
    main(sys.argv[1:])
