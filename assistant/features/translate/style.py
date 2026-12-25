"""How a translation LOOKS: the user's choices when sending a file.

    fonts     the font each language is set in, by code: {"he": "david"}; one
              not named gets its language's first font (David, Times New Roman)
    names     "keep" writes the names of people, companies, brands and products
              as the source does (everything else is translated); "target" writes
              them in the translation's own letters too
    signatures  "keep" leaves a handwritten signature as it is (it is never
              translated); "remove" takes it out of the translation
    size      1.0 matches the original; 0.8 to 1.5 scales it

"original" for a font keeps whatever the document used. A Word, PowerPoint or
Excel file names the font and the reader's computer supplies it; a PDF has to
carry it, so each choice also lists the files to embed, best first. David,
Frank Ruehl and Heebo ship here in their open versions, and Noto Sans SC stands in
for Microsoft YaHei and JhengHei (SIL OFL 1.1, licences beside them; cut down to 10,338 Chinese
signs: GB2312, everyday Big5, Hong Kong's school list, common Cantonese ones, China's list of 8,105
and 13 for names; one shape each, the mainland's;
a sign its bold lacks is drawn in the regular).

Matching the size is done by EYE, not by number: at 12 pt Arial's letters are
14% taller than David's or Times's, so copying the number across makes a page
look shrunken. `OPTICAL` is each font's letter height per alphabet, against
the usual one (`Script.height`): Times for Latin, David for Hebrew, which are
set at the same size.
"""
from __future__ import annotations

import functools
import json
import os
import re
from dataclasses import asdict, dataclass, field

from assistant.features.translate import languages

HERE = os.path.join(os.path.dirname(__file__), "fonts")
SIZES = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5)
SIGNATURES = ("keep", "remove")
NAMES = ("keep", "target")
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
    return {"": [regular], "B": [bold], "I": [regular], "BI": [bold]}        # Hebrew and Chinese have no italic


# id -> (label, name in an Office file, files to embed in a PDF)
FONTS = {
    "david": ("David", "David", _ours("DavidLibre-Regular.ttf", "DavidLibre-Bold.ttf")),
    "frank": ("Frank Ruehl", "FrankRuehl", _ours("FrankRuhlLibre-wght.ttf", "FrankRuhlLibre-wght.ttf")),
    "heebo": ("Heebo", "Heebo", _ours("Heebo-wght.ttf", "Heebo-wght.ttf")),
    "yahei": ("Microsoft YaHei", "Microsoft YaHei", _ours("NotoSansSC-Regular.ttf", "NotoSansSC-Bold.ttf")),
    "jhenghei": ("Microsoft JhengHei", "Microsoft JhengHei", _ours("NotoSansSC-Regular.ttf", "NotoSansSC-Bold.ttf")),
    "times": ("Times New Roman", "Times New Roman", TIMES),
    "arial": ("Arial", "Arial", ARIAL),
    "calibri": ("Calibri", "Calibri", CALIBRI),
    "georgia": ("Georgia", "Georgia", GEORGIA),
    "courier": ("Courier New", "Courier New", COURIER),
}
ORIGINAL_FONT = "original"
FONT_DIRS = [os.environ.get("TRANSLATE_FONT_DIR", ""), HERE,
             "/usr/share/fonts/truetype/crosextra",
             "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/liberation",
             "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/dejavu",
             "/usr/share/fonts/truetype/msttcorefonts",
             "/System/Library/Fonts/Supplemental", "/Library/Fonts",
             os.path.expanduser("~/Library/Fonts"), "C:/Windows/Fonts"]
# An original's own kind of font, when the user asks to keep it.
FAMILY_FONT = {"sans": "arial", "serif": "times", "mono": "courier"}


@functools.lru_cache(maxsize=256)
def _holds(path: str, letter: str) -> bool:
    from fontTools.ttLib import TTFont
    return ord(letter) in TTFont(path, lazy=True).getBestCmap()


def _font_path(font: str, style: str, letter: str = "") -> str | None:
    """The file for a font id (or an original's family) in one style: the first
    one here that holds `letter`, so a script a font lacks is not drawn empty."""
    files = FONTS[FAMILY_FONT.get(font, font)][2]
    for name in files.get(style) or files[""]:
        for d in FONT_DIRS:
            path = os.path.join(d, name) if d else ""
            if d and os.path.exists(path) and (not letter or _holds(path, letter)):
                return path
    if style:
        return _font_path(font, "", letter)    # no bold file: regular beats nothing
    last = next((s.fallback for s in languages.alphabets() if letter and s.has(letter)), "arial")
    if font not in ("sans", last):
        return _font_path(last, "", letter)
    return None


