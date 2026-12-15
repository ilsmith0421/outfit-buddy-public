"""See it worn (POST /worn-pictures): the closet server with the image model faked by a local HTTP server
that answers like the Gemini API's generateContent."""

import base64
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.test_server import JPEG, ServerCase, png

from outfit_buddy import worn_picture  # noqa: E402  (tests.test_server put server/ on the path)

PICTURE = png(2, 3)  # what the fake model draws


class FakeModel:
    """A stand-in for the image model on a free port. requests: each (path, headers, JSON body);
    answer: (status, JSON reply) for the next requests."""

    def __init__(self):
        self.requests = []
        self.answer = (200, {"candidates": [{"content": {"parts": [
            {"text": "Here it is."},
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(PICTURE).decode()}}]}}]})
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                status, reply = fake.answer
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/v1beta" % self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class WornPictureTest(ServerCase):
    @classmethod
    def setUpClass(cls):
        cls.model = FakeModel()
        saved = {k: os.environ.get(k) for k in ("OUTFIT_BUDDY_IMAGE_API", "OUTFIT_BUDDY_IMAGE_KEY",
                                                 "OUTFIT_BUDDY_IMAGE_MODEL")}
        os.environ["OUTFIT_BUDDY_IMAGE_API"] = cls.model.url
        os.environ.pop("OUTFIT_BUDDY_IMAGE_KEY", None)  # the key comes from the data dir's file
        os.environ.pop("OUTFIT_BUDDY_IMAGE_MODEL", None)
        try:
            super().setUpClass()
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.model.close()

    def setUp(self):
        super().setUp()
        self.model.requests.clear()
        self.set_key("test-key-123")

    def set_key(self, key):
        path = os.path.join(self.data, worn_picture.KEY_FILE)
        if key is None:
            if os.path.exists(path):
                os.remove(path)
        else:
            with open(path, "w") as f:
                f.write(key + "\n")

    def outfit(self, jacket=True):
        ids = {kind: self.item(kind)["id"] for kind in ("shirt", "pants", "shoes")}
        if jacket:
            ids["jacket"] = self.item("jacket")["id"]
        return ids

    def worn(self, body):
        return self.c.call("POST", "/worn-pictures", body, raw=True)

    def test_makes_the_picture_from_cutouts_and_photos(self):
        ids = self.outfit()
        cutout = png(7, 9)
        self.assertEqual(self.c.call("POST", "/items/%d/cutout" % ids["jacket"], cutout,
                                     {"Content-Type": "image/png"})[0], 200)
        status, data, content_type = self.worn(ids)
        self.assertEqual((status, content_type), (200, "image/png"), data[:200])
        self.assertEqual(data, PICTURE)
        self.assertEqual(len(self.model.requests), 1)
        path, headers, body = self.model.requests[0]
        self.assertEqual(path, "/v1beta/models/gemini-2.5-flash-image:generateContent")
        self.assertEqual(headers.get("x-goog-api-key"), "test-key-123")
        self.assertEqual(body["generationConfig"]["responseModalities"], ["IMAGE"])
        parts = body["contents"][0]["parts"]
        text = parts[0]["text"]
        images = [p["inline_data"] for p in parts[1:]]
        # One reference per piece, in the prompt's order: the shirt, pants and shoes photos, the jacket's cut-out.
        self.assertEqual([i["mime_type"] for i in images], ["image/jpeg"] * 3 + ["image/png"])
        self.assertEqual(base64.b64decode(images[0]["data"]), JPEG)
        self.assertEqual(base64.b64decode(images[3]["data"]), cutout)
        for words in ("mannequin", "1. the shirt", "4. the jacket", "zipped or buttoned", "same pattern"):
            self.assertIn(words, text)
        # Kept by outfit: the second ask is served from disk, the model is not asked again.
        self.assertEqual(self.worn(ids)[:2], (200, PICTURE))
        self.assertEqual(len(self.model.requests), 1)
        name = worn_picture.cache_name(ids) + ".png"
        self.assertTrue(os.path.isfile(os.path.join(self.data, "worn", name)))
        # A new cut-out for a piece, newer than the kept picture, makes it again.
        kept = os.path.join(self.data, "worn", name)
        os.utime(kept, (1, 1))  # the kept picture is from long ago
        self.assertEqual(self.c.call("POST", "/items/%d/cutout" % ids["shirt"], png(5, 5),
                                     {"Content-Type": "image/png"})[0], 200)
        self.assertEqual(self.worn(ids)[:2], (200, PICTURE))
        self.assertEqual(len(self.model.requests), 2)
        self.assertEqual(self.worn(ids)[0], 200)
        self.assertEqual(len(self.model.requests), 2)  # kept again
        del self.model.requests[0]
        # Without the jacket it is another outfit, and another picture.
        no_jacket = dict(ids, jacket=None)
        self.assertEqual(self.worn(no_jacket)[0], 200)
        self.assertEqual(len(self.model.requests), 2)
        self.assertEqual(len(self.model.requests[1][2]["contents"][0]["parts"]), 4)  # text + 3 pieces
        self.assertNotIn("the jacket", self.model.requests[1][2]["contents"][0]["parts"][0]["text"].split("\n")[1:4])

    def test_no_key(self):
        ids = self.outfit(jacket=False)
        self.set_key(None)
        status, out = self.c.call("POST", "/worn-pictures", ids)
        self.assertEqual(status, 503, out)
        self.assertIn("key", out["error"])
        self.assertEqual(self.model.requests, [])

    def test_model_fails(self):
        ids = self.outfit(jacket=False)
        good = self.model.answer
        try:
            self.model.answer = (429, {"error": {"code": 429, "message": "Quota exceeded"}})
            status, out = self.c.call("POST", "/worn-pictures", ids)
            self.assertEqual(status, 502, out)
            self.assertIn("Quota exceeded", out["error"])
            self.model.answer = (200, {"candidates": [{"finishReason": "IMAGE_SAFETY",
                                                       "content": {"parts": [{"text": "no"}]}}]})
            status, out = self.c.call("POST", "/worn-pictures", ids)
            self.assertEqual(status, 502, out)
            self.assertIn("IMAGE_SAFETY", out["error"])
        finally:
            self.model.answer = good
        self.assertFalse(os.path.exists(os.path.join(self.data, "worn", worn_picture.cache_name(ids) + ".png")))

    def test_bad_bodies(self):
        ids = self.outfit(jacket=False)
        for body in ({}, {"shirt": ids["shirt"], "pants": ids["pants"]}, dict(ids, belt=3),
                     dict(ids, shirt="1"), dict(ids, shirt=True), dict(ids, pants=-2), [1, 2]):
            status, out = self.c.call("POST", "/worn-pictures", body)
            self.assertEqual(status, 400, (body, out))
        self.assertEqual(self.c.call("POST", "/worn-pictures", dict(ids, shirt=999999))[0], 404)
        status, out = self.c.call("POST", "/worn-pictures", dict(ids, shirt=ids["pants"]))  # pants as the shirt
        self.assertEqual(status, 400, out)
        self.assertEqual(self.c.call("GET", "/worn-pictures")[0], 405)
        self.assertEqual(self.model.requests, [])


