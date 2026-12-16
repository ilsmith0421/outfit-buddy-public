"""Routing and the closet's JSON API (documented in docs/API.md).

A route is a method, a path pattern and a handler. Later modules (tagging, picker, feedback) add
theirs with register(), so this file stays thin:

    from outfit_buddy import app

    def pick(req):
        return 200, {"shirt": ...}

    app.register("POST", "/outfits", pick)
    app.register("GET", "/rules/(?P<id>[0-9]+)", get_rule)   # req.params["id"]

A handler gets a Request and returns (status, body). A dict or list body is sent as JSON, a
FileBody as the file, None as no body. Raising ApiError(status, message) answers
{"error": message}; db.NotFound is a 404 and db.Invalid a 400.
"""

import json
import os
import re
import secrets
import struct
import sys
import traceback
from datetime import date
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import __version__, db

MAX_BODY = 25 * 1024 * 1024  # largest request body (a photo) in bytes
JPEG_MAGIC = b"\xff\xd8\xff"
AUTO_KIND = "auto"  # POST /items?kind=auto: Claude names the kind when it tags the photo
PHOTO_NAME = re.compile(r"^[A-Za-z0-9_-]+\.jpg$")

ROUTES = []  # (method, compiled pattern, handler)


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class FileBody:
    """A handler's body that is a file on disk, sent with its content type."""

    def __init__(self, path, content_type):
        self.path = path
        self.content_type = content_type


class BytesBody:
    """A handler's body that is bytes already read (a cut-out), sent with its content type."""

    def __init__(self, data, content_type):
        self.data = data
        self.content_type = content_type


class Request:
    def __init__(self, method, path, query, headers, body, params, closet):
        self.method = method
        self.path = path
        self.query = query  # {name: first value}
        self.headers = headers
        self.body = body  # bytes
        self.params = params  # named groups of the route's pattern
        self.closet = closet

    def json(self):
        """The body as JSON; a 400 when it is not."""
        try:
            return json.loads(self.body.decode("utf-8") or "null")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "body must be JSON")

    def json_object(self):
        value = self.json()
        if not isinstance(value, dict):
            raise ApiError(400, "body must be a JSON object")
        return value


def register(method, pattern, handler):
    """Adds a route. pattern is a regex for the whole path; named groups become req.params."""
    ROUTES.append((method.upper(), re.compile("^" + pattern + "$"), handler))


def find_route(method, path):
    """(handler, params) for the request, or an ApiError: 404 for no such path, 405 for a wrong method."""
    allowed = []
    for route_method, pattern, handler in ROUTES:
        match = pattern.match(path)
        if match:
            if route_method == method:
                return handler, match.groupdict()
            allowed.append(route_method)
    if allowed:
        raise ApiError(405, "use " + " or ".join(sorted(set(allowed))))
    raise ApiError(404, "no such path")


def item_id(req):
    return int(req.params["id"])


# Items

def parse_upload(req):
    """(kind, photo bytes) from a multipart form or a raw JPEG body."""
    content_type = req.headers.get("Content-Type", "")
    if content_type.startswith("multipart/form-data"):
        msg = BytesParser(policy=policy.HTTP).parsebytes(
            b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + req.body)
        if not msg.is_multipart():
            raise ApiError(400, "could not read the multipart form")
        fields = {}
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name:
                fields[name] = part.get_payload(decode=True) or b""
        kind = fields.get("kind", b"").decode("utf-8", "replace").strip() or req.query.get("kind")
        photo = fields.get("photo")
    else:
        kind = req.query.get("kind")
        photo = req.body
    kinds = db.KINDS + (AUTO_KIND,)
    if not kind:
        raise ApiError(400, "kind is required (" + ", ".join(kinds) + ")")
    if kind not in kinds:
        raise ApiError(400, "kind must be one of: " + ", ".join(kinds))
    if not photo:
        raise ApiError(400, "photo is required")
    if not photo.startswith(JPEG_MAGIC):
        raise ApiError(400, "photo must be a JPEG")
    return kind, photo


