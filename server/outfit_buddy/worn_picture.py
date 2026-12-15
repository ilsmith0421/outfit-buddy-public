"""See it worn: one AI picture of a plain mannequin wearing an outfit (POST /worn-pictures, docs/API.md).

Only on the user's tap, never automatic. The server sends the image model the outfit's pieces as references
(each item's cut-out, or its photo when it has none) with a prompt that says to keep every piece exactly as
its picture shows it: colors, patterns and prints unchanged, and a jacket zipped or buttoned in its photo
stays closed. The picture comes back as PNG or JPEG bytes and is kept in DATA/worn/, named by the outfit's
item ids (shirt, pants, shoes, jacket), so a second tap on the same outfit costs nothing. A cut-out newer than
the kept picture (the user made a better one) makes it again.

The model is Google's Gemini 2.5 Flash Image ("Nano Banana"), through the Gemini API's generateContent.
It takes several reference pictures in one request and is good at keeping their colors and patterns.
Cost: about $0.039 a picture (1290 output tokens at $30 per million; the few reference pictures in are
about 260 tokens each at $0.30 per million, a tenth of a cent).

- Key: DATA/worn-picture.key (one line, kept out of git; chmod 600), or $OUTFIT_BUDDY_IMAGE_KEY. With
  neither, POST /worn-pictures answers 503 and says so.
- $OUTFIT_BUDDY_IMAGE_MODEL picks another model (default gemini-2.5-flash-image);
  $OUTFIT_BUDDY_IMAGE_API another API base URL (the tests point it at a fake model).
"""

import base64
import json
import logging
import os
import threading
import urllib.error
import urllib.request

from . import app

log = logging.getLogger(__name__)

DEFAULT_API = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-2.5-flash-image"
KEY_FILE = "worn-picture.key"  # in the data dir
WORN_DIR = "worn"  # in the data dir: the pictures made so far
KINDS = ("shirt", "pants", "shoes", "jacket")  # the jacket is optional
REQUIRED = ("shirt", "pants", "shoes")
TIMEOUT = 90  # seconds to wait for the model (a picture usually takes 10-30 s)
MAX_REFERENCE = 4 * 1024 * 1024  # bytes: a photo larger than this, that could not be scaled, is not sent
TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

_locks = {}  # cache name -> Lock: two taps on one outfit ask the model once
_locks_lock = threading.Lock()


class ModelError(Exception):
    """The image model failed or sent no picture; the message says why, for the user."""


def outfit_ids(body):
    """{kind: item id} from a POST body: shirt, pants and shoes required, jacket optional (null or left
    out for none). Raises ApiError 400 for anything else."""
    if not isinstance(body, dict):
        raise app.ApiError(400, "body must be a JSON object")
    unknown = set(body) - set(KINDS)
    if unknown:
        raise app.ApiError(400, "unknown field: " + ", ".join(sorted(unknown)))
    ids = {}
    for kind in KINDS:
        value = body.get(kind)
        if value is None:
            if kind in REQUIRED:
                raise app.ApiError(400, kind + " is required")
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise app.ApiError(400, kind + " must be an item id")
        ids[kind] = value
    return ids


def cache_name(ids):
    """The picture's file name stem for an outfit, from its item ids: s3-p5-sh7-j0 (j0: no jacket)."""
    return "s%d-p%d-sh%d-j%d" % (ids["shirt"], ids["pants"], ids["shoes"], ids.get("jacket") or 0)


def cached(worn_dir, name, newer_than=0):
    """(bytes, content type) of the picture already made for this outfit, or None. A picture older than
    newer_than (a time: the newest of the pieces' cut-outs) is not used: a new cut-out makes it again."""
    for content_type, ext in TYPES.items():
        path = os.path.join(worn_dir, name + ext)
        if os.path.isfile(path) and os.path.getmtime(path) >= newer_than:
            with open(path, "rb") as f:
                return f.read(), content_type
    return None


def keep(worn_dir, name, data, content_type):
    os.makedirs(worn_dir, exist_ok=True)
    path = os.path.join(worn_dir, name + TYPES[content_type])
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def reference(closet, item):
    """(bytes, mime type) of the picture the model copies the piece from: the cut-out when there is one
    (the piece alone), else the photo (a smaller copy when Pillow can make one). None when neither can be
    sent."""
    path = closet.cutout_path(item)
    if os.path.isfile(path):
        with open(path, "rb") as f:
            return f.read(), "image/png"
    photo = os.path.join(closet.photos_dir, item["photo"])
    if not os.path.isfile(photo):
        return None
    from . import photos
    data = photos.scaled_jpeg(photo, "small")
    if data is None:
        if os.path.getsize(photo) > MAX_REFERENCE:
            return None
        with open(photo, "rb") as f:
            data = f.read()
    return data, "image/jpeg"


def describe(item):
    """A few words about the piece from its tags, to help the model: "navy, solid, button-down collar"."""
    tags = item.get("tags") or {}
    words = []
    for key in ("main_color", "pattern", "material", "fit"):
        value = tags.get(key)
        if isinstance(value, str) and value:
            words.append(value)
    accents = tags.get("accent_colors")
    if isinstance(accents, list) and accents:
        words.append("accents " + ", ".join(str(a) for a in accents))
    if isinstance(tags.get("collar"), str) and tags["collar"] not in ("", "none"):
        words.append(tags["collar"] + " collar")
    if isinstance(tags.get("sleeves"), str) and tags["sleeves"]:
        words.append(tags["sleeves"] + " sleeves")
    if isinstance(tags.get("print_text"), str) and tags["print_text"]:
        words.append('print reads "%s"' % tags["print_text"])
    return ", ".join(words)


