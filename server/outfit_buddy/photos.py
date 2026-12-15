"""Smaller copies of item photos for the app's screens (GET /photos/NAME?size=small|screen).

The app uploads photos at the camera's full resolution (about 4032 x 3024), so tagging's close-ups show
fine weaves. Its screens never need that much: the lists show 240 x 320 pt thumbnails and the item and
outfit screens a phone-wide photo. A copy is made with Pillow on each request (a JPEG decodes at a quarter
or an eighth of its size cheaply, so this stays fast) and is not kept on disk, so a deleted item leaves
nothing behind. Without Pillow, or when the photo cannot be read, the original is sent as it is.
"""
import io
import logging

log = logging.getLogger(__name__)

# px on the long side; the same as the app's OB_SMALL_SIDE and OB_SCREEN_SIDE (app/OutfitBuddy/OBPhotoCore.h)
SIZES = {"small": 960, "screen": 1600}
QUALITY = 85  # as the app's upload


def scaled_jpeg(path, size):
    """The photo at path, upright, its long side at most SIZES[size] px, as JPEG bytes. None when the
    original should be sent instead: it already fits, Pillow is missing or the photo cannot be read.
    Raises KeyError for a size not in SIZES."""
    side = SIZES[size]
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as photo:
            if max(photo.size) <= side:
                return None  # already small enough (an older 1600 px photo asked for at screen size)
            photo.draft("RGB", (side, side))  # decode a JPEG at 1/2, 1/4 or 1/8 when that is still big enough
            photo = ImageOps.exif_transpose(photo).convert("RGB")
            photo.thumbnail((side, side), Image.LANCZOS)
            out = io.BytesIO()
            photo.save(out, "JPEG", quality=QUALITY)
            return out.getvalue()
    except Exception as e:  # no Pillow, an unreadable photo: send the original
        log.warning("%s: no %s copy, sending the original: %s", path, size, e)
        return None
