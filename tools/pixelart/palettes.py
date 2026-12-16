"""The pixel art's palettes: one small palette per app theme (F60's Thrift Shop, Back Room and Linen).

Every sprite in build.py is drawn with the one-letter keys below, never with a colour, so each theme gets the same
hand-placed pixels in its own colours. An asset may use only its theme's colours (tests/test_pixelart.py checks).

Keys:
  o  outline (the 1px line around every shape and the gaps between floorboards)
  s  wood shadow     w  wood     m  wood mid     l  wood light     g  wood in the lamp's glow
  B  brass shadow    b  brass    y  brass light
`paper` is the theme's page colour. No sprite uses it: it is only the contact sheet's background.
"""

KEYS = "oswmlgBby"

PALETTES = {
    # Warm cream paper, walnut wood, mustard brass, lamp light on the wood.
    "thrift": {
        "name": "Thrift Shop",
        "paper": "f5efe6",
        "o": "2a1a12",
        "s": "4a2c1c",
        "w": "6b4026",
        "m": "86532f",
        "l": "a86b3c",
        "g": "d0924e",
        "B": "7a5a1c",
        "b": "c9962e",
        "y": "f0c860",
    },
    # Dark: deep brown-black wood, the lamp's amber on the lit edges.
    "backroom": {
        "name": "Back Room",
        "paper": "1c1512",
        "o": "0e0907",
        "s": "24160f",
        "w": "3a2418",
        "m": "4e3020",
        "l": "6a4128",
        "g": "c07a2c",
        "B": "5a3f14",
        "b": "a8782a",
        "y": "e8a940",
    },
    # Light: oat-coloured oak, brushed brass with a sage cast.
    "linen": {
        "name": "Linen",
        "paper": "eeeadf",
        "o": "3d3a2e",
        "s": "7d6a4f",
        "w": "a08660",
        "m": "b89c74",
        "l": "d2b98f",
        "g": "ecdcb4",
        "B": "6f7350",
        "b": "a9a46a",
        "y": "dcd8a0",
    },
}

THEMES = ("thrift", "backroom", "linen")


def rgb(hex_):
    """'a86b3c' -> (168, 107, 60)."""
    return (int(hex_[0:2], 16), int(hex_[2:4], 16), int(hex_[4:6], 16))


def colours(theme):
    """The theme's sprite colours as RGB tuples, key -> (r, g, b); `paper` is left out."""
    pal = PALETTES[theme]
    return {k: rgb(pal[k]) for k in KEYS}
