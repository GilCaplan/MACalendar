"""Handwritten signatures: never translated, and taken out when asked to.

A signature is ink that is no text, no drawn line and no picture. `find` lists
such places on a page and asks a local model that can see what each one is;
without one, only ink right beside the word "signature" (in the page's own
languages) counts. The rest of the feature deals in boxes and never in why.
"""
from __future__ import annotations

import base64
import functools
import io
import json
import os

from assistant.features.translate import languages

KINDS = ("handwritten signature", "handwriting", "printed text", "logo", "stamp or seal", "drawing or chart",
         "photo", "lines or noise")
ASK = ("This is a piece cut out of a page of a document. What is it? A handwritten signature is a person's name or "
       "scribble written by hand with a pen, as at the end of a letter. A stamp is printed letters in a frame or a "
       "ring, in one colour. If a signature is written over a stamp or over printed words, answer handwritten signature.")


def removed(n: int) -> str:
    return f"{n} signature{'s were' if n != 1 else ' was'} removed" if n else "no signature was found to remove"


class Eye:
    """The local model, shown one piece of a page. Background priority, like
    every other call of this feature."""

    def __init__(self, model: str, url: str | None = None):
        self.model = model
        self.url = url or os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

    def __call__(self, pil) -> bool:
        out = io.BytesIO()
        pil = pil.convert("RGB")
        pil.thumbnail((640, 480))
        pil.save(out, "PNG")
        return _kind(self.model, self.url, out.getvalue()) == KINDS[0]


@functools.lru_cache(maxsize=500)
def _kind(model: str, url: str, png: bytes) -> str:
    from assistant import model_protocol
    payload = {"model": model, "stream": False, "think": False, "keep_alive": "10m",
               "format": {"type": "object", "properties": {"kind": {"type": "string", "enum": list(KINDS)}},
                          "required": ["kind"]},
               "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_gpu": 999,
                           **model_protocol.seed_options()},
               "messages": [{"role": "user", "content": ASK, "images": [base64.b64encode(png).decode()]}]}
    r = model_protocol.route_post("/api/chat", payload, 120, url)
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"]).get("kind", "")


def words_for() -> tuple[str, ...]:
    return tuple(w.lower() for lang in languages.registry().values() for w in lang.signing)


def find(im, words: list[tuple[str, tuple]], lines: list[tuple], scale: float, eye=None) -> list[tuple]:
    """Boxes (pixels) of the signatures on a page picture. `words` are its
    (text, box), `lines` its drawn lines and boxes, `scale` pixels a point."""
    import cv2
    import numpy as np
    from PIL import Image

    from assistant.features.translate.formats.scan import ink_map, np_ones
    grey = np.array(Image.fromarray(im).convert("L"))
    ink = ink_map(grey)
    H, W = ink.shape
    # a pen stroke can be as straight as a short rule: only long ones are rules
    ruled = [b for b in lines if max(b[2] - b[0], b[3] - b[1]) > 70 * scale]
    for box, grow in [(b, 2) for _, b in words] + [(b, 3) for b in ruled]:
        x0, y0, x1, y1 = (int(v) for v in box)
        ink[max(0, y0 - grow):y1 + grow, max(0, x0 - grow):x1 + grow] = 0
    joined = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np_ones((int(9 * scale), int(14 * scale))))
    n, _, stats, _ = cv2.connectedComponentsWithStats(joined)
    out = []
    for x, y, w, h, _ in stats[1:n]:
        if not (28 * scale < w < 330 * scale and 9 * scale < h < 150 * scale and w > 0.7 * h):
            continue
        part = ink[y:y + h, x:x + w] > 0
        if not 0.008 < part.mean() < 0.35 or _straight(part) > 0.6:
            continue
        pad = int(5 * scale)
        box = (max(0, x - pad), max(0, y - pad), min(W, x + w + pad), min(H, y + h + pad))
        if eye is not None:
            try:
                yes = eye(Image.fromarray(im[box[1]:box[3], box[0]:box[2]]))
                if yes and w < 70 * scale:              # a piece of something larger? look at more of it
                    far = int(60 * scale)
                    yes = eye(Image.fromarray(im[max(0, y - far // 3):y + h + far // 3, max(0, x - far):x + w + far]))
            except Exception:                           # noqa: BLE001 — no model, or an old one that cannot see
                eye, yes = None, _beside_the_word(box, words, scale)
        else:
            yes = _beside_the_word(box, words, scale)
        if yes:
            out.append((int(x), int(y), int(x + w), int(y + h)))
    return out


def _straight(part) -> float:
    """How much of the ink lies in full rows or columns: a ruled thing."""
    total = part.sum()
    rows = part[part.mean(axis=1) > 0.7].sum() + part[:, part.mean(axis=0) > 0.7].sum()
    return rows / total if total else 0.0


def _beside_the_word(box: tuple, words: list, scale: float) -> bool:
    signs = words_for()
    for text, b in words:
        if any(text.lower().strip(" :.,_-").startswith(s) for s in signs):
            dx = max(b[0] - box[2], box[0] - b[2], 0)
            dy = max(b[1] - box[3], box[1] - b[3], 0)
            if dx < 120 * scale and dy < 45 * scale:
                return True
    return False


def clean_office(data: bytes, eye) -> tuple[bytes, int]:
    """An Office file with each picture of a signature replaced by an empty one
    of the same size, so nothing on the page moves; and how many there were."""
    import zipfile

    from PIL import Image
    if eye is None:
        return data, 0
    out, gone = io.BytesIO(), 0
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for item in z.infolist():
            part = z.read(item)
            kind = item.filename.rsplit(".", 1)[-1].lower()
            if "/media/" in item.filename and kind in ("png", "jpg", "jpeg", "gif", "bmp"):
                try:
                    pil = Image.open(io.BytesIO(part))
                    flat = Image.new("RGB", pil.size, "white")
                    rgba = pil.convert("RGBA")
                    flat.paste(rgba, mask=rgba.getchannel("A"))
                    if pil.width > 30 and pil.height > 12 and pil.width > 0.7 * pil.height and eye(flat):
                        blank, buf = Image.new("RGBA", pil.size, (255, 255, 255, 0)), io.BytesIO()
                        (blank if kind in ("png", "gif") else blank.convert("RGB")).save(
                            buf, {"jpg": "JPEG", "jpeg": "JPEG"}.get(kind, kind.upper()))
                        part, gone = buf.getvalue(), gone + 1
                except Exception:                       # noqa: BLE001 — a picture we cannot open stays as it is
                    pass
            new.writestr(item, part)
    return (out.getvalue(), gone) if gone else (data, 0)
