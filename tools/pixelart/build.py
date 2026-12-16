"""Draw Outfit Buddy's pixel art and write it as @2x/@3x PNGs (F61a: the frames).

    python3 tools/pixelart/build.py                  # writes app/OutfitBuddy/Resources/art/
    python3 tools/pixelart/build.py --sheets DIR     # also writes a contact sheet PNG per theme to DIR

Every sprite is hand-placed pixels at native size, written below as rows of palette keys (palettes.py; '.' is
see-through). One native pixel is PIXEL_PT points on screen, so @2x scales by 2*PIXEL_PT and @3x by 3*PIXEL_PT,
nearest-neighbour: no blur, no anti-aliasing, every pixel fully opaque or fully see-through. Lamp light is a
checkerboard dither between two wood colours. Standard library only (zlib PNGs), so it runs anywhere.

The pieces:
  frame_<theme>  9-slice walnut wood frame with brass hanger-hook corners, for cards and the mannequin view.
  rail_<theme>   3-slice hanger rail (wall brackets, brass rod, a wooden hanger per tile) over the Outfit view.
  floor_<theme>  floorboard strip that tiles sideways, behind the tab bar.
Each piece also gets <piece>.json beside the PNGs: its size, cap insets and outset in points, for the screens.
"""
import json
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from palettes import THEMES, colours, rgb, PALETTES  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ART = os.path.join(ROOT, "app", "OutfitBuddy", "Resources", "art")

PIXEL_PT = 2          # one native pixel is 2 points: chunky enough to read as pixel art on a phone
SCALES = (2, 3)       # @2x and @3x

# ---------------------------------------------------------------------------------------------------------------
# The frame: 26x26 native. From the outside in, each side is 3px of margin (only the hooks use it), a 1px outline,
# 4px of wood and a 1px inner outline: 9px, the cap inset. The middle 8x8 is see-through and tiles.
# Light comes from above: the top edge is in the lamp's glow (dithered), the bottom edge in shadow.

FRAME_INSET = 9       # native pixels, every side
FRAME_MARGIN = 3      # native pixels outside the wood, see-through except at the hooks

FRAME_TL = [  # brass plate with a hanger hook rising out of it
    ".oooo....",
    "oybbbo...",
    "ob..Bo...",
    ".o.oBoooo",
    "...oyyybo",
    "...oybbBo",
    "...oyboBo",
    "...obBBBo",
    "...oooooo",
]
FRAME_TR = [
    "....oooo.",
    "...obbbyo",
    "...oB..bo",
    "ooooBo.o.",
    "oyyybo...",
    "oybbBo...",
    "oyboBo...",
    "obBBBo...",
    "oooooo...",
]
FRAME_BL = [  # plain brass plates with a screw at the bottom corners
    "...oooooo",
    "...oyyybo",
    "...oybbBo",
    "...oyboBo",
    "...obBBBo",
    "...oooooo",
    ".........",
    ".........",
    ".........",
]
FRAME_BR = [
    "oooooo...",
    "oyyybo...",
    "oybbBo...",
    "oyboBo...",
    "obBBBo...",
    "oooooo...",
    ".........",
    ".........",
    ".........",
]
FRAME_TOP = [  # 8 wide, tiles sideways
    "........",
    "........",
    "........",
    "oooooooo",
    "gggggggg",
    "glglglgl",
    "llmlllml",
    "wwwswwww",
    "oooooooo",
]
FRAME_BOTTOM = [
    "oooooooo",
    "wwwwwwww",
    "mmwmmmmw",
    "wwwwswww",
    "ssssssss",
    "oooooooo",
    "........",
    "........",
    "........",
]
FRAME_LEFT = [  # 8 tall, tiles downwards
    "...olmwso",
    "...olmwso",
    "...olwwso",
    "...olmwso",
    "...olmwso",
    "...olmmso",
    "...olmwso",
    "...ollwso",
]
FRAME_RIGHT = [
    "oswmwo...",
    "oswmwo...",
    "osswwo...",
    "oswmwo...",
    "oswmmo...",
    "oswmwo...",
    "oswwwo...",
    "oswmwo...",
]


def frame_rows():
    middle = ["." * 8] * 8
    rows = []
    for a, b, c in zip(FRAME_TL, FRAME_TOP, FRAME_TR):
        rows.append(a + b + c)
    for a, b, c in zip(FRAME_LEFT, middle, FRAME_RIGHT):
        rows.append(a + b + c)
    for a, b, c in zip(FRAME_BL, FRAME_BOTTOM, FRAME_BR):
        rows.append(a + b + c)
    return rows


# ---------------------------------------------------------------------------------------------------------------
# The hanger rail: 36x14 native. A wall bracket at each end (6 wide, the cap insets), and a 24-wide middle tile of
# brass rod with one wooden hanger hooked over it.

RAIL_CAP = 6

