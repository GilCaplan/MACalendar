"""How a translation LOOKS: the user's choices when sending a file.

    font_he   the font Hebrew is set in    (default David)
    font_en   the font English is set in   (default Times New Roman)
    size      1.0 matches the original; 0.8 to 1.5 scales it

"original" for a font keeps whatever the document used. A Word, PowerPoint or
Excel file names the font and the reader's computer supplies it; a PDF has to
carry it, so each choice also lists the files to embed, best first. David,
Frank Ruehl and Heebo ship here in their open versions (SIL OFL 1.1, licences
beside them).

Matching the size is done by EYE, not by number: at 12 pt Arial's letters are
14% taller than David's or Times's, so copying the number across makes a page
look shrunken. `optical` is each font's letter height against the usual pair,
Times for English and David for Hebrew, which are set at the same size.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass

HERE = os.path.join(os.path.dirname(__file__), "fonts")
X_HEIGHT, HE_HEIGHT = 0.459, 0.528          # Times's x, David's letter, in ems
SIZES = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5)
SYMBOLS = re.compile(r"symbol|wingding|webding|zapf|dingbat|marlett|math|courier|consol|mono|menlo", re.I)

_LIB = "Liberation{}-{}.ttf"


def _lib(kind: str, mac: str, win: tuple[str, ...], dejavu: str) -> dict[str, list[str]]:
    """Regular/bold/italic/both of a system family: Liberation, then a Mac's or
    Windows's own, then DejaVu."""
    names = {"": ("Regular", "", ""), "B": ("Bold", " Bold", "-Bold"),
             "I": ("Italic", " Italic", "-Oblique" if "Serif" not in dejavu else "-Italic"),
             "BI": ("BoldItalic", " Bold Italic", "-BoldOblique" if "Serif" not in dejavu else "-BoldItalic")}
    return {k: [_LIB.format(kind, a), f"{mac}{b}.ttf", win[i], f"{dejavu}{c}.ttf"]
            for i, (k, (a, b, c)) in enumerate(names.items())}


ARIAL = _lib("Sans", "Arial", ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"), "DejaVuSans")
TIMES = _lib("Serif", "Times New Roman", ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"), "DejaVuSerif")
COURIER = _lib("Mono", "Courier New", ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"), "DejaVuSansMono")
GEORGIA = {"": ["Georgia.ttf", "georgia.ttf", *TIMES[""]], "B": ["Georgia Bold.ttf", "georgiab.ttf", *TIMES["B"]],
           "I": ["Georgia Italic.ttf", "georgiai.ttf", *TIMES["I"]],
           "BI": ["Georgia Bold Italic.ttf", "georgiaz.ttf", *TIMES["BI"]]}
CALIBRI = {"": ["Carlito-Regular.ttf", "calibri.ttf", *ARIAL[""]], "B": ["Carlito-Bold.ttf", "calibrib.ttf", *ARIAL["B"]],
           "I": ["Carlito-Italic.ttf", "calibrii.ttf", *ARIAL["I"]],
           "BI": ["Carlito-BoldItalic.ttf", "calibriz.ttf", *ARIAL["BI"]]}


def _ours(regular: str, bold: str) -> dict[str, list[str]]:
    return {"": [regular], "B": [bold], "I": [regular], "BI": [bold]}        # Hebrew has no italic


# id -> (label, name in an Office file, files to embed in a PDF)
FONTS = {
    "david": ("David", "David", _ours("DavidLibre-Regular.ttf", "DavidLibre-Bold.ttf")),
    "frank": ("Frank Ruehl", "FrankRuehl", _ours("FrankRuhlLibre-wght.ttf", "FrankRuhlLibre-wght.ttf")),
    "heebo": ("Heebo", "Heebo", _ours("Heebo-wght.ttf", "Heebo-wght.ttf")),
    "times": ("Times New Roman", "Times New Roman", TIMES),
    "arial": ("Arial", "Arial", ARIAL),
    "calibri": ("Calibri", "Calibri", CALIBRI),
    "georgia": ("Georgia", "Georgia", GEORGIA),
    "courier": ("Courier New", "Courier New", COURIER),
}
HEBREW_FONTS = ("david", "frank", "heebo", "arial", "times", "original")
ENGLISH_FONTS = ("times", "arial", "calibri", "georgia", "courier", "original")
DEFAULTS = {"font_he": "david", "font_en": "times", "size": 1.0}

# letter height in ems, for an Office file, where there are no glyphs to measure
OPTICAL = {"times new roman": (0.459, 0.589), "david": (0.454, 0.528), "arial": (0.528, 0.599),
           "calibri": (0.466, 0.53), "georgia": (0.481, 0.53), "cambria": (0.466, 0.53),
           "helvetica": (0.523, 0.599), "verdana": (0.545, 0.6), "tahoma": (0.545, 0.6),
           "courier new": (0.423, 0.5), "frankruehl": (0.42, 0.50), "heebo": (0.528, 0.60),
           "aptos": (0.5, 0.56), "segoe ui": (0.5, 0.56)}


def label(font: str) -> str:
    return "Same as the original" if font == "original" else FONTS[font][0]


@dataclass(frozen=True)
class Style:
    font_he: str = "original"
    font_en: str = "original"
    size: float = 1.0

    @classmethod
    def chosen(cls, **got) -> Style:
        """The user's choices over the defaults. Raises ValueError with a sentence."""
        v = {**DEFAULTS, **{k: x for k, x in got.items() if x not in (None, "")}}
        if v["font_he"] not in HEBREW_FONTS:
            raise ValueError("Hebrew fonts are: " + ", ".join(HEBREW_FONTS) + ".")
        if v["font_en"] not in ENGLISH_FONTS:
            raise ValueError("English fonts are: " + ", ".join(ENGLISH_FONTS) + ".")
        try:
            size = float(v["size"])
        except (TypeError, ValueError):
            size = 0.0
        if not 0.5 <= size <= 2:
            raise ValueError("The text size is a number from 0.5 to 2 (1 matches the original).")
        return cls(v["font_he"], v["font_en"], size)

    @classmethod
    def load(cls, text: str) -> Style:
        try:
            return cls.chosen(**json.loads(text or "{}"))
        except (ValueError, TypeError):
            return cls.chosen()

    def dump(self) -> str:
        return json.dumps(asdict(self))

    def font(self, lang: str) -> str:
        return self.font_he if lang == "he" else self.font_en

    def office(self, lang: str) -> str | None:
        """The name to write for text in `lang`, or None to leave the document's."""
        f = self.font(lang)
        return None if f == "original" else FONTS[f][1]

    def office_scale(self, was: str, tgt: str) -> float:
        """How much to change a size so text that was in font `was` (in the
        other language) looks as big in the new font: at most 20%."""
        new = self.office(tgt)
        a, b = OPTICAL.get((was or "").lower()), OPTICAL.get((new or "").lower())
        k = 1.0
        if a and b:
            he_to = tgt == "he"
            k = (a[0] / X_HEIGHT if he_to else a[1] / HE_HEIGHT) / (b[1] / HE_HEIGHT if he_to else b[0] / X_HEIGHT)
        k = 1.0 if abs(k - 1) < 0.04 else k              # too little to see: keep 24 pt, not 24.5
        return min(1.2, max(1 / 1.2, k)) * self.size


ORIGINAL = Style()