class PromptTest(unittest.TestCase):
    def test_prompt_names_pieces_and_keeps_them_as_shown(self):
        pieces = [("shirt", {"tags": {"main_color": "navy", "pattern": "striped", "accent_colors": ["white"],
                                      "collar": "button-down", "sleeves": "long"}}),
                  ("pants", {"tags": {}}),
                  ("jacket", {"tags": {"main_color": "olive", "collar": "none"}})]
        text = worn_picture.prompt(pieces)
        self.assertIn("1. the shirt (navy, striped, accents white, button-down collar, long sleeves)", text)
        self.assertIn("2. the pants\n", text)
        self.assertIn("3. the jacket (olive)", text)
        self.assertIn("a jacket that is zipped or buttoned in its picture stays zipped or buttoned", text)
        self.assertIn("Not every jacket is worn open", text)

    def test_picture_from(self):
        data = base64.b64encode(b"\xff\xd8\xffjpeg").decode()
        self.assertEqual(worn_picture.picture_from(
            {"candidates": [{"content": {"parts": [{"inline_data": {"mime_type": "image/jpeg", "data": data}}]}}]}),
            (b"\xff\xd8\xffjpeg", "image/jpeg"))
        for reply in ({}, {"candidates": []}, {"promptFeedback": {"blockReason": "SAFETY"}},
                      {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "text/plain",
                                                                             "data": data}}]}}]}):
            with self.assertRaises(worn_picture.ModelError):
                worn_picture.picture_from(reply)

    def test_cache_name(self):
        self.assertEqual(worn_picture.cache_name({"shirt": 3, "pants": 5, "shoes": 7}), "s3-p5-sh7-j0")
        self.assertEqual(worn_picture.cache_name({"shirt": 3, "pants": 5, "shoes": 7, "jacket": 9}), "s3-p5-sh7-j9")


class AppWiringTest(unittest.TestCase):
    """The app side cannot run here (UIKit), so its wiring is checked in the source."""

    def read(self, name):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "OutfitBuddy")
        with open(os.path.join(root, name), encoding="utf-8") as f:
            return f.read()

    def test_button_opens_the_sheet_only_on_tap(self):
        vc = self.read("OBOutfitViewController.m")
        self.assertIn('OBPillButton(@"See it worn"', vc)
        self.assertIn("@selector(seeWornTapped) forControlEvents:UIControlEventTouchUpInside", vc)
        self.assertIn("[o wearBodyWithJacket:self.showJacket]", vc)  # the jacket as shown on the card
        self.assertIn("An AI picture", vc)
        self.assertIn("The mannequin with your cut-outs is the true view.", vc)
        # Asked for only from the sheet's load (opened by the tap) and Try again, nowhere else.
        self.assertEqual(vc.count("wornPictureFor:"), 1)
        client = self.read("OBClient.m")
        self.assertIn('[self request:@"POST" path:@"/worn-pictures" json:ids]', client)
        self.assertIn("req.timeoutInterval = 120", client)


if __name__ == "__main__":
    unittest.main()
