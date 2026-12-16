"""The pixel art scenes (F61b): tools/pixelart/scenes.py and the banner and empty-state spot PNGs it wrote to
app/OutfitBuddy/Resources/art/.

Checks every piece in every theme at @2x and @3x: the size (the banner 180x60 native, each spot 64x64), only the
theme's palette colours, every pixel fully opaque or fully see-through, nearest-neighbour blocks, the PNGs and
manifests on disk match what scenes.py draws now, outlines one pixel wide, and that each scene holds its parts."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "pixelart"))

import build  # noqa: E402
import palettes  # noqa: E402
import scenes  # noqa: E402

SPOTS = ("hanger", "shirts", "shoebox", "basket", "magnifier")
NAMES = ("banner",) + tuple("empty_" + s for s in SPOTS)
SIZES = {"banner": (180, 60)}
SIZES.update({"empty_" + s: (64, 64) for s in SPOTS})


class PixelArtScenesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {n: scenes.native(n) for n in NAMES}

    def png(self, name, theme, scale):
        return build.read_png(os.path.join(scenes.ART, scenes.file_name(name, theme, scale)))

    def test_scene_palettes(self):
        """Each theme's scene colours add to its frame palette: all distinct, 16 colours at most."""
        self.assertEqual(set(scenes.SCENE_PALETTES), set(palettes.THEMES))
        for theme in palettes.THEMES:
            cols = scenes.colours(theme)
            self.assertEqual(set(cols), set(palettes.KEYS) | set(scenes.SCENE_KEYS))
            self.assertEqual(len(set(cols.values())), len(cols), theme + ": two keys share a colour")
            self.assertLessEqual(len(cols), 16)
            self.assertNotIn(palettes.rgb(palettes.PALETTES[theme]["paper"]), cols.values(),
                             theme + ": a sprite colour is the page colour, so it would vanish")

    def test_every_spot(self):
        self.assertEqual(tuple(scenes.SPOTS), SPOTS)

    def test_sizes(self):
        for name in NAMES:
            rows = self.rows[name]
            self.assertEqual((len(rows[0]), len(rows)), SIZES[name], name)
            self.assertEqual({len(r) for r in rows}, {SIZES[name][0]}, name + ": ragged rows")
            for theme in palettes.THEMES:
                for s in (2, 3):
                    w, h, _ = self.png(name, theme, s)
                    k = s * scenes.PIXEL_PT
                    self.assertEqual((w, h), (SIZES[name][0] * k, SIZES[name][1] * k), (name, theme, s))

    def test_only_palette_colours(self):
        """Every pixel is one of the theme's colours at full opacity, or fully see-through (no blur, no fading)."""
        for name in NAMES:
            for theme in palettes.THEMES:
                allowed = {c + (255,) for c in scenes.colours(theme).values()}
                for s in (2, 3):
                    _, _, px = self.png(name, theme, s)
                    for row in px:
                        for p in row:
                            if p[3] == 0:
                                continue
                            self.assertIn(p, allowed, (name, theme, s))

    def test_nearest_neighbour_blocks(self):
        """Each native pixel is a solid k x k block, the one the native rows give."""
        for name in NAMES:
            rows = self.rows[name]
            for theme in palettes.THEMES:
                pal = scenes.colours(theme)
                for s in (2, 3):
                    k = s * scenes.PIXEL_PT
                    _, _, px = self.png(name, theme, s)
                    for y, r in enumerate(rows):
                        for x, key in enumerate(r):
                            want = (0, 0, 0, 0) if key == "." else pal[key] + (255,)
                            block = {px[y * k + dy][x * k + dx] for dy in range(k) for dx in range(k)}
                            self.assertEqual(block, {want}, (name, theme, s, x, y))

    def test_pngs_are_up_to_date(self):
        """The committed PNGs and manifests are what scenes.py writes now."""
        with tempfile.TemporaryDirectory() as tmp:
            scenes.build(tmp)
            names = sorted(os.listdir(tmp))
            self.assertEqual(len(names), len(NAMES) * len(palettes.THEMES) * 2 + 2)
            for name in names:
                with open(os.path.join(tmp, name), "rb") as a, open(os.path.join(scenes.ART, name), "rb") as b:
                    self.assertEqual(a.read(), b.read(), name + " is stale: run python3 tools/pixelart/scenes.py")

    def test_manifests(self):
        with open(os.path.join(scenes.ART, "banner.json")) as f:
            banner = json.load(f)
        with open(os.path.join(scenes.ART, "empty.json")) as f:
            empty = json.load(f)
        self.assertEqual(banner["size_pt"], [180 * scenes.PIXEL_PT, 60 * scenes.PIXEL_PT])
        self.assertEqual(empty["size_pt"], [64 * scenes.PIXEL_PT, 64 * scenes.PIXEL_PT])
        self.assertEqual(empty["spots"], list(SPOTS))

    def test_outlines_are_one_pixel(self):
        """Pixel art rule: the outline key never forms a 2x2 block (lines stay 1px wide)."""
        for name in NAMES:
            rows = self.rows[name]
            for y in range(len(rows) - 1):
                for x in range(len(rows[0]) - 1):
                    quad = {rows[y][x], rows[y][x + 1], rows[y + 1][x], rows[y + 1][x + 1]}
                    self.assertNotEqual(quad, {"o"}, (name, x, y))

    def test_banner_parts(self):
        rows = self.rows["banner"]
        text = "\n".join(rows)
        # Floorboards along the bottom, no holes.
        self.assertNotIn(".", "".join(rows[scenes.FLOOR_Y:]))
        # The THRIFT tag: the word in rust on the cream paper.
        tag = scenes.tag()
        word = [r[7:7 + 23] for r in tag[3:8]]
        self.assertEqual([w.replace("c", ".") for w in word], [  # T H R I F T
            "RRR.R.R.RR..RRR.RRR.RRR",
            ".R..R.R.R.R..R..R....R.",
            ".R..RRR.RR...R..RR...R.",
            ".R..R.R.R.R..R..R....R.",
            ".R..R.R.R.R.RRR.R....R.",
        ])
        self.assertIn("c", "".join(tag))
        # The plant's leaves and pot, the lamp's light, brass hooks, five shirts' cloth colours.
        for key in "vVrRLbcC":
            self.assertIn(key, text, key)
        # The shirts hang from the rail: a hook pixel sits on each shirt's column right above the rail.
        for i in range(5):
            self.assertEqual(rows[9][32 + 17 * i + 7], "b", "shirt %d has no hook over the rail" % i)

    def test_spots_have_their_subject_in_the_middle(self):
        """Each spot leaves a see-through border and draws something on every quarter's edge of the middle."""
        for s in SPOTS:
            rows = self.rows["empty_" + s]
            self.assertEqual(rows[0] + rows[-1], "." * 128, s + ": touches the top or bottom edge")
            self.assertEqual("".join(r[0] + r[-1] for r in rows), "." * 128, s + ": touches a side")
            drawn = [(x, y) for y, r in enumerate(rows) for x, k in enumerate(r) if k != "."]
            self.assertGreater(len(drawn), 400, s + ": nearly empty")
            cx = sum(x for x, _ in drawn) / len(drawn)
            cy = sum(y for _, y in drawn) / len(drawn)
            self.assertTrue(20 <= cx <= 44 and 20 <= cy <= 44, (s, cx, cy))


if __name__ == "__main__":
    unittest.main()