RAIL_LEFT = [
    "......",
    "oooo..",
    "oyBo..",
    "oyBooo",
    "oyboyy",
    "oyBobb",
    "oyBoBB",
    "oyBooo",
    "obBo..",
    "oooo..",
    "......",
    "......",
    "......",
    "......",
]
RAIL_TILE = [
    "..........ooo...........",
    ".........oybbo..........",
    ".........ob.Bo..........",
    "oooooooooooooooooooooooo",
    "yyyyyyyyyyyyyyyyyyyyyyyy",
    "bbbybbbbbbbbbbbbbbbybbbb",
    "BBBBBBBBBBBBBBBBBBBBBBBB",
    "oooooooooooBoooooooooooo",
    "...........obo..........",
    "..........ooloo.........",
    "........oolglgloo.......",
    "......oollllmllllloo....",
    "....oowwwwwmwmwwwwwoo...",
    "......ooooooooooooo.....",
]


def mirror(rows):
    return [r[::-1] for r in rows]


def rail_rows():
    return [a + b + c for a, b, c in zip(RAIL_LEFT, RAIL_TILE, mirror(RAIL_LEFT))]


# ---------------------------------------------------------------------------------------------------------------
# The floorboards: a 32x24 tile. Three boards with staggered joints; the lamp's glow on the top board fades down
# through dithered rows into the shadow of the bottom board.

FLOOR = [
    "oooooooooooooooooooooooooooooooo",
    "oggggggggggggggggggggggggggggggg",
    "olglglglglglglglglglglglglglglgl",
    "ollllllllllmmlllllllllllllllllll",
    "omlmlmlmlmlmlmlmlmlmlmlmlmlmlmlm",
    "ommmmmmmmmmmmmmmmmmmmmwwmmmmmmmm",
    "owwwwwwwwwwwwwwwwwwwwwwwwwwwwwww",
    "oooooooooooooooooooooooooooooooo",
    "lllllllllllllllllollllllllllllll",
    "lmlmlmlmlmlmlmlmlomlmlmlmlmlmlml",
    "mmmmmmwwmmmmmmmmmommmmmmmmmmmmmm",
    "mwmwmwmwmwmwmwmwmowmwmwmwmwmwmwm",
    "wwwwwwwwwwwwwwwwwowwwwwwwwwwwwww",
    "wwwwwwwwwwwwwwwwwowwwwwwwwwswwww",
    "oooooooooooooooooooooooooooooooo",
    "mmmmmmmmommmmmmmmmmmmmmmmmmmmmmm",
    "mwmwmwmwowmwmwmwmwmwmwmwmwmwmwmw",
    "wwwwwwwwowwwwwwwwwwwwwwwwwwwwwww",
    "wwwwswwwowwwwwwwwwwwwwwsswwwwwww",
    "wswswswsowswswswswswswswswswswsw",
    "ssssssssosssssssssssssssssssssss",
    "ssssssssosssssssssssssssssssssss",
    "oooooooooooooooooooooooooooooooo",
    "ssssssssssssssssssssssssssssssss",
]

# ---------------------------------------------------------------------------------------------------------------

PIECES = {
    # name: (rows, cap insets in native pixels top/left/bottom/right, outset, how the middle grows)
    "frame": (frame_rows, (FRAME_INSET, FRAME_INSET, FRAME_INSET, FRAME_INSET), FRAME_MARGIN, "tile"),
    "rail": (rail_rows, (0, RAIL_CAP, 0, RAIL_CAP), 0, "tile"),
    "floor": (lambda: list(FLOOR), (0, 0, 0, 0), 0, "tile"),
}


def native(piece):
    """The piece's rows of palette keys at native size."""
    rows = PIECES[piece][0]()
    width = len(rows[0])
    for r in rows:
        if len(r) != width:
            raise ValueError("%s: ragged row %r" % (piece, r))
        bad = set(r) - set(".oswmlgBby")
        if bad:
            raise ValueError("%s: unknown keys %s" % (piece, "".join(sorted(bad))))
    return rows


def render(rows, theme, scale):
    """Rows of keys -> (width, height, rows of RGBA tuples), each native pixel a scale x scale block."""
    pal = colours(theme)
    out = []
    for r in rows:
        line = []
        for k in r:
            px = (0, 0, 0, 0) if k == "." else pal[k] + (255,)
            line.extend([px] * scale)
        for _ in range(scale):
            out.append(list(line))
    return len(out[0]), len(out), out


