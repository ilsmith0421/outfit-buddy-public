"""The iPhone app's home screen icon: the PNGs in Resources/ are the sizes iOS needs, Info.plist names them with
CFBundleIcons, and app/check_ipa.py fails an .ipa that leaves the keys or a file out (a stand-in .ipa: the real
one needs Theos)."""
import io
import os
import plistlib
import struct
import sys
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
RESOURCES = os.path.join(APP, "OutfitBuddy", "Resources")
sys.path.insert(0, APP)

import check_ipa  # noqa: E402


def read(name):
    with open(os.path.join(RESOURCES, name), "rb") as f:
        return f.read()


def fake_ipa(info, icons):
    """An .ipa with the given Info.plist, an arm64 executable header, a tiny DER certificate and the icons
    (file name -> bytes)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Payload/OutfitBuddy.app/Info.plist", plistlib.dumps(info))
        z.writestr("Payload/OutfitBuddy.app/OutfitBuddy",
                   struct.pack("<II", check_ipa.MACHO_64, check_ipa.CPU_TYPE_ARM64))
        z.writestr("Payload/OutfitBuddy.app/home-ca.der", bytes([0x30, 0x02, 0x05, 0x00]))
        for name, data in icons.items():
            z.writestr("Payload/OutfitBuddy.app/" + name, data)
    buf.seek(0)
    return buf


class AppIconTest(unittest.TestCase):
    def setUp(self):
        self.info = plistlib.loads(read("Info.plist"))
        self.icons = {name: read(name) for name in check_ipa.ICON_FILES}

    def test_pngs_are_the_sizes_ios_needs(self):
        self.assertEqual({n: check_ipa.png_size(d) for n, d in self.icons.items()},
                         {"AppIcon60x60@2x.png": (120, 120), "AppIcon60x60@3x.png": (180, 180),
                          "AppIcon1024.png": (1024, 1024)})

    def test_pngs_have_no_alpha(self):
        # PNG colour type 2 is RGB with no alpha channel; iOS wants app icons opaque.
        for name, data in self.icons.items():
            self.assertEqual(data[25], 2, name)

    def test_plist_names_the_icon(self):
        primary = self.info["CFBundleIcons"]["CFBundlePrimaryIcon"]
        self.assertEqual(primary["CFBundleIconFiles"], ["AppIcon60x60"])

    def test_check_ipa_passes_the_app(self):
        self.assertEqual(check_ipa.check(fake_ipa(self.info, self.icons)), [])

    def test_check_ipa_fails_without_the_plist_keys(self):
        info = dict(self.info)
        del info["CFBundleIcons"]
        self.assertEqual(check_ipa.check(fake_ipa(info, self.icons)),
                         ["CFBundleIcons > CFBundlePrimaryIcon > CFBundleIconFiles does not name AppIcon60x60"])

    def test_check_ipa_fails_on_a_missing_or_wrong_icon(self):
        icons = dict(self.icons)
        del icons["AppIcon60x60@3x.png"]
        icons["AppIcon1024.png"] = self.icons["AppIcon60x60@2x.png"]
        self.assertEqual(check_ipa.check(fake_ipa(self.info, icons)),
                         ["icon AppIcon1024.png is 120x120, not 1024x1024",
                          "icon AppIcon60x60@3x.png is missing"])

    def test_check_ipa_fails_on_a_wrongly_shaped_plist(self):
        info = dict(self.info)
        info["CFBundleIcons"] = ["AppIcon60x60"]
        self.assertEqual(check_ipa.check(fake_ipa(info, self.icons)),
                         ["CFBundleIcons > CFBundlePrimaryIcon > CFBundleIconFiles does not name AppIcon60x60"])

    def test_check_ipa_fails_on_an_icon_with_alpha(self):
        icons = dict(self.icons)
        data = bytearray(icons["AppIcon60x60@2x.png"])
        data[25] = 6  # RGBA
        icons["AppIcon60x60@2x.png"] = bytes(data)
        self.assertEqual(check_ipa.check(fake_ipa(self.info, icons)),
                         ["icon AppIcon60x60@2x.png is not plain RGB (iOS wants icons with no alpha)"])

    def test_check_ipa_fails_on_a_file_that_is_not_png(self):
        icons = dict(self.icons)
        icons["AppIcon60x60@2x.png"] = b"not a png"
        self.assertEqual(check_ipa.check(fake_ipa(self.info, icons)),
                         ["icon AppIcon60x60@2x.png is not a PNG"])


if __name__ == "__main__":
    unittest.main()
