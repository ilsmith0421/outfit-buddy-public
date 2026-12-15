"""The closet server's cut-outs: POST, GET and DELETE /items/<id>/cutout."""

import os
import unittest

from tests.test_server import JPEG, ServerCase, png


class CutoutTest(ServerCase):
    def test_cutout_upload_get_replace(self):
        item = self.item("shirt")
        self.assertFalse(item["has_cutout"])
        path = "/items/%d/cutout" % item["id"]
        self.assertEqual(self.c.call("GET", path)[0], 404)
        first = png(4, 3)
        status, out = self.c.call("POST", path, first, {"Content-Type": "image/png"})
        self.assertEqual(status, 200, out)
        self.assertTrue(out["has_cutout"])
        self.assertTrue(self.c.call("GET", "/items/%d" % item["id"])[1]["has_cutout"])
        listed = [i for i in self.c.call("GET", "/items")[1] if i["id"] == item["id"]]
        self.assertTrue(listed[0]["has_cutout"])
        self.assertEqual(self.c.call("GET", path, raw=True), (200, first, "image/png"))
        stem = os.path.splitext(item["photo"])[0]
        self.assertTrue(os.path.isfile(os.path.join(self.data, "photos", stem + ".cutout.png")))
        # Replace, with a multipart form and the largest size allowed; a tRNS chunk counts as transparent.
        second = png(1200, 1, color_type=2, trns=True)
        status, out = self.c.upload_cutout_form(item["id"], second)
        self.assertEqual(status, 200, out)
        self.assertEqual(self.c.call("GET", path, raw=True)[:2], (200, second))
        # The photo is untouched.
        self.assertEqual(self.c.call("GET", item["photo_url"], raw=True)[:2], (200, JPEG))

    def test_cutout_refused(self):
        item = self.item("pants")
        path = "/items/%d/cutout" % item["id"]
        for bad in (JPEG, b"", b"not a png", png(1201, 10), png(10, 1201), png(4, 4, color_type=2)):
            status, out = self.c.call("POST", path, bad, {"Content-Type": "image/png"})
            self.assertEqual(status, 400, (bad[:20], out))
        self.assertFalse(self.c.call("GET", "/items/%d" % item["id"])[1]["has_cutout"])
        self.assertEqual(self.c.call("POST", "/items/999999/cutout", png(4, 4), {"Content-Type": "image/png"})[0], 404)
        self.assertEqual(self.c.call("GET", "/items/999999/cutout")[0], 404)
        self.assertEqual(self.c.call("PATCH", path, {})[0], 405)

    def test_cutout_delete(self):
        item = self.item("shoes")
        path = "/items/%d/cutout" % item["id"]
        self.assertEqual(self.c.call("DELETE", path)[0], 404)  # none yet
        self.assertEqual(self.c.call("POST", path, png(5, 5), {"Content-Type": "image/png"})[0], 200)
        status, out = self.c.call("DELETE", path)
        self.assertEqual(status, 200, out)
        self.assertFalse(out["has_cutout"])
        self.assertEqual(self.c.call("GET", path)[0], 404)
        self.assertEqual(self.c.call("GET", item["photo_url"], raw=True)[:2], (200, JPEG))  # photo stays

    def test_delete_item_removes_cutout(self):
        item = self.item("jacket")
        self.assertEqual(self.c.call("POST", "/items/%d/cutout" % item["id"], png(5, 5),
                                     {"Content-Type": "image/png"})[0], 200)
        stem = os.path.splitext(item["photo"])[0]
        cutout = os.path.join(self.data, "photos", stem + ".cutout.png")
        self.assertTrue(os.path.isfile(cutout))
        self.assertEqual(self.c.call("DELETE", "/items/%d" % item["id"])[0], 200)
        self.assertFalse(os.path.exists(cutout))
        self.assertEqual(self.c.call("GET", "/items/%d/cutout" % item["id"])[0], 404)


if __name__ == "__main__":
    unittest.main()
