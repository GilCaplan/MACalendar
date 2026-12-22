"""Reading the words in a picture of a page (a scan), on this machine.

Tesseract (Apache-2.0) through `tesserocr` (MIT), whose wheel carries the
library. The language files are put on the machine by the installer and the
updater (`python -m assistant.features.translate.ocr`), never fetched while
the assistant runs. Nothing here knows about
PDFs or about translating; `formats/scan.py` does the rest.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field

_LOCK = threading.Lock()
_readers: dict[tuple[str, ...], object] = {}


_FROM = "https://github.com/tesseract-ocr/tessdata_{}/raw/main/{}.traineddata"
# Apache-2.0, pinned by hash. Hebrew is the larger, better file (on simulated
# scans 0.96 of the words against 0.90); for English the small one is as good.
FILES = {
    "heb": (_FROM.format("best", "heb"), "dbaa827aea6bc21215638447f17783a1004987c2d0bf5573d111fee397abdae5"),
    "eng": (_FROM.format("fast", "eng"), "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"),
    # the other languages Translate offers (2026-12-22): ticked, a scan asked for a file nobody had put there
    "fra": (_FROM.format("fast", "fra"), "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"),
    "rus": (_FROM.format("fast", "rus"), "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225"),
    "ara": (_FROM.format("fast", "ara"), "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729"),
}


@dataclass
class Word:
    text: str
    box: tuple[float, float, float, float]          # left, top, right, bottom, in pixels
    sure: float                                     # 0..100
    line: int                                       # which line of the page it stands on
    base: float                                     # the line's baseline under the word, in pixels
    letters: list[tuple[str, tuple]] = field(default_factory=list)      # each with its own box


def data_dir() -> str:
    return (os.environ.get("MACALENDAR_OCR_DATA")
            or os.path.join(os.path.expanduser("~"), ".assistant_tools", "ocr"))


def missing(codes: tuple[str, ...]) -> str:
    """Why these languages cannot be read here, in words; "" when they can."""
    try:
        import tesserocr  # noqa: F401
    except ImportError:
        return "the reader for scanned pages is not installed"
    lost = [c for c in codes if not os.path.exists(os.path.join(data_dir(), f"{c}.traineddata"))]
    return f"the reading file for {', '.join(lost)} is not installed" if lost else ""


def read(image, codes: tuple[str, ...], dpi: int = 300, one_line: bool = False,
         only: str = "") -> list[Word]:
    """The words of a PIL picture, in reading order. `codes` are Tesseract's
    names of the languages that may be on it ("heb", "eng"). `one_line`: the picture is a single line, not a page;
    `only`: the signs that can be in it."""
    import tesserocr
    level = tesserocr.RIL
    with _LOCK:                                     # one reader, and it is not thread-safe
        api = _readers.get(codes)
        if api is None:
            api = _readers[codes] = tesserocr.PyTessBaseAPI(
                path=data_dir(), lang="+".join(codes), psm=tesserocr.PSM.AUTO)
        api.SetPageSegMode(tesserocr.PSM.SINGLE_LINE if one_line else tesserocr.PSM.AUTO)
        api.SetVariable("tessedit_char_whitelist", only)
        api.SetImage(image)
        api.SetSourceResolution(dpi)
        api.Recognize()
        out: list[Word] = []
        it = api.GetIterator()
        if it is None:
            return out
        line = -1
        while True:
            if it.IsAtBeginningOf(level.TEXTLINE):
                line += 1
            box = None if it.Empty(level.WORD) else it.BoundingBox(level.WORD)
            text = it.GetUTF8Text(level.WORD) if box else ""
            if text and text.strip():
                base = it.Baseline(level.WORD)      # ((x1, y1), (x2, y2)) or None
                out.append(Word(text, box, it.Confidence(level.WORD), line,
                                (base[0][1] + base[1][1]) / 2 if base else box[3]))
                while True:
                    b = it.BoundingBox(level.SYMBOL)
                    s = it.GetUTF8Text(level.SYMBOL) if b else ""
                    if s:
                        out[-1].letters.append((s, b))
                    if it.IsAtFinalElement(level.WORD, level.SYMBOL) or not it.Next(level.SYMBOL):
                        break
                # the word's own text is stored as it LOOKS when it runs right to left
                out[-1].text = "".join(s for s, _ in out[-1].letters) or out[-1].text
            if not it.Next(level.WORD):
                break
        api.Clear()
        return out


def _install(say) -> bool:
    import importlib.util
    import subprocess
    import sys
    if importlib.util.find_spec("tesserocr"):
        return True
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--only-binary=:all:", "tesserocr>=2.8"],
                       capture_output=True, text=True)
    if r.returncode:
        say("   the reader for scanned pages has no build for this computer; scans will not be translated here")
    return r.returncode == 0


def fetch(say=print) -> bool:
    """Put the missing language files in `data_dir()`. For the installer."""
    import hashlib
    import urllib.request
    ok = True
    for code, (url, sha) in FILES.items():
        path = os.path.join(data_dir(), f"{code}.traineddata")
        if os.path.exists(path):
            continue
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                data = r.read()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError("it did not match its pinned hash")
            os.makedirs(data_dir(), exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
            say(f"   {code}: the file for reading scanned pages is in place")
        except Exception as e:                      # noqa: BLE001 — scans stay unread, nothing else is hurt
            ok = False
            say(f"   {code}: could not get the file for reading scanned pages ({e})")
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if _install(print) and fetch() else 1)
