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


def problems(source: str, target: str, tgt_lang: str) -> list[str]:
    src_plain, tgt_plain = markup.plain(source), markup.plain(target)
    out = []
    if src_plain.strip() and not tgt_plain.strip():
        return ["empty"]
    if not markup.marks_intact(source, target):
        out.append("marks")
    if not _in_language(src_plain, tgt_plain, tgt_lang):
        out.append("script")
    missing = _numbers(src_plain) - _numbers(tgt_plain)
    if missing:
        out.append("numbers")
    n = len(src_plain.strip())
    if n >= 20:
        r = len(tgt_plain.strip()) / n
        if r < 0.3 or r > 3.0:
            out.append("length")
    return out
