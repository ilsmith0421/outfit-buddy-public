"""The closet server: started as `python3 -m outfit_buddy` on a temp data dir and a free port.

This file holds the shared helpers (Client, ServerCase, png, free_port) and the items, photos and routing
tests. The other areas have files of their own: tests/test_server_wears.py, test_server_settings.py,
test_server_cutout.py, test_server_tags.py (tags, kind=auto) and tests/test_db.py (the database on its own)."""

import http.client
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

SERVER_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server")
sys.path.insert(0, SERVER_DIR)

from outfit_buddy import app  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"fake photo bytes" + b"\xff\xd9"


def png(width, height, color_type=6, trns=False):
    """A real, fully transparent PNG (RGBA by default) of width x height."""
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    channels = {2: 3, 6: 4}[color_type]
    rows = b"".join(b"\x00" + bytes(width * channels) for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
            + (chunk(b"tRNS", b"\x00\x00\x00\x00\x00\x00") if trns else b"")
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Client:
    def __init__(self, port):
        self.port = port

    def call(self, method, path, body=None, headers=None, raw=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = dict(headers or {})
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
            headers.setdefault("Content-Type", "application/json")
        try:
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            if raw:
                return resp.status, data, resp.getheader("Content-Type")
            return resp.status, json.loads(data) if data else None
        finally:
            conn.close()

    def upload_raw(self, kind, photo=JPEG):
        return self.call("POST", "/items?kind=" + kind, photo, {"Content-Type": "image/jpeg"})

    def upload_form(self, fields, files):
        boundary = "----outfitbuddytest"
        parts = []
        for name, value in fields.items():
            parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n' % (boundary, name)).encode()
                         + value.encode() + b"\r\n")
        for name, data in files.items():
            parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"; filename="p.jpg"\r\n'
                          'Content-Type: image/jpeg\r\n\r\n' % (boundary, name)).encode() + data + b"\r\n")
        body = b"".join(parts) + ("--%s--\r\n" % boundary).encode()
        return self.call("POST", "/items", body, {"Content-Type": "multipart/form-data; boundary=" + boundary})

    def upload_cutout_form(self, item_id, data):
        boundary = "----outfitbuddycutout"
        body = (('--%s\r\nContent-Disposition: form-data; name="cutout"; filename="c.png"\r\n'
                 'Content-Type: image/png\r\n\r\n' % boundary).encode() + data
                + ("\r\n--%s--\r\n" % boundary).encode())
        return self.call("POST", "/items/%d/cutout" % item_id, body,
                         {"Content-Type": "multipart/form-data; boundary=" + boundary})


