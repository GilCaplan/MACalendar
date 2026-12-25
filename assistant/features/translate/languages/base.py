"""What the translator needs to know about a SCRIPT and a LANGUAGE.

Nothing outside `languages/` names a language: it asks one of these objects.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.features.translate.languages.numbers import plain


@dataclass(frozen=True)
class Script:
    """An alphabet: how to recognise it, which way it runs, how it is drawn."""
    id: str
    letters: str                       # its letters, as the inside of a regex class
    lower: str                         # its plain small letters, the same way: what a list mark is made of
    rtl: bool = False
    slot: str = "latin"                # where Office keeps its font: "latin", "cs" (complex) or "ea" (East Asian)
    office: str = ""                   # its tag in an Office theme's font list
    alphabet: str = ""                 # letters in order that may stand anywhere in a word (test translations)
    items: str = ""                    # what list items are lettered with, in order
    not_items: str = ""                # of those, the ones that are as often something else ("i", a roman one)
    probe: str = "x"                   # a letter as tall as most, to measure and compare fonts by
    plain: str = ""                    # letters about as tall as `probe`, to measure a page by
    height: float = 0.459              # how tall `probe` stands in the usual font for it, in ems
    broken: str = ""                   # a regex no real word matches (a word the model made up)
    spaced: bool = True                # do spaces stand between its words
    fallback: str = "arial"            # the font (`style.FONTS`) that draws it in a PDF when the chosen one cannot

    def count(self, text: str) -> int:
        """How much of the text is in it, in letters; one Chinese sign says as much as three."""
        return len(_class(self.letters).findall(text)) * (1 if self.spaced else 3)

    def has(self, text: str) -> bool:
        return bool(_class(self.letters).search(text))

    @property
    def stands_alone(self) -> str:
        return "".join(c for c in self.items if c not in self.not_items)


@dataclass(frozen=True)
class Language:
    """A language: add one by adding a file beside this one (see `__init__`)."""
    code: str                          # "he"
    name: str                          # "Hebrew": on screen, and how the model is told
    script: Script
    tag: str                           # "he-IL": what an Office file calls it
    fonts: tuple[str, ...]             # ids from `style.FONTS` to offer, the default first
    common: frozenset[str] = frozenset()     # its commonest words: tells languages of ONE alphabet apart
    marks: str = ""                    # letters only it uses, among those (ñ, ß)
    short: frozenset[str] | None = None      # its real two-letter words; None: any two letters may be one
    encodings: tuple[str, ...] = ()    # code pages its older text files come in
    prepare: Callable[[str], str] = field(default=lambda s: s)    # run on its text BEFORE the model sees it
    offered: str = ""                  # the day it was measured with the tab's own model; "" = not yet, so nobody can pick it
    ocr: str = ""                      # Tesseract's name for it: how a scanned page in it is read
    scan: tuple[str, str] = ("", "")   # the file that reads it: which edition ("fast" or "best"), its sha256
    signing: tuple[str, ...] = ()      # what stands beside a signature in it (word starts)
    misread: tuple[tuple[str, str], ...] = ()      # what a scan's reader gets wrong in it: (regex, what it says)
    months: tuple[str, ...] = ()       # January to December, as a date in it names them
    date: Callable[[str, str, str], str] | None = None       # (day or "", month, year or "") -> the date written out
    dates: tuple[str, ...] = ("{d} {m}(?:,? {y})?", "{m} {d}(?:,? {y})?", "{m},? {y}")      # and how one is read in it, regexes
    ordinal: str = ""                  # what a day's number may wear in a date in it, a regex ("st|nd|rd|th")
    money: tuple[tuple[str, str], ...] = ()      # (its currency's foreign name, its own name for it)
    length: float = 1.0                # how long its text runs, English being 1
    units: tuple[tuple[str, str], ...] = ()      # (what follows a number in another language, a regex; its own word)
    thousands: str = ","               # what stands between them; anything else goes with a decimal comma
    numbers: Callable[[str], str] = plain      # its text with every number in plain digits: "22 h 08" -> "22:08"
    signs: tuple[tuple[str, str], ...] = ()      # punctuation the model gets wrong in it: (regex, what stands there)
    abbreviation: str = ""             # what an abbreviation looks like in it (a regex); "" = leave them to the translator
    everyday: frozenset[str] = frozenset()      # abbreviations any translator knows: explaining them only upsets the sentence
    glued: str = ""                    # letters that may be joined to the front of a word ("ה" = the)
    fold: Callable[[str], str] = field(default=str.casefold)      # one spelling for letters and signs that count as the same

    @property
    def rtl(self) -> bool:
        return self.script.rtl


_CLASSES: dict[str, re.Pattern] = {}


def _class(letters: str) -> re.Pattern:
    if letters not in _CLASSES:
        _CLASSES[letters] = re.compile(f"[{letters}]")
    return _CLASSES[letters]
