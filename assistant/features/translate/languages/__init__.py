"""The languages the translator knows, and the questions the rest of it asks.

TO ADD A LANGUAGE: add one file here holding a `LANGUAGE = Language(...)` (copy
`french.py`; a new alphabet also gets a `Script` in `scripts.py`). Nothing else
names a language: the chain, the checks, every file format, the scan reader's
files, the routes and both screens read it from here, and
`tests/unit/test_translate_languages.py` runs every pair of registered languages
through every format. What a file cannot promise is that the MODEL is good at
the language: measure that (`experiments/bakeoff.py`, on FLORES-200), then write
the day in its file, `offered="2026-12-22"`.

Three lists: `registry()`, every file here; `offered()`, the measured ones,
which a person may pick; `active()`, the ones translated between now, in order,
English and Hebrew by default.
"""
from __future__ import annotations

import importlib
import pkgutil
import re
from collections.abc import Iterable
from functools import lru_cache

from assistant.features.translate.languages.base import Language, Script

DEFAULT = ("en", "he")


@lru_cache(maxsize=1)
def registry() -> dict[str, Language]:
    out = {}
    for m in pkgutil.iter_modules(__path__):
        lang = getattr(importlib.import_module(f"{__name__}.{m.name}"), "LANGUAGE", None)
        if isinstance(lang, Language):
            if lang.code in out:
                raise ValueError(f"Two languages call themselves {lang.code!r}.")
            out[lang.code] = lang
    return dict(sorted(out.items()))


def get(code: str) -> Language:
    try:
        return registry()[code]
    except KeyError:
        raise ValueError(f"Unknown language {code!r}; known: {', '.join(registry())}.") from None


def offered() -> tuple[str, ...]:
    """The languages a person may pick, the first measured first."""
    return tuple(c for c, lang in sorted(registry().items(), key=lambda x: (x[1].offered, x[1].name)) if lang.offered)


def name(code: str | None) -> str:
    return registry()[code].name if code in registry() else (code or "")


def alphabets() -> list[Script]:
    return list({lang.script.id: lang.script for lang in registry().values()}.values())


def active(cfg=None, chosen=None) -> tuple[str, ...]:
    """The codes the user translates between, in order: what they picked in
    the app (`chosen`, kept in the tab's store), else config.yaml's list."""
    picked = tuple(dict.fromkeys(c for c in chosen or () if c in offered()))
    if len(picked) > 1:
        return picked
    if cfg is None:
        return DEFAULT
    codes = tuple(dict.fromkeys(c for c in cfg.translate.languages if get(c)))
    return codes if len(codes) > 1 else DEFAULT


def partner(code: str, among: Iterable[str] = DEFAULT) -> str:
    """What to translate into when only the other side is known: the first of
    the user's languages that is not it."""
    return next(c for c in (*among, *DEFAULT) if c != code)


def directions(among: Iterable[str] = DEFAULT) -> list[dict]:
    """The choices a screen offers. Two languages: either way, or let the
    document say. More: name the target; the source is read from the document."""
    codes = list(among)
    if len(codes) == 2:
        a, b = codes
        # the languages named even on the default: "Auto" alone never said what came
        # back, or that it could be changed (Gil, 2026-12-22)
        return [{"label": f"{name(a)} \u21c4 {name(b)}, either way", "src": None, "tgt": None},
                *({"label": f"{name(s)} → {name(t)}", "src": s, "tgt": t} for s, t in ((a, b), (b, a)))]
    return [{"label": f"Into {name(c)}", "src": None, "tgt": c} for c in codes]


# ------------------------------------------------------------ reading text

def identify(text: str, among: Iterable[str] = DEFAULT) -> str | None:
    """Which of these languages a text is in: by its alphabet, and where two
    share one, by their commonest words and own letters. None with no letters
    of any of them; the first of a tie."""
    langs = [get(c) for c in among]
    seen = {s.id: s.count(text) for s in {lang.script.id: lang.script for lang in langs}.values()}
    if not any(seen.values()):
        return None
    # names and terms stay Latin inside other scripts, so on a tie Latin loses
    top = max(seen, key=lambda i: (seen[i], i != "latin"))
    same = [lang for lang in langs if lang.script.id == top]
    if len(same) == 1:
        return same[0].code
    return max(same, key=lambda lang: _likeness(text, lang)).code