# letter height in ems, for an Office file, where there are no glyphs to measure
OPTICAL = {
    "latin": {"times new roman": 0.459, "david": 0.454, "arial": 0.528, "calibri": 0.466, "georgia": 0.481,
              "cambria": 0.466, "helvetica": 0.523, "verdana": 0.545, "tahoma": 0.545, "courier new": 0.423,
              "frankruehl": 0.42, "heebo": 0.528, "aptos": 0.5, "segoe ui": 0.5},
    "hebrew": {"times new roman": 0.589, "david": 0.528, "arial": 0.599, "calibri": 0.53, "georgia": 0.53,
               "cambria": 0.53, "helvetica": 0.599, "verdana": 0.6, "tahoma": 0.6, "courier new": 0.5,
               "frankruehl": 0.50, "heebo": 0.60, "aptos": 0.56, "segoe ui": 0.56},
}
OPTICAL["cyrillic"] = OPTICAL["latin"]          # drawn to match, in every one of these
# An alphabet not listed is set at the same number, which is right for a font that holds both.


def label(font: str) -> str:
    return "Same as the original" if font == ORIGINAL_FONT else FONTS[font][0]


def _height(font: str | None, script) -> float | None:
    """A font's letter height next to the usual one for that alphabet."""
    h = OPTICAL.get(script.id, {}).get((font or "").lower())
    return h / script.height if h else None


@dataclass(frozen=True)
class Style:
    """`Style()` leaves a document's own fonts and size; `Style.chosen()` is the
    defaults with the user's choices over them."""
    fonts: dict[str, str] = field(default_factory=dict)
    size: float = 1.0
    signatures: str = "keep"
    defaults: bool = False             # a language not in `fonts`: its own default, or the original's
    names: str = "keep"                # how names are written (NAMES); the only choice that changes the WORDS

    @classmethod
    def chosen(cls, fonts: dict | None = None, size=None, signatures: str | None = None,
               names: str | None = None) -> Style:
        """Raises ValueError with a sentence when a choice does not exist."""
        picked = {}
        for code, f in (fonts or {}).items():
            lang = languages.get(code)
            if f in (None, ""):
                continue
            if f not in (*lang.fonts, ORIGINAL_FONT):
                raise ValueError(f"{lang.name} fonts are: " + ", ".join((*lang.fonts, ORIGINAL_FONT)) + ".")
            picked[code] = f
        try:
            size = 1.0 if size in (None, "") else float(size)
        except (TypeError, ValueError):
            size = 0.0
        if not 0.5 <= size <= 2:
            raise ValueError("The text size is a number from 0.5 to 2 (1 matches the original).")
        signatures = signatures or "keep"
        if signatures not in SIGNATURES:
            raise ValueError("Signatures are kept or removed: send " + " or ".join(SIGNATURES) + ".")
        names = names or "keep"
        if names not in NAMES:
            raise ValueError("Names are kept as written or written in the translation's letters: send "
                             + " or ".join(NAMES) + ".")
        return cls(picked, size, signatures, True, names)

    @classmethod
    def of(cls, cfg) -> Style:
        """The look config.yaml asks for."""
        return cls.chosen(cfg.translate.fonts, cfg.translate.size, cfg.translate.signatures,
                          getattr(cfg.translate, "names", "keep"))

    def over(self, fonts: dict | None = None, size=None, signatures: str | None = None,
             names: str | None = None) -> Style:
        """This look with some choices changed."""
        return Style.chosen({**self.fonts, **(fonts or {})}, self.size if size in (None, "") else size,
                            signatures or self.signatures, names or self.names)

    @classmethod
    def load(cls, text: str) -> Style:
        try:
            v = json.loads(text or "{}")
            return cls.chosen(v.get("fonts"), v.get("size"), v.get("signatures"), v.get("names"))
        except (ValueError, TypeError, AttributeError):
            return cls.chosen()

    def dump(self) -> str:
        v = asdict(self)
        v.pop("defaults")
        return json.dumps(v)

    def font(self, lang: str) -> str:
        return self.fonts.get(lang) or (languages.get(lang).fonts[0] if self.defaults else ORIGINAL_FONT)

    def office(self, lang: str) -> str | None:
        """The name to write for text in `lang`, or None to leave the document's."""
        f = self.font(lang)
        return None if f == ORIGINAL_FONT else FONTS[f][1]

    def slots(self, src: str | None, tgt: str) -> dict[str, str | None]:
        """The font for each of the places an Office file keeps one ("latin",
        "cs", "ea"): the translation's own first, then the source's, then, for
        numbers and names in a place neither uses, that of a default language."""
        out: dict[str, str | None] = {"latin": None, "cs": None, "ea": None}
        for code in (tgt, src, *languages.DEFAULT):
            if code and out[languages.get(code).script.slot] is None:
                out[languages.get(code).script.slot] = self.office(code)
        return out

    def office_scale(self, was: str, src: str | None, tgt: str) -> float:
        """How much to change a size so text that was in font `was` in the
        source's alphabet looks as big in the new font: at most 20%."""
        a = _height(was, languages.get(src).script) if src else None
        b = _height(self.office(tgt), languages.get(tgt).script)
        k = a / b if a and b else 1.0
        k = 1.0 if abs(k - 1) < 0.04 else k              # too little to see: keep 24 pt, not 24.5
        return min(1.2, max(1 / 1.2, k)) * self.size


ORIGINAL = Style()
