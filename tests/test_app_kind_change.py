"""F57: The user changes an item's kind from its item screen ("a jacket is actually a shirt"). A Kind line under the
title ("Jacket") opens a pick of shirt, pants, shoes, jacket, belt and watch; a pick PATCHes {"kind": ...} (the
server, F56, keeps it through a Retag), a subkind the new kind lacks is cleared and the subkind pick opens for
the new kind. The app needs Theos and an iPhone to run (bash app/build.sh compiles it), so this reads the
source for the request the screen sends, sends that same request to a real local server, and runs the app's
own C kind titles (OBCore.c) on the reply to get what the Kind line shows."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests import test_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")

# Prints ob_kind_title(ob_kind_from_name(argv[1])), what showKind sets as the Kind line's title.
KIND_TITLE_C = r"""
#include <stdio.h>
#include "OBCore.h"
int main(int argc, char **argv) {
	int k = argc > 1 ? ob_kind_from_name(argv[1]) : -1;
	if (k < 0) { puts("Pick its kind"); return 0; }
	puts(ob_kind_title(k));
	return 0;
}
"""


def read(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def method(source, signature):
    """The body of the Objective-C method or function that starts with signature."""
    return re.search(re.escape(signature) + r".*?\n\}", source, re.S).group(0)


class KindChangeSourceTest(unittest.TestCase):
    def setUp(self):
        self.item = read("OBItemViewController.m")
        self.client = read("OBClient.m")
        self.header = read("OBClient.h")

    def test_kind_line_first_under_the_title(self):
        load = method(self.item, "- (void)viewDidLoad {")
        self.assertIn("@[\n\t\tself.kindButton, self.subkindButton, ", load)
        self.assertIn("@selector(kindTapped:)", load)
        self.assertIn("[self showKind]", method(self.item, "- (void)show {"))
        show = method(self.item, "- (void)showKind {")
        self.assertIn("ob_kind_title(it.kindIndex)", show)
        self.assertIn('@"Pick its kind"', show)

    def test_offers_the_six_kinds(self):
        tap = method(self.item, "- (void)kindTapped:(UIButton *)b {")
        self.assertIn('@[@"shirt", @"pants", @"shoes", @"jacket", @"belt", @"watch"]', tap)
        self.assertIn("[self saveKind:kind]", tap)
        self.assertIn("if (!now)", tap, "picking the kind it already is sends nothing")

    def test_pick_patches_kind_and_reopens_the_subkind_pick(self):
        save = method(self.item, "- (void)saveKind:(NSString *)kind {")
        self.assertIn("changeKindOfItem:self.item.itemID to:kind", save)
        self.assertIn("self.item = item;\n\t\t[self show];", save, "the screen shows the new kind")
        self.assertIn("[self subkindTapped:self.subkindButton]", save)
        self.assertIn('tags[@"subkind"] = NSNull.null', save, "a subkind of the old kind is cleared")
        self.assertIn("- (void)changeKindOfItem:(long)itemID to:(NSString *)kind", self.header)
        body = method(self.client, "- (void)changeKindOfItem:(long)itemID to:(NSString *)kind")
        self.assertIn('changeItem:itemID fields:@{@"kind": kind}', body)
        self.assertIn('request:@"PATCH" path:[NSString stringWithFormat:@"/items/%ld", itemID]',
                      method(self.client, "- (void)changeItem:(long)itemID fields:"))

    def test_no_delete_and_add_again_note(self):
        self.assertNotIn("delete it and add it again", self.item)
        self.assertIn("tap the kind at the top to change it", self.item)


@unittest.skipUnless(CC, "no C compiler")
class KindChangeServerTest(unittest.TestCase):
    """The request the item screen sends on a pick, against a real server process (tests/test_server.py)."""

    @classmethod
    def setUpClass(cls):
        test_server.ServerTest.setUpClass.__func__(cls)
        cls.c_dir = tempfile.mkdtemp(prefix="ob-kind-")
        src = os.path.join(cls.c_dir, "kind_title.c")
        with open(src, "w") as f:
            f.write(KIND_TITLE_C)
        cls.exe = os.path.join(cls.c_dir, "kind_title")
        subprocess.run([CC, "-std=c99", "-Wall", "-Werror", "-I", APP, os.path.join(APP, "OBCore.c"), src,
                        "-o", cls.exe], check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.c_dir, ignore_errors=True)
        test_server.ServerTest.tearDownClass.__func__(cls)

    def kind_line(self, item):
        r = subprocess.run([self.exe, item["kind"]], capture_output=True, text=True, timeout=30, check=True)
        return r.stdout.strip()

    def body_for(self, kind):
        """The JSON body changeKindOfItem: sends for a pick of kind, read from the app's source."""
        body = method(read("OBClient.m"), "- (void)changeKindOfItem:(long)itemID to:(NSString *)kind")
        keys = re.search(r"fields:@\{(.*?)\}", body).group(1)
        self.assertEqual(keys.strip(), '@"kind": kind')
        return {"kind": kind}

    def test_jacket_to_shirt(self):
        c = self.client
        status, item = c.upload_raw("jacket")
        self.assertEqual(status, 201, item)
        path = "/items/%d" % item["id"]
        status, item = c.call("PATCH", path, {"tags": dict(item.get("tags") or {}, subkind="bomber"),
                                              "hand_tags": ["subkind"]})
        self.assertEqual(status, 200, item)
        self.assertEqual(self.kind_line(item), "Jacket")

        status, item = c.call("PATCH", path, self.body_for("shirt"))
        self.assertEqual(status, 200, item)
        self.assertEqual(item["kind"], "shirt")
        self.assertEqual(self.kind_line(item), "Shirt", "the screen shows Shirt")
        self.assertIsNone((item["tags"] or {}).get("subkind"), "bomber is no sort of shirt")
        self.assertIn("kind", item["hand_tags"], "a Retag keeps the user's kind (F56)")

        status, item = c.call("GET", path)
        self.assertEqual((status, item["kind"]), (200, "shirt"))
        status, kinds = c.call("GET", "/kinds")
        self.assertIn("t-shirt", kinds["subkinds"]["shirt"], "the subkind pick that opens has shirt words")

    def test_an_unknown_kind_is_refused(self):
        status, item = self.client.upload_raw("jacket")
        self.assertEqual(status, 201, item)
        status, reply = self.client.call("PATCH", "/items/%d" % item["id"], {"kind": "hat"})
        self.assertEqual(status, 400, reply)


if __name__ == "__main__":
    unittest.main()
