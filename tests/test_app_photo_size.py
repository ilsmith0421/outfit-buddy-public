"""Full-resolution item photos (task F26). The app uploads the camera's full resolution (long side at most
OB_UPLOAD_MAX_SIDE, 4032 px: a 12 MP photo is never scaled), so tagging's close-ups show fine weaves; its
screens ask the closet server for smaller copies (GET /photos/NAME?size=small|screen).

The sizes are plain C (app/OutfitBuddy/OBPhotoCore.c), built and run here with the host's cc
(app/tests/photo_core_test.c); the Objective-C that uses them is checked in the source. The server's copies
(server/outfit_buddy/photos.py) are checked with Pillow, and over HTTP on a real server process."""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "OutfitBuddy")
SERVER_DIR = os.path.join(ROOT, "server")
sys.path.insert(0, SERVER_DIR)
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")

from outfit_buddy import photos  # noqa: E402
from tests.test_server import Client, free_port  # noqa: E402

try:
    from PIL import Image
except ImportError:
    Image = None


def source(name):
    with open(os.path.join(APP, name)) as f:
        return f.read()


def define(name):
    m = re.search(r"#define %s (\d+)" % name, source("OBPhotoCore.h"))
    return int(m.group(1))


def jpeg(width, height, orientation=None):
    """A real JPEG of width x height: a fine 2 px check, as a fine weave looks at full resolution."""
    img = Image.new("RGB", (width, height), (128, 128, 128))
    px = img.load()
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            px[x, y] = (90, 90, 90)
    out = io.BytesIO()
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        img.save(out, "JPEG", quality=90, exif=exif)
    else:
        img.save(out, "JPEG", quality=90)
    return out.getvalue()


