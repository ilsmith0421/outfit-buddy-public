"""Add item's photo library: the app's Info.plist says why it reads the photo library, and app/check_ipa.py
fails an .ipa whose Info.plist leaves that text out (the .ipa itself needs Theos, so a stand-in is built)."""
import io
import os
import plistlib
import struct
import sys
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)

import check_ipa  # noqa: E402

PLIST = os.path.join(APP, "OutfitBuddy", "Resources", "Info.plist")


def fake_ipa(info):
    """An .ipa with the given Info.plist, an arm64 executable header and a tiny DER certificate."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Payload/OutfitBuddy.app/Info.plist", plistlib.dumps(info))
        z.writestr("Payload/OutfitBuddy.app/OutfitBuddy",
                   struct.pack("<II", check_ipa.MACHO_64, check_ipa.CPU_TYPE_ARM64))
        z.writestr("Payload/OutfitBuddy.app/home-ca.der", bytes([0x30, 0x02, 0x05, 0x00]))
        for name in check_ipa.ICON_FILES:
            z.write(os.path.join(APP, "OutfitBuddy", "Resources", name), "Payload/OutfitBuddy.app/" + name)
    buf.seek(0)
    return buf


class PhotoLibraryTest(unittest.TestCase):
    def setUp(self):
        with open(PLIST, "rb") as f:
            self.info = plistlib.load(f)

    def test_plist_says_why(self):
        self.assertTrue(self.info.get("NSPhotoLibraryUsageDescription", "").strip())

    def test_check_ipa_passes_the_app_plist(self):
        self.assertEqual(check_ipa.check(fake_ipa(self.info)), [])

    def test_check_ipa_fails_without_the_key(self):
        info = dict(self.info)
        del info["NSPhotoLibraryUsageDescription"]
        self.assertEqual(check_ipa.check(fake_ipa(info)),
                         ["NSPhotoLibraryUsageDescription is missing or empty"])

    def test_add_item_offers_the_library(self):
        with open(os.path.join(APP, "OutfitBuddy", "OBAddItemViewController.m")) as f:
            source = f.read()
        self.assertIn("UIImagePickerControllerSourceTypePhotoLibrary", source)
        self.assertIn("@\"Choose again\"", source)


if __name__ == "__main__":
    unittest.main()
