"""Reading ONE image defensively: its metadata and a small thumbnail.

Every file is hostile until parsed. The rules (DECISION.md):

- a **size cap** before anything is opened, and a **pixel cap** read from the
  header before any pixel is decoded (Pillow's decompression-bomb limit set
  to the configured cap and its warning promoted to an error);
- any failure is a **skip with a fixed reason code**, never a crash of the run;
- **untrusted text is not kept**: EXIF descriptions, comments, makers' notes
  and the file name are never read into the index, so nothing a file says can
  reach a model or a page as an instruction. Only typed numbers and dates are
  taken: the original capture time, GPS, orientation and the size.
- **nothing is invented**: a missing value is None.
"""
from __future__ import annotations

import datetime as _dt
import io
import warnings

#: what a skip is recorded as; fixed codes, never the exception's text
TOO_BIG = "too_big"
TOO_MANY_PIXELS = "too_many_pixels"
UNREADABLE = "unreadable"
UNSUPPORTED = "unsupported"

#: .heic / .heif are what an iPhone shoots; read when pillow-heif is installed
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".gif", ".bmp", ".heic", ".heif")
THUMB_PX = 320

_EXIF_IFD = 0x8769
_GPS_IFD = 0x8825
_ORIENTATION = 0x0112
_DATETIME_ORIGINAL = 0x9003
_OFFSET_ORIGINAL = 0x9011
_DATETIME = 0x0132


class Skip(Exception):
    """The file is refused; `reason` is one of the fixed codes above."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _pil():
    try:
        from PIL import Image, ImageOps
    except ImportError as e:                       # the photos extra is not installed
        raise Skip(UNSUPPORTED) from e
    _heif()
    return Image, ImageOps


_heif_done = False


def _heif() -> None:
    """Teach Pillow to open HEIC/HEIF (an iPhone's own format) once, when
    pillow-heif is installed; without it such a file is skipped as unreadable."""
    global _heif_done
    if _heif_done:
        return
    _heif_done = True
    try:
        from pillow_heif import register_heif_opener
    except ImportError:
        return
    register_heif_opener()


def _exif_date(value, offset=None) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        when = _dt.datetime.strptime(value.strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    if not 1900 <= when.year <= 2200:
        return None
    out = when.isoformat()
    if isinstance(offset, str) and len(offset) == 6 and offset[0] in "+-" and offset[3] == ":":
        out += offset
    return out


def _ratio(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _gps(gps: dict) -> tuple[float | None, float | None]:
    def coord(vals, ref, neg):
        if not isinstance(vals, (tuple, list)) or len(vals) != 3:
            return None
        d, m, s = (_ratio(v) for v in vals)
        if d is None or m is None or s is None:
            return None
        v = d + m / 60 + s / 3600
        return -v if ref == neg else v
    lat = coord(gps.get(2), gps.get(1), "S")
    lon = coord(gps.get(4), gps.get(3), "W")
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None
    if lat == 0 and lon == 0:              # an empty GPS block, not a place
        return None, None
    return round(lat, 6), round(lon, 6)


#: the side of a phone photo's working copy: what faces and objects are looked for in
WORK_PX = 1280


def read(data: bytes, *, max_bytes: int, max_pixels: int, work: bool = False) -> dict:
    """Metadata and a JPEG thumbnail of one image's bytes, or `Skip`. With
    `work`, also a working copy up to WORK_PX a side (`work`), for a photo
    whose original stays on a phone."""
    if len(data) > max_bytes:
        raise Skip(TOO_BIG)
    Image, ImageOps = _pil()
    Image.MAX_IMAGE_PIXELS = max_pixels
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            img = Image.open(io.BytesIO(data))
            w, h = img.size
            if w <= 0 or h <= 0 or w * h > max_pixels:
                raise Skip(TOO_MANY_PIXELS)
            exif = img.getexif()
            sub = exif.get_ifd(_EXIF_IFD) if exif else {}
            gps = exif.get_ifd(_GPS_IFD) if exif else {}
            orientation = exif.get(_ORIENTATION) if exif else None
            taken = _exif_date(sub.get(_DATETIME_ORIGINAL), sub.get(_OFFSET_ORIGINAL)) \
                or _exif_date(exif.get(_DATETIME) if exif else None)
            lat, lon = _gps(gps) if gps else (None, None)
            side = WORK_PX if work else THUMB_PX * 2
            img.draft("RGB", (side, side))
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            work_copy = None
            if work:
                big = img.copy()
                big.thumbnail((WORK_PX, WORK_PX))
                buf = io.BytesIO()
                big.save(buf, "JPEG", quality=85)
                work_copy = buf.getvalue()
            img.thumbnail((THUMB_PX, THUMB_PX))
            out = io.BytesIO()
            img.save(out, "JPEG", quality=80)
        except Skip:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
            raise Skip(TOO_MANY_PIXELS) from e
        except Exception as e:                     # corrupt or hostile: skip it, never crash
            raise Skip(UNREADABLE) from e
    return {"width": w, "height": h,
            "orientation": orientation if isinstance(orientation, int) and 1 <= orientation <= 8 else None,
            "taken_at": taken, "lat": lat, "lon": lon, "thumb": out.getvalue(), "work": work_copy}


def load_rgb(data: bytes, *, max_bytes: int, max_pixels: int, max_side: int = 1600):
    """The image as an upright RGB numpy array no bigger than `max_side`, for
    face detection. The same caps and the same fixed skip codes as `read`."""
    if len(data) > max_bytes:
        raise Skip(TOO_BIG)
    Image, ImageOps = _pil()
    import numpy as np
    Image.MAX_IMAGE_PIXELS = max_pixels
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            img = Image.open(io.BytesIO(data))
            w, h = img.size
            if w <= 0 or h <= 0 or w * h > max_pixels:
                raise Skip(TOO_MANY_PIXELS)
            img.draft("RGB", (max_side, max_side))
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((max_side, max_side))
            return np.asarray(img)
        except Skip:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
            raise Skip(TOO_MANY_PIXELS) from e
        except Exception as e:
            raise Skip(UNREADABLE) from e


#: the side of the difference hash: 16 gives 256 bits (8 was too coarse: two
#: different photos on the same background came out 2 bits of 64 apart)
HASH_SIDE = 16


def dhash(rgb) -> int:
    """A difference hash of an image (grey, HASH_SIDE+1 x HASH_SIDE, each pixel
    brighter than its right neighbour?): the same picture, re-encoded or
    resized, is within a few bits; another one is far off."""
    Image, _ = _pil()
    import numpy as np
    n = HASH_SIDE
    g = np.asarray(Image.fromarray(rgb).convert("L").resize((n + 1, n), Image.BILINEAR), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


#: measured 2026-12-03 on 150 of the user's own photos: the same photo sent back
#: resized and re-encoded was at most 16 bits off its thumbnail; 11,175 pairs of
#: different photos were 38 or more apart (the closest 1% at 95)
SAME_BITS = 20


def same_picture(a: int, b: int, bits: int = SAME_BITS) -> bool:
    """Whether two dhashes are the same picture (at most `bits` of 256 differ)."""
    return bin(a ^ b).count("1") <= bits


def viewing_copy(data: bytes, *, max_bytes: int, max_pixels: int, side: int = 2048) -> bytes:
    """A JPEG of a photo up to `side` a side, upright: what a device shows and shares."""
    Image, _ = _pil()
    import io as _io
    rgb = load_rgb(data, max_bytes=max_bytes, max_pixels=max_pixels, max_side=side)
    out = _io.BytesIO()
    Image.fromarray(rgb).save(out, "JPEG", quality=88)
    return out.getvalue()