def post_item(req):
    kind, photo = parse_upload(req)
    if kind == AUTO_KIND:  # bulk add: saved as kind "unknown"; tagging sets the kind Claude sees
        kind = db.UNKNOWN_KIND
    name = "%s-%s.jpg" % ("item" if kind == db.UNKNOWN_KIND else kind, secrets.token_hex(8))
    path = os.path.join(req.closet.photos_dir, name)
    with open(path, "wb") as f:
        f.write(photo)
    try:
        item = req.closet.add_item(kind, name)
    except Exception:
        os.remove(path)
        raise
    tagging.start(req.closet, item["id"])  # Claude tags the photo in the background
    return 201, req.closet.get_item(item["id"])


def get_items(req):
    return 200, req.closet.list_items(kind=req.query.get("kind"), status=req.query.get("status"))


def get_item(req):
    return 200, req.closet.get_item(item_id(req))


def patch_item(req):
    body = req.json_object()
    unknown = set(body) - {"tags", "status", "hand_tags", "kind"}
    if unknown:
        raise ApiError(400, "only tags (with hand_tags), status and kind can be changed, not: "
                       + ", ".join(sorted(unknown)))
    if not body:
        raise ApiError(400, "give tags, status and/or kind")
    if "kind" in body and body["kind"] is not None and body["kind"] not in db.KINDS:
        raise ApiError(400, "kind must be one of: " + ", ".join(db.KINDS) + ", or null to give it back to Claude")
    if "tags" in body and body["tags"] is None:
        raise ApiError(400, "tags must be a JSON object")
    if "status" in body and body["status"] is None:
        raise ApiError(400, "status must be one of: " + ", ".join(db.STATUSES))
    named = body.get("hand_tags", [])
    if "hand_tags" in body and ("tags" not in body or not isinstance(named, list)
                                or not all(isinstance(k, str) for k in named)):
        raise ApiError(400, "hand_tags must be a list of tag keys, sent with tags")
    with req.closet.lock:  # one lock, so a tagging result cannot land between the two writes
        release = "kind" in body and body["kind"] is None  # F62: kind null gives the kind back to Claude
        if "kind" in body and not release:  # the user names the kind by hand (an item tagging left "unknown", or a wrong one)
            tagging.set_kind(req.closet, item_id(req), body["kind"])
        tags = body.get("tags")
        if tags is not None:
            before = req.closet.get_item(item_id(req))
            tags = tagging.check_hand_tags(tags, before["kind"])
            if "kind" in body and not release and "kind" in tags:  # the kind tag says the kind he sent (F56)
                tags["kind"] = body["kind"]
            elif release and "kind" in tags:  # F62: letting go changes no kind, so the tag says the item's
                tags["kind"] = before["kind"]
        item = req.closet.update_item(item_id(req), tags=tags, status=body.get("status"))
        if tags is not None:  # the keys the user set are his: a Retag never replaces them
            keys = tagging.changed_keys(before["tags"], tags) | set(named)
            if release:
                keys.discard("kind")
            item = tagging.mark_hand(req.closet, item["id"], keys)
        if release:  # last, so a kind tag sent beside it does not keep the kind his
            item = tagging.release_kind(req.closet, item["id"])
    return 200, item


def delete_item(req):
    item = req.closet.delete_item(item_id(req))
    return 200, {"deleted": item["id"]}


PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_CUTOUT_SIDE = 1200  # px: a cut-out's widest side


