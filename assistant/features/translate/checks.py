"""Is a translated segment fit to put back? Deterministic checks, no model.

Each returns a short problem name; an empty list means the segment passes.
The chain retries a failing segment once with the problem named, then falls
back, and never puts a failing one back silently.
"""
from __future__ import annotations

import re
from collections import Counter

from assistant.features.translate import markup
from assistant.features.translate.detect import HEBREW, LATIN, is_target_script

DIGITS = re.compile(r"\d+(?:[.,:/]\d+)*")


def _number(n: str) -> str:
    """One number, written one way: thousands separators dropped (1,000 = 1000),
    a decimal comma read as a point (3,5 = 3.5). The point, colon and slash
    themselves stay, so 3.5 is not 35 and 10:30 is not 10.30 (QA C23)."""
    n = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", n)
    return n.replace(",", ".")


def _decade(n: str, others) -> bool:
    """Hebrew says "the twenties" in two digits (שנות ה-20), English in four
    (1920s): the same decade either way."""
    return len(n) in (2, 4) and n.isdigit() and n[-1] == "0" and any(
        o.isdigit() and {len(o), len(n)} == {2, 4} and o[-2:] == n[-2:] for o in others)


def _numbers(text: str) -> Counter:
    return Counter(_number(n) for n in DIGITS.findall(text))


def _in_language(source: str, target: str, lang: str) -> bool:
    """Is the answer in the target language? Names, acronyms and addresses stay
    as they are ("הוראות טופס Grants.gov"), so words carried over from the
    source do not count against it — once it says something in its own letters.
    A one-word name or address may come back whole; a phrase may not."""
    if is_target_script(target, lang):
        return True
    own = HEBREW if lang == "he" else LATIN
    kept = set(re.findall(r"[^\s,;:()]+", source))
    words = re.findall(r"[^\s,;:()]+", target)
    if not own.search(target):
        lettered = [w for w in words if re.search(r"[^\W\d_]", w)]
        return all(w in kept for w in words) and all(
            w.isupper() or re.search(r"\w[.@/]\w", w) for w in lettered)
    return is_target_script(" ".join(w for w in words if w not in kept), lang)


# ך ם ן ף ץ stand only at a word's end; inside one the model made the word up
# ("ונדלףם"). An apostrophe or gershayim ends nothing.
BROKEN = re.compile(r"[א-ת][ךםןףץ][א-ת]")
FOREIGN = re.compile(r"(?<![\w.@/:+-])[a-z\u00DF-\u00FF]{3,}(?![\w@/]|\.\w)")


def _stray_words(source: str, target: str, lang: str) -> bool:
    """A Hebrew answer holding an ordinary foreign word: one left untranslated
    ("inches") or from a third language ("traités"). Small letters only: names,
    acronyms, addresses and units keep their form."""
    if lang != "he" or not HEBREW.search(target):
        return False
    quoted = re.findall(r"[\"“”'‘’«][^\"“”'‘’»]*[\"“”'‘’»]|\([^)]*\)", target)
    inside = " ".join(quoted)
    return any(w not in inside for w in FOREIGN.findall(target))


def runaway(source: str, target: str) -> bool:
    """Did the model get stuck repeating itself ("ישיים ישיים ישיים ...")? Five
    of the same one to eight words in a row, where the source has no such run."""
    loop = re.compile(r"(?<!\S)(\S+(?:\s+\S+){0,7}?)(?:\s+\1){4,}(?!\S)")
    def words(t):
        return any(re.search(r"\w", m.group(1)) for m in loop.finditer(t))
    return words(markup.plain(target)) and not words(markup.plain(source))


def problems(source: str, target: str, tgt_lang: str) -> list[str]:
    src_plain, tgt_plain = markup.plain(source), markup.plain(target)
    out = []
    if src_plain.strip() and not tgt_plain.strip():
        return ["empty"]
    if not markup.marks_intact(source, target):
        out.append("marks")
    if not _in_language(src_plain, tgt_plain, tgt_lang):
        out.append("script")
    if runaway(source, target):
        out.append("repeats")
    if tgt_lang == "he" and BROKEN.search(tgt_plain) and not BROKEN.search(src_plain):
        out.append("spelling")
    if _stray_words(src_plain, tgt_plain, tgt_lang):
        out.append("foreign")
    here = _numbers(tgt_plain)
    missing = [n for n in _numbers(src_plain) - here if not _decade(n, here)]
    if missing:
        out.append("numbers")
    n = len(src_plain.strip())
    if n >= 20:
        r = len(tgt_plain.strip()) / n
        if r < 0.3 or r > 3.0:
            out.append("length")
    return out