def prompt(pieces):
    """The words sent with the reference pictures. pieces: [(kind, item)] in the order of the pictures."""
    lines = [
        "Make one photo of a plain, faceless, light grey store mannequin standing straight, facing the camera, "
        "full body from head to feet, on a plain off-white studio background, soft even light. "
        "The mannequin wears exactly the clothes in the reference pictures that follow, one picture per piece:",
    ]
    for n, (kind, item) in enumerate(pieces, 1):
        about = describe(item)
        lines.append("%d. the %s%s" % (n, kind, " (" + about + ")" if about else ""))
    lines += [
        "Keep every piece exactly as its picture shows it: the same colors and shades, the same pattern, "
        "stripes, checks, print and logos at the same size and place, the same fabric, length and fit. "
        "Do not add, remove or restyle anything, and add no other clothes or accessories.",
        "Keep each piece open or closed as its picture shows it: a jacket that is zipped or buttoned in its "
        "picture stays zipped or buttoned; only a jacket shown open is worn open. "
        "Not every jacket is worn open. A shirt tucked or untucked as in its picture.",
        "No text, no watermark, no people other than the mannequin.",
    ]
    return "\n".join(lines)


def api_key(data_dir):
    """The image model's key: $OUTFIT_BUDDY_IMAGE_KEY, else DATA/worn-picture.key, else None."""
    key = os.environ.get("OUTFIT_BUDDY_IMAGE_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(data_dir, KEY_FILE), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def ask_model(key, text, images):
    """Sends the prompt and the reference pictures [(bytes, mime)] to the image model and returns the
    picture as (bytes, content type). Raises ModelError."""
    api = os.environ.get("OUTFIT_BUDDY_IMAGE_API", DEFAULT_API).rstrip("/")
    model = os.environ.get("OUTFIT_BUDDY_IMAGE_MODEL", DEFAULT_MODEL)
    parts = [{"text": text}]
    for data, mime in images:
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode("ascii")}})
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "2:3"}},
    }
    req = urllib.request.Request(
        "%s/models/%s:generateContent" % (api, model), data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            reply = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read().decode("utf-8"))["error"]["message"]
        except Exception:
            why = e.reason
        raise ModelError("the image model answered %d: %s" % (e.code, why))
    except (OSError, ValueError) as e:  # URLError, a timeout, a reply that is not JSON
        raise ModelError("could not reach the image model: %s" % e)
    return picture_from(reply)


def picture_from(reply):
    """(bytes, content type) of the first picture in a generateContent reply. Raises ModelError."""
    try:
        candidates = reply.get("candidates") or []
        for candidate in candidates:
            for part in (candidate.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                    if mime not in TYPES:
                        raise ModelError("the image model sent a %s, not a picture" % mime)
                    return base64.b64decode(inline["data"]), mime
    except (AttributeError, TypeError, ValueError) as e:
        raise ModelError("could not read the image model's answer: %s" % e)
    reason = ""
    if candidates and isinstance(candidates[0], dict):
        reason = candidates[0].get("finishReason") or ""
    blocked = (reply.get("promptFeedback") or {}).get("blockReason") if isinstance(reply, dict) else None
    raise ModelError("the image model sent no picture" + (" (%s)" % (blocked or reason) if blocked or reason else ""))


def make(closet, ids):
    """(bytes, content type, cached) for the outfit: the kept picture, or a new one from the model."""
    pieces = []
    for kind in KINDS:
        if kind in ids:
            item = closet.get_item(ids[kind])  # db.NotFound: a 404
            if item["kind"] != kind:
                raise app.ApiError(400, "item %d is a %s, not a %s" % (item["id"], item["kind"], kind))
            pieces.append((kind, item))
    worn_dir = os.path.join(closet.data_dir, WORN_DIR)
    name = cache_name(ids)
    with _locks_lock:
        lock = _locks.setdefault(name, threading.Lock())
    with lock:
        cutouts = [closet.cutout_path(item) for _, item in pieces]
        newest = max([os.path.getmtime(p) for p in cutouts if os.path.isfile(p)] or [0])
        found = cached(worn_dir, name, newest)
        if found:
            return found[0], found[1], True
        key = api_key(closet.data_dir)
        if not key:
            raise app.ApiError(503, "See it worn needs the image model's key: put it in %s on the closet server"
                               % os.path.join(closet.data_dir, KEY_FILE))
        images = []
        for kind, item in pieces:
            ref = reference(closet, item)
            if ref is None:
                raise app.ApiError(400, "the %s has no photo or cut-out to show the model" % kind)
            images.append(ref)
        try:
            data, content_type = ask_model(key, prompt(pieces), images)
        except ModelError as e:
            log.warning("worn picture %s: %s", name, e)
            raise app.ApiError(502, "Could not make the picture: %s" % e)
        keep(worn_dir, name, data, content_type)
        return data, content_type, False


def post_worn_picture(req):
    ids = outfit_ids(req.json())
    data, content_type, _ = make(req.closet, ids)
    return 200, app.BytesBody(data, content_type)


app.register("POST", "/worn-pictures", post_worn_picture)