def png_bytes(width, height, pixels):
    """RGBA 8-bit, non-interlaced, filter 0 on every row."""
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for px in row:
            raw.extend(px)

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def read_png(path):
    """(width, height, rows of RGBA tuples) for an 8-bit RGBA or RGB non-interlaced PNG (all five filters)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG: " + path)
    pos, idat, ihdr = 8, b"", None
    while pos < len(data):
        n, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat += body
        pos += 12 + n
    width, height, depth, ctype, _, _, interlace = ihdr
    if depth != 8 or ctype not in (2, 6) or interlace:
        raise ValueError("unsupported PNG %s: depth %d type %d interlace %d" % (path, depth, ctype, interlace))
    bpp = 4 if ctype == 6 else 3
    raw = zlib.decompress(idat)
    stride = width * bpp
    prev = bytearray(stride)
    rows = []
    for y in range(height):
        ftype = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ftype == 1:
                line[i] = (line[i] + a) & 255
            elif ftype == 2:
                line[i] = (line[i] + b) & 255
            elif ftype == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ftype == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 255
        rows.append([tuple(line[x * bpp:(x + 1) * bpp]) + (() if bpp == 4 else (255,)) for x in range(width)])
        prev = line
    return width, height, rows


def file_name(piece, theme, scale):
    return "%s_%s@%dx.png" % (piece, theme, scale)


def manifest(piece):
    """What the screens need to lay the piece out, in points."""
    rows = native(piece)
    _, insets, outset, mode = PIECES[piece]
    t, l, b, r = insets
    return {
        "piece": piece,
        "pixel_pt": PIXEL_PT,
        "size_pt": [len(rows[0]) * PIXEL_PT, len(rows) * PIXEL_PT],
        "cap_insets_pt": {"top": t * PIXEL_PT, "left": l * PIXEL_PT, "bottom": b * PIXEL_PT, "right": r * PIXEL_PT},
        "outset_pt": outset * PIXEL_PT,
        "resizing": mode,
        "themes": list(THEMES),
        "files": "%s_<theme>@2x.png, %s_<theme>@3x.png" % (piece, piece),
    }


def build(out_dir=ART):
    """Write every piece for every theme at @2x and @3x, and each piece's manifest. Returns the paths written."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for piece in PIECES:
        rows = native(piece)
        for theme in THEMES:
            for s in SCALES:
                w, h, px = render(rows, theme, s * PIXEL_PT)
                path = os.path.join(out_dir, file_name(piece, theme, s))
                with open(path, "wb") as f:
                    f.write(png_bytes(w, h, px))
                written.append(path)
        path = os.path.join(out_dir, piece + ".json")
        with open(path, "w") as f:
            json.dump(manifest(piece), f, indent=2)
            f.write("\n")
        written.append(path)
    return written


# ---------------------------------------------------------------------------------------------------------------
# Contact sheets: each piece at 4x on the theme's paper, then a mock-up of the pieces laid out the way the screens
# will use them (a framed card grown with its tiles, the rail across the top, the floor along the bottom).

def nine_slice(rows, insets, width, height):
    """Grow rows to width x height native pixels, tiling the middle row and column bands (no stretching)."""
    t, l, b, r = insets
    h0, w0 = len(rows), len(rows[0])
    mw, mh = w0 - l - r, h0 - t - b

    def src(i, n, lo, hi, m):
        if i < lo:
            return i
        if i >= n - hi:
            return lo + m + hi - (n - i)
        return lo + (i - lo) % m if m else lo

    out = []
    for y in range(height):
        sy = src(y, height, t, b, mh)
        out.append("".join(rows[sy][src(x, width, l, r, mw)] for x in range(width)))
    return out


def contact_sheet(theme, zoom=4):
    """(width, height, pixels) of one theme's sheet."""
    paper = rgb(PALETTES[theme]["paper"]) + (255,)
    frame, rail, floor = native("frame"), native("rail"), native("floor")
    scene_w = 2 * RAIL_CAP + 3 * len(RAIL_TILE[0])   # whole hangers only
    rail_grown = nine_slice(rail, PIECES["rail"][1], scene_w, len(rail))
    card = nine_slice(frame, PIECES["frame"][1], 60, 44)
    floor_grown = nine_slice(floor, PIECES["floor"][1], scene_w, len(floor))
    scene = [r for r in rail_grown] + ["." * scene_w] * 2
    pad = (scene_w - 60) // 2
    scene += ["." * pad + r + "." * (scene_w - 60 - pad) for r in card]
    scene += ["." * scene_w] * 4 + floor_grown
    # Top band: the three pieces at native size, side by side, with 4px gaps.
    parts = [frame, rail, floor]
    band_h = max(len(p) for p in parts)
    band = []
    for y in range(band_h):
        band.append("....".join(p[y] if y < len(p) else "." * len(p[0]) for p in parts))
    band_w = len(band[0])
    width = max(band_w, scene_w) + 8
    lines = ["." * width] * 4
    lines += ["...." + r + "." * (width - 4 - band_w) for r in band]
    lines += ["." * width] * 8
    lines += ["...." + r + "." * (width - 4 - scene_w) for r in scene]
    lines += ["." * width] * 4
    _, _, px = render(lines, theme, zoom)
    px = [[paper if p[3] == 0 else p for p in row] for row in px]
    return len(px[0]), len(px), px


def write_sheets(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for theme in THEMES:
        w, h, px = contact_sheet(theme)
        path = os.path.join(out_dir, "contact-%s.png" % theme)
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