class ServerCase(unittest.TestCase):
    """One server process for the class; each test makes the items it needs. Has no tests of its own:
    a test class for an area subclasses it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.port = free_port()
        cls.log = open(os.path.join(cls.tmp.name, "server.log"), "w+")
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "outfit_buddy", "--port", str(cls.port), "--data", cls.data, "--quiet"],
            cwd=SERVER_DIR, stdout=cls.log, stderr=subprocess.STDOUT,
            env=dict(os.environ, OUTFIT_BUDDY_TAGGING="off"))  # no claude run after upload (tests/test_tagging.py covers it)
        cls.client = Client(cls.port)
        deadline = time.monotonic() + 15
        while True:
            try:
                status, _ = cls.client.call("GET", "/health")
                if status == 200:
                    break
            except OSError:
                pass
            if cls.proc.poll() is not None or time.monotonic() > deadline:
                cls.proc.kill()
                cls.proc.wait(timeout=10)
                cls.log.seek(0)
                cls.log.close()
                cls.tmp.cleanup()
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

    def setUp(self):
        self.c = self.client

    def item(self, kind):
        status, item = self.c.upload_raw(kind)
        self.assertEqual(status, 201, item)
        return item


class ServerTest(ServerCase):
    """Health, the data dir, items (upload, list, get, delete), photos and unknown routes."""

    def test_health(self):
        status, body = self.c.call("GET", "/health")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertIsInstance(body["items"], int)

    def test_data_dir_layout(self):
        self.assertTrue(os.path.isfile(os.path.join(self.data, "closet.db")))
        self.assertTrue(os.path.isdir(os.path.join(self.data, "photos")))

    def test_listens_on_localhost_only(self):
        self.log.flush()
        with open(self.log.name) as f:
            self.assertIn("http://127.0.0.1:%d" % self.port, f.read())
        # Every non-loopback address of this machine must refuse the port.
        try:
            addrs = {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
        except OSError:
            addrs = set()
        for addr in addrs - {"127.0.0.1"}:
            if addr.startswith("127."):
                continue
            with socket.socket() as s:
                s.settimeout(2)
                self.assertNotEqual(s.connect_ex((addr, self.port)), 0, addr)

    def test_upload_raw_jpeg(self):
        item = self.item("shirt")
        self.assertEqual(item["kind"], "shirt")
        self.assertEqual(item["status"], "available")
        self.assertEqual(item["tags"], {})
        self.assertTrue(item["photo"].endswith(".jpg"))
        self.assertEqual(item["photo_url"], "/photos/" + item["photo"])
        self.assertTrue(item["created"])
        status, data, ctype = self.c.call("GET", item["photo_url"], raw=True)
        self.assertEqual((status, data, ctype), (200, JPEG, "image/jpeg"))

    def test_upload_multipart(self):
        status, item = self.c.upload_form({"kind": "jacket"}, {"photo": JPEG})
        self.assertEqual(status, 201, item)
        self.assertEqual((item["kind"], item["tags"]), ("jacket", {}))
        status, data, _ = self.c.call("GET", item["photo_url"], raw=True)
        self.assertEqual((status, data), (200, JPEG))

    def test_upload_refused(self):
        self.assertEqual(self.c.upload_raw("hat")[0], 400)
        self.assertEqual(self.c.upload_raw("shirt", b"not a jpeg")[0], 400)
        self.assertEqual(self.c.call("POST", "/items", JPEG, {"Content-Type": "image/jpeg"})[0], 400)
        self.assertEqual(self.c.upload_form({"kind": "shirt"}, {})[0], 400)
        self.assertEqual(self.c.upload_form({}, {"photo": JPEG})[0], 400)

    def test_list_and_get(self):
        shirt, shoes = self.item("shirt"), self.item("shoes")
        status, items = self.c.call("GET", "/items")
        self.assertEqual(status, 200)
        ids = [i["id"] for i in items]
        self.assertIn(shirt["id"], ids)
        self.assertIn(shoes["id"], ids)
        status, only_shoes = self.c.call("GET", "/items?kind=shoes")
        self.assertTrue(only_shoes and all(i["kind"] == "shoes" for i in only_shoes))
        self.assertEqual(self.c.call("GET", "/items/%d" % shirt["id"]), (200, shirt))
        self.assertEqual(self.c.call("GET", "/items/999999")[0], 404)
        self.assertEqual(self.c.call("GET", "/items?kind=hat")[0], 400)

    def test_delete(self):
        item = self.item("shoes")
        photo = os.path.join(self.data, "photos", item["photo"])
        self.assertTrue(os.path.isfile(photo))
        self.assertEqual(self.c.call("DELETE", "/items/%d" % item["id"]), (200, {"deleted": item["id"]}))
        self.assertEqual(self.c.call("GET", "/items/%d" % item["id"])[0], 404)
        self.assertFalse(os.path.exists(photo))
        self.assertEqual(self.c.call("GET", item["photo_url"])[0], 404)
        self.assertEqual(self.c.call("DELETE", "/items/%d" % item["id"])[0], 404)

    def test_photos_refuse_other_files(self):
        self.assertEqual(self.c.call("GET", "/photos/closet.db")[0], 404)
        self.assertEqual(self.c.call("GET", "/photos/..%2Fcloset.db")[0], 404)
        self.assertEqual(self.c.call("GET", "/photos/nothing.jpg")[0], 404)

    def test_unknown_path_and_method(self):
        self.assertEqual(self.c.call("GET", "/nothing")[0], 404)
        self.assertEqual(self.c.call("PUT", "/items")[0], 405)
        self.assertEqual(self.c.call("DELETE", "/wears")[0], 405)


class RegisterTest(unittest.TestCase):
    """Later modules add routes with app.register(); an in-process server sees them."""

    def test_register_route(self):
        def hello(req):
            return 200, {"hello": req.params["name"], "items": req.closet.count_items()}

        app.register("GET", "/test-hello/(?P<name>[a-z]+)", hello)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                server = app.make_server(tmp, 0, quiet=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    status, body = Client(server.server_address[1]).call("GET", "/test-hello/user")
                    self.assertEqual((status, body), (200, {"hello": "user", "items": 0}))
                finally:
                    server.shutdown()
                    server.server_close()
                    server.closet.close()
                    thread.join(timeout=10)
        finally:
            app.ROUTES[:] = [r for r in app.ROUTES if r[2] is not hello]


if __name__ == "__main__":
    unittest.main()