def check_cutout(data):
    """A 400 unless data is a PNG, at most MAX_CUTOUT_SIDE px a side, that can be transparent
    (an alpha channel, or a tRNS chunk)."""
    if not data:
        raise ApiError(400, "cutout is required (a PNG)")
    if not data.startswith(PNG_MAGIC) or len(data) < 33 or data[12:16] != b"IHDR":
        raise ApiError(400, "cutout must be a PNG")
    width, height = struct.unpack(">II", data[16:24])
    if not (0 < width <= MAX_CUTOUT_SIDE and 0 < height <= MAX_CUTOUT_SIDE):
        raise ApiError(400, "cutout must be at most %d px a side, not %dx%d" % (MAX_CUTOUT_SIDE, width, height))
    color_type = data[25]
    if color_type in (4, 6):  # grey + alpha, RGBA
        return
    pos = 8
    while pos + 8 <= len(data):  # look for tRNS before the image data
        length, name = struct.unpack(">I4s", data[pos:pos + 8])
        if name == b"tRNS":
            return
        if name in (b"IDAT", b"IEND"):
            break
        pos += 12 + length
    raise ApiError(400, "cutout must have a transparent background (a PNG with alpha)")


def cutout_body(req):
    """The cut-out's bytes: a raw image/png body, or the "cutout" field of a multipart form."""
    content_type = req.headers.get("Content-Type", "")
    if not content_type.startswith("multipart/form-data"):
        return req.body
    msg = BytesParser(policy=policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + req.body)
    if not msg.is_multipart():
        raise ApiError(400, "could not read the multipart form")
    for part in msg.iter_parts():
        if part.get_param("name", header="content-disposition") == "cutout":
            return part.get_payload(decode=True) or b""
    return b""


def post_cutout(req):
    data = cutout_body(req)
    check_cutout(data)
    return 200, req.closet.save_cutout(item_id(req), data)


def get_cutout(req):
    with req.closet.lock:
        path = req.closet.cutout_path(req.closet.get_item(item_id(req)))
        if not os.path.isfile(path):
            raise ApiError(404, "this item has no cut-out")
        with open(path, "rb") as f:  # read under the lock: a replace or delete cannot land half way
            data = f.read()
    return 200, BytesBody(data, "image/png")


def delete_cutout(req):
    if not req.closet.delete_cutout(item_id(req)):
        raise ApiError(404, "this item has no cut-out")
    return 200, req.closet.get_item(item_id(req))


def get_photo(req):
    name = req.params["name"]
    path = os.path.join(req.closet.photos_dir, name)
    if not PHOTO_NAME.match(name) or not os.path.isfile(path):
        raise ApiError(404, "no such photo")
    size = req.query.get("size")
    if size:  # a smaller copy for the app's screens (photos.py); the original stays full size for tagging
        from . import photos
        if size not in photos.SIZES:
            raise ApiError(400, "size must be one of: " + ", ".join(sorted(photos.SIZES)))
        data = photos.scaled_jpeg(path, size)
        if data is not None:
            return 200, BytesBody(data, "image/jpeg")
    return 200, FileBody(path, "image/jpeg")


# Wears

def post_wear(req):
    body = req.json_object()
    unknown = set(body) - set(db.WEAR_KINDS) - {"date"}
    if unknown:
        raise ApiError(400, "unknown field: " + ", ".join(sorted(unknown)))
    for kind in db.WEAR_KINDS:
        if kind not in db.OPTIONAL_WEAR_KINDS and kind not in body:
            raise ApiError(400, kind + " is required")
    return 201, req.closet.add_wear(body["shirt"], body["pants"], body["shoes"],
                                    jacket=body.get("jacket"), day=body.get("date"),
                                    belt=body.get("belt"), watch=body.get("watch"))


def get_wears(req):
    days = req.query.get("days", "30")
    if not re.fullmatch(r"[0-9]{1,6}", days):
        raise ApiError(400, "days must be a whole number from 1 to %d" % db.MAX_WEAR_DAYS)
    return 200, req.closet.list_wears(int(days))


def delete_wear(req):
    """Undoes a wear: 204 with no body; 404 when there is no such wear."""
    req.closet.delete_wear(int(req.params["id"]))
    return 204, None


# Settings and health

def get_settings(req):
    return 200, req.closet.get_settings()


def patch_settings(req):
    return 200, req.closet.update_settings(req.json_object())


SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def code_commit(server_dir=SERVER_DIR):
    """The last git commit that changed server/, first 12 hex digits, or "unknown" (no git, not a repo).
    Read once at start-up into CODE_COMMIT, so /health shows the code this process runs: when it differs
    from `git log -1 --format=%H -- server`, the closet server is stale (deploy/restart_if_stale.sh)."""
    import subprocess
    try:
        out = subprocess.run(["git", "-C", server_dir, "log", "-1", "--format=%H", "--", "."],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return out[:12] if re.fullmatch(r"[0-9a-f]{40,64}", out) else "unknown"


CODE_COMMIT = code_commit()


def get_health(req):
    return 200, {"ok": True, "version": __version__, "commit": CODE_COMMIT, "items": req.closet.count_items(),
                 "date": date.today().isoformat()}


register("GET", "/health", get_health)
register("POST", "/items", post_item)
register("GET", "/items", get_items)
ITEM_PATH = "/items/(?P<id>[0-9]{1,15})"
register("GET", ITEM_PATH, get_item)
register("PATCH", ITEM_PATH, patch_item)
register("DELETE", ITEM_PATH, delete_item)
register("POST", ITEM_PATH + "/cutout", post_cutout)
register("GET", ITEM_PATH + "/cutout", get_cutout)
register("DELETE", ITEM_PATH + "/cutout", delete_cutout)
register("GET", "/photos/(?P<name>[^/]+)", get_photo)
register("POST", "/wears", post_wear)
register("GET", "/wears", get_wears)
register("DELETE", "/wears/(?P<id>[0-9]{1,15})", delete_wear)
register("GET", "/settings", get_settings)
register("PATCH", "/settings", patch_settings)
register("PUT", "/settings", patch_settings)  # the same: keys left out keep their values

from . import tagging  # noqa: E402  (after the routes above: it registers its own with register())
from . import picker  # noqa: E402  (POST /outfits)
from . import feedback  # noqa: E402,F401  (POST /outfits/ID/like|dislike|doesnt-work, /rules)
from . import worn_picture  # noqa: E402,F401  (POST /worn-pictures: See it worn)


class Handler(BaseHTTPRequestHandler):
    server_version = "OutfitBuddy/" + __version__
    protocol_version = "HTTP/1.1"
    closet = None  # set by make_server
    quiet = False

    def log_message(self, fmt, *args):
        if not self.quiet:
            super().log_message(fmt, *args)

    def _send(self, status, body):
        if isinstance(body, FileBody):
            with open(body.path, "rb") as f:
                data = f.read()
            content_type = body.content_type
        elif isinstance(body, BytesBody):
            data, content_type = body.data, body.content_type
        elif body is None:
            data, content_type = b"", None
        else:
            data = json.dumps(body, indent=None).encode("utf-8")
            content_type = "application/json"
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        if status != 204:  # a 204 has no body and sends no Content-Length (RFC 9110)
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _handle(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            self._send(413 if length > 0 else 400, {"error": "body too large or bad Content-Length"})
            return
        body = self.rfile.read(length) if length else b""
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            handler, params = find_route(self.command, url.path)
            req = Request(self.command, url.path, query, self.headers, body, params, self.closet)
            status, out = handler(req)
        except ApiError as e:
            status, out = e.status, {"error": e.message}
        except db.NotFound as e:
            status, out = 404, {"error": str(e)}
        except db.Invalid as e:
            status, out = 400, {"error": str(e)}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            status, out = 500, {"error": "server error"}
        self._send(status, out)

    do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = _handle


def make_server(data_dir, port, host="127.0.0.1", quiet=False):
    """A ThreadingHTTPServer for the closet in data_dir (made if missing). Call serve_forever() on it."""
    closet = db.Closet(data_dir)
    tagging.prepare(closet)
    picker.prepare(closet)
    handler = type("ClosetHandler", (Handler,), {"closet": closet, "quiet": quiet})
    server = ThreadingHTTPServer((host, port), handler)
    server.closet = closet
    return server