@unittest.skipUnless(CC, "no C compiler")
class PhotoCoreTest(unittest.TestCase):
    def test_core_checks_pass(self):
        tmp = tempfile.mkdtemp(prefix="ob-photo-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        exe = os.path.join(tmp, "photo_core_test")
        subprocess.run([CC, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", APP,
                        os.path.join(APP, "OBPhotoCore.c"), os.path.join(ROOT, "app", "tests", "photo_core_test.c"),
                        "-o", exe], check=True, capture_output=True, text=True)
        r = subprocess.run([exe], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("ok "), r.stdout)


class AppSourceTest(unittest.TestCase):
    def test_upload_keeps_full_resolution(self):
        m = source("OBAddItemViewController.m")
        self.assertGreaterEqual(define("OB_UPLOAD_MAX_SIDE"), 4032)
        self.assertNotIn("OBMaxPhotoSide", m)
        self.assertNotRegex(m, r"\b1600\b")  # the old cap
        upload = m[m.index("static NSData *OBUploadJPEG"):]
        upload = upload[:upload.index("\n}\n")]
        self.assertIn("ob_photo_fit(", upload)
        self.assertIn("OB_UPLOAD_MAX_SIDE", upload)
        # Choose several uploads the same JPEG as a single add.
        self.assertIn("OBUploadJPEG(image)", m[m.index("- (void)bulkJPEG:"):])

    def test_screens_load_smaller_copies(self):
        c = source("OBClient.m")
        fetch = c[c.index("- (void)photoForItem:"):]
        fetch = fetch[:fetch.index("\n}\n")]
        self.assertIn('@"?size=small"', fetch)
        self.assertIn('@"?size=screen"', fetch)
        self.assertIn("OBDecodePhoto(data, thumbnail ? OB_SMALL_SIDE : OB_SCREEN_SIDE)", fetch)
        self.assertNotIn("imageWithData", fetch)  # never a full-resolution decode
        self.assertIn("kCGImageSourceThumbnailMaxPixelSize", c)
        self.assertIn("kCGImageSourceCreateThumbnailWithTransform", c)  # upright

    def test_makefile_builds_it(self):
        mk = source("Makefile")
        self.assertIn("OBPhotoCore.c", mk)
        self.assertRegex(mk, r"FRAMEWORKS = .*\bImageIO\b")

    def test_server_sizes_match_the_app(self):
        self.assertEqual(photos.SIZES["small"], define("OB_SMALL_SIDE"))
        self.assertEqual(photos.SIZES["screen"], define("OB_SCREEN_SIDE"))


@unittest.skipUnless(Image, "no Pillow")
class ScaledJpegTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="ob-photos-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.dir = tmp

    def photo(self, data):
        path = os.path.join(self.dir, "shirt-0123456789abcdef.jpg")
        with open(path, "wb") as f:
            f.write(data)
        return path

    def test_full_photo_scaled_to_each_size(self):
        path = self.photo(jpeg(3024, 4032))
        for size, side in (("small", 960), ("screen", 1600)):
            with Image.open(io.BytesIO(photos.scaled_jpeg(path, size))) as img:
                self.assertEqual(img.format, "JPEG")
                self.assertEqual(max(img.size), side)
                self.assertAlmostEqual(img.size[0] / img.size[1], 3024 / 4032, places=2)
        with Image.open(path) as original:  # the original stays full size, for tagging's close-ups
            self.assertEqual(original.size, (3024, 4032))

    def test_copy_is_upright(self):
        path = self.photo(jpeg(4032, 3024, orientation=6))  # stored sideways, EXIF says turn it
        with Image.open(io.BytesIO(photos.scaled_jpeg(path, "small"))) as img:
            self.assertEqual(img.size, (720, 960))

    def test_small_enough_photo_is_sent_as_it_is(self):
        self.assertIsNone(photos.scaled_jpeg(self.photo(jpeg(1200, 1600)), "screen"))

    def test_unreadable_or_no_pillow_sends_the_original(self):
        with self.assertLogs("outfit_buddy.photos", "WARNING"):
            self.assertIsNone(photos.scaled_jpeg(self.photo(b"\xff\xd8 not really a photo \xff\xd9"), "small"))
        path = self.photo(jpeg(3024, 4032))
        with mock.patch.dict(sys.modules, {"PIL": None}), self.assertLogs("outfit_buddy.photos", "WARNING"):
            self.assertIsNone(photos.scaled_jpeg(path, "small"))

    def test_unknown_size(self):
        with self.assertRaises(KeyError):
            photos.scaled_jpeg(self.photo(jpeg(10, 10)), "huge")


class PhotoSizeServerTest(unittest.TestCase):
    """GET /photos/NAME?size= on a real server process."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = free_port()
        cls.log = open(os.path.join(cls.tmp.name, "server.log"), "w+")
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "outfit_buddy", "--port", str(cls.port), "--data",
             os.path.join(cls.tmp.name, "data"), "--quiet"],
            cwd=SERVER_DIR, stdout=cls.log, stderr=subprocess.STDOUT,
            env=dict(os.environ, OUTFIT_BUDDY_TAGGING="off"))
        cls.c = Client(cls.port)
        deadline = time.monotonic() + 15
        while True:
            try:
                if cls.c.call("GET", "/health")[0] == 200:
                    break
            except OSError:
                pass
            if cls.proc.poll() is not None or time.monotonic() > deadline:
                cls.tearDownClass()
                raise RuntimeError("server did not start")
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.wait(timeout=10)
        cls.log.close()
        cls.tmp.cleanup()

    def upload(self, data):
        status, item = self.c.upload_raw("shirt", data)
        self.assertEqual(status, 201, item)
        return item

    @unittest.skipUnless(Image, "no Pillow")
    def test_full_photo_kept_and_copies_served(self):
        full = jpeg(3024, 4032)
        item = self.upload(full)
        self.assertEqual(self.c.call("GET", item["photo_url"], raw=True)[:2], (200, full))  # kept as uploaded
        for size, side in (("small", 960), ("screen", 1600)):
            status, data, ctype = self.c.call("GET", item["photo_url"] + "?size=" + size, raw=True)
            self.assertEqual((status, ctype), (200, "image/jpeg"))
            with Image.open(io.BytesIO(data)) as img:
                self.assertEqual(max(img.size), side)

    def test_unreadable_photo_falls_back_to_the_original(self):
        fake = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"fake photo bytes" + b"\xff\xd9"
        item = self.upload(fake)
        self.assertEqual(self.c.call("GET", item["photo_url"] + "?size=small", raw=True)[:2], (200, fake))

    def test_bad_size_and_missing_photo(self):
        item = self.upload(b"\xff\xd8\xff\xd9")
        self.assertEqual(self.c.call("GET", item["photo_url"] + "?size=huge")[0], 400)
        self.assertEqual(self.c.call("GET", "/photos/nothing.jpg?size=small")[0], 404)


if __name__ == "__main__":
    unittest.main()