def _likeness(text: str, lang: Language) -> float:
    words = re.findall(r"[^\W\d_]+", apart(text.lower()))
    return sum(w in lang.common for w in words) + 2 * sum(c in lang.marks for c in text.lower())


def surely(text: str, code: str, among: Iterable[str] = DEFAULT) -> bool:
    """Is it clear, not only likely, that `text` is in `code`? An alphabet of
    its own makes it clear; a shared one takes two of its common words more
    than any other language has."""
    if identify(text, among) != code:
        return False
    lang = get(code)
    rivals = [get(c) for c in among if c != code and get(c).script.id == lang.script.id]
    return not rivals or _likeness(text, lang) >= 2 + max(_likeness(text, r) for r in rivals)


def source_of(segments: Iterable[str], tgt: str) -> str:
    """The language a document is in when nobody said, rebuilding it in `tgt`."""
    return identify(" ".join(segments), tuple(dict.fromkeys((*DEFAULT, tgt)))) or tgt


_WIDE = "\u3000-\u303f\uff00-\uff65"       # the full-width signs of a script without spaces
_OPENS, _SHUTS = "（〈《「『【〔", "、。，．：；！？）〉》」』】〕％…”’,.;:!?)%"      # nothing breaks after one, or before one


def _unspaced() -> str:
    return "".join(s.letters for s in alphabets() if not s.spaced)


def apart(text: str, by: str = " ") -> str:
    """`by` put in wherever a word may end in a script written without spaces, so that text can
    be split on spaces, or broken into lines, whatever it is in. Any other text comes back as it is."""
    own = _unspaced()
    return re.sub(rf"(?<=[{own}{_WIDE}])(?<![{_OPENS}])(?=[^\s{_SHUTS}])|(?<=[^\s{_OPENS}“‘(])(?=[{own}{_OPENS}])",
                  by, text) if own else text


def together(text: str) -> str:
    """The other way: lines joined with a space, without it where the script has none."""
    own = _unspaced()
    return re.sub(rf"(?<=[{own}{_WIDE}]) (?=[{own}{_WIDE}])", "", text) if own else text


# Right-to-left letters of any alphabet, registered or not (digits apart).
RTL = re.compile(r"[֐-ٟٮ-ۯۺ-ࣿיִ-﷿ﹰ-ﻼ]")
LETTER = re.compile(r"[^\W\d_]")


def reads_rtl(text: str) -> bool:
    """Is most of it written right to left? (Either way on a tie: rtl, since
    foreign names inside such text are the rule.)"""
    r = len(RTL.findall(text))
    return r > 0 and r >= len([c for c in LETTER.findall(text) if not RTL.match(c)])


def is_short_word(letters: str) -> bool:
    """Are these two letters a word of some language ("no", "של"), or noise?"""
    if len(letters) != 2:
        return False
    for lang in registry().values():
        if all(map(lang.script.has, letters)) and (lang.short is None or letters.lower() in lang.short):
            return True
    return False


@lru_cache(maxsize=1)
def item_letters() -> str:
    """Every alphabet's small letters, as the inside of a regex class."""
    return "".join(s.lower for s in alphabets())


def options(cfg, chosen=None) -> dict:
    """Everything a screen needs to offer the choices, so that no screen holds
    a list of languages or fonts of its own."""
    from assistant.features.translate.style import ORIGINAL_FONT, SIZES, Style, label
    codes = active(cfg, chosen)
    style = Style.of(cfg)
    return {
        "languages": [{"code": c, "name": get(c).name, "rtl": get(c).rtl,
                       "fonts": [{"id": f, "label": label(f)} for f in (*get(c).fonts, ORIGINAL_FONT)]}
                      for c in codes],
        "directions": directions(codes),
        "sizes": list(SIZES),
        "defaults": {"fonts": {c: style.font(c) for c in codes}, "size": style.size,
                     "signatures": style.signatures, "names": style.names},
        "signatures": [{"id": "keep", "label": "Keep as they are"}, {"id": "remove", "label": "Remove"}],
        "names": [{"id": "keep", "label": "As written"}, {"id": "target", "label": "In its letters"}],
        # the languages that may be picked, and the ones that are (Gil, 2026-12-22: "why only english and hebrew")
        "offered": [{"code": c, "name": get(c).name} for c in offered()],
        "chosen": list(codes),
    }
