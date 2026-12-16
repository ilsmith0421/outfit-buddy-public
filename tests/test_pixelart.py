"""The pixel art frames (F61a): tools/pixelart/build.py and the PNGs it wrote to app/OutfitBuddy/Resources/art/.

Checks every piece in every theme at @2x and @3x: the size, only the theme's palette colours (every pixel fully
opaque or fully see-through, so no blur or anti-aliasing), nearest-neighbour scaling (each native pixel a solid
block), the PNGs on disk match what build.py draws now, and the 9-slice insets in each piece's manifest."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "pixelart"))

import build  # noqa: E402
import palettes  # noqa: E402

PIECES = ("frame", "rail", "floor")


class PixelArtTest(unittest.TestCase):
    def png(self, piece, theme, scale):
        return build.read_png(os.path.join(build.ART, build.file_name(piece, theme, scale)))

    def manifest(self, piece):
        with open(os.path.join(build.ART, piece + ".json")) as f:
            return json.load(f)

    def test_every_theme_has_a_small_palette(self):
        self.assertEqual(set(palettes.PALETTES), {"thrift", "backroom", "linen"})
        for theme in palettes.THEMES:
            cols = palettes.colours(theme)
            self.assertEqual(set(cols), set(palettes.KEYS))
            self.assertEqual(len(set(cols.values())), len(cols), theme + ": two keys share a colour")
            self.assertLessEqual(len(cols), 16)

    def test_sizes(self):
        for piece in PIECES:
            rows = build.native(piece)
            for theme in palettes.THEMES:
                for s in (2, 3):
                    w, h, _ = self.png(piece, theme, s)
                    k = s * build.PIXEL_PT
                    self.assertEqual((w, h), (len(rows[0]) * k, len(rows) * k), (piece, theme, s))

    def test_only_palette_colours(self):
        for piece in PIECES:
            for theme in palettes.THEMES:
                allowed = {c + (255,) for c in palettes.colours(theme).values()}
                for s in (2, 3):
                    _, _, px = self.png(piece, theme, s)
                    for row in px:
                        for p in row:
                            if p[3] == 0:
                                continue
                            self.assertIn(p, allowed, (piece, theme, s))

    def test_nearest_neighbour_blocks(self):
        """Each native pixel is a solid k x k block, the same one the native rows give."""
        for piece in PIECES:
            rows = build.native(piece)
            for theme in palettes.THEMES:
                pal = palettes.colours(theme)
                for s in (2, 3):
                    k = s * build.PIXEL_PT
                    _, _, px = self.png(piece, theme, s)
                    for y, r in enumerate(rows):
                        for x, key in enumerate(r):
                            want = (0, 0, 0, 0) if key == "." else pal[key] + (255,)
                            block = {px[y * k + dy][x * k + dx] for dy in range(k) for dx in range(k)}
                            self.assertEqual(block, {want}, (piece, theme, s, x, y))

    def test_pngs_are_up_to_date(self):
        """The committed PNGs and manifests are what build.py writes now."""
        with tempfile.TemporaryDirectory() as tmp:
            build.build(tmp)
            for name in sorted(os.listdir(tmp)):
                with open(os.path.join(tmp, name), "rb") as a, open(os.path.join(build.ART, name), "rb") as b:
                    self.assertEqual(a.read(), b.read(), name + " is stale: run python3 tools/pixelart/build.py")

    def test_outlines_are_one_pixel(self):
        """Pixel art rule: the outline key never forms a 2x2 block (lines stay 1px wide)."""
        for piece in PIECES:
            rows = build.native(piece)
            for y in range(len(rows) - 1):
                for x in range(len(rows[0]) - 1):
                    quad = {rows[y][x], rows[y][x + 1], rows[y + 1][x], rows[y + 1][x + 1]}
                    self.assertNotEqual(quad, {"o"}, (piece, x, y))

    def test_frame_nine_slice(self):
        rows = build.native("frame")
        m = self.manifest("frame")
        i = build.FRAME_INSET
        self.assertEqual(m["cap_insets_pt"], {s: i * build.PIXEL_PT for s in ("top", "left", "bottom", "right")})
        self.assertEqual(m["size_pt"], [len(rows[0]) * build.PIXEL_PT, len(rows) * build.PIXEL_PT])
        self.assertEqual(m["outset_pt"], build.FRAME_MARGIN * build.PIXEL_PT)
        self.assertEqual(m["resizing"], "tile")
        h, w = len(rows), len(rows[0])
        self.assertGreater(w - 2 * i, 0)
        self.assertGreater(h - 2 * i, 0)
        # The middle is see-through: the card or mannequin shows through it.
        for y in range(i, h - i):
            self.assertEqual(rows[y][i:w - i], "." * (w - 2 * i))
        # The wood band: from the margin in, an outline, wood, and an inner outline, on every side.
        mg = build.FRAME_MARGIN
        mid_x, mid_y = w // 2, h // 2
        top = "".join(rows[y][mid_x] for y in range(i))
        bottom = "".join(rows[h - 1 - y][mid_x] for y in range(i))
        left = rows[mid_y][:i]
        right = rows[mid_y][w - i:][::-1]
        for side, band in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
            self.assertEqual(band[:mg], "." * mg, side)
            self.assertEqual(band[mg], "o", side)
            self.assertEqual(band[i - 1], "o", side)
            self.assertTrue(set(band[mg + 1:i - 1]) <= set("swmlg"), side + ": " + band)
        # Brass hanger-hook corners: brass in every corner, and the top two have a hook in the margin.
        for cy, cx in ((0, 0), (0, w - i), (h - i, 0), (h - i, w - i)):
            corner = "".join(rows[y][cx:cx + i] for y in range(cy, cy + i))
            self.assertTrue(set(corner) & set("Bby"), (cy, cx))
        for cx in (0, w - i):
            hook = "".join(rows[y][cx:cx + i] for y in range(mg))
            self.assertTrue(set(hook) & set("Bby"), "no hook at top corner %d" % cx)

    def test_frame_edges_tile(self):
        """The middle band of each edge tiles: growing the frame repeats it with no seam."""
        rows = build.native("frame")
        i = build.FRAME_INSET
        grown = build.nine_slice(rows, (i, i, i, i), 2 * i + 3 * (len(rows[0]) - 2 * i), 2 * i + 20)
        for a, b in ((slice(0, i), slice(0, i)), (slice(0, i), slice(-i, None)),
                     (slice(-i, None), slice(0, i)), (slice(-i, None), slice(-i, None))):
            self.assertEqual([r[b] for r in grown[a]], [r[b] for r in rows[a]], "a corner changed")
        m = len(rows[0]) - 2 * i
        for y in list(range(i)) + list(range(len(grown) - i, len(grown))):
            edge = grown[y][i:-i]
            self.assertEqual(edge, edge[:m] * 3, "top or bottom edge does not repeat")
        for x in list(range(i)) + list(range(len(grown[0]) - i, len(grown[0]))):
            col = "".join(r[x] for r in grown[i:-i])
            self.assertEqual(col, (col[:m] * 3)[:len(col)], "side edge does not repeat")
        for r in grown[i:-i]:
            self.assertEqual(r[i:-i].strip("."), "")

    def test_rail_and_floor(self):
        rail = build.native("rail")
        m = self.manifest("rail")
        cap = build.RAIL_CAP * build.PIXEL_PT
        self.assertEqual(m["cap_insets_pt"], {"top": 0, "left": cap, "bottom": 0, "right": cap})
        # A wall bracket at each end, and a hanger hooked on the rod in the middle tile.
        for cap in ([r[:build.RAIL_CAP] for r in rail], [r[-build.RAIL_CAP:] for r in rail]):
            self.assertTrue(set("".join(cap)) & set("Bby"), "no brass wall bracket")
            self.assertEqual(cap[0], "." * build.RAIL_CAP)
        tile = [r[build.RAIL_CAP:-build.RAIL_CAP] for r in rail]
        self.assertTrue(any(set(r) == {"y"} for r in tile), "no brass rod across the tile")
        self.assertTrue(any(set(r) & set("lmw") for r in tile), "no wooden hanger")
        floor = build.native("floor")
        m = self.manifest("floor")
        self.assertEqual(m["resizing"], "tile")
        self.assertEqual(m["size_pt"], [len(floor[0]) * build.PIXEL_PT, len(floor) * build.PIXEL_PT])
        self.assertEqual(m["cap_insets_pt"], {"top": 0, "left": 0, "bottom": 0, "right": 0})
        self.assertNotIn(".", "".join(floor), "the floor strip has a see-through hole")
        # Dithered lamp light: a checkerboard row of glow and wood light.
        self.assertIn("glglgl", "".join(floor))


if __name__ == "__main__":
    unittest.main()
