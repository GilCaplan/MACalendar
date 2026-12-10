"""Is a translated segment fit to put back? Deterministic checks, no model.

Each returns a short problem name; an empty list means the segment passes.
The chain retries a failing segment once with the problem named, then falls
back, and never puts a failing one back silently.
"""
from __future__ import annotations

import re
from collections import Counter

from assistant.features.translate import markup
from assistant.features.translate.detect import is_target_script

DIGITS = re.compile(r"\d+(?:[.,:/]\d+)*")


def _numbers(text: str) -> Counter:
    # 1,000 and 1000 are the same number; 3.5 and 3,5 too (Hebrew uses either)
    return Counter(re.sub(r"[.,:/]", "", n) for n in DIGITS.findall(text))


def problems(source: str, target: str, tgt_lang: str) -> list[str]:
    src_plain, tgt_plain = markup.plain(source), markup.plain(target)
    out = []
    if src_plain.strip() and not tgt_plain.strip():
        return ["empty"]
    if not markup.marks_intact(source, target):
        out.append("marks")
    if not is_target_script(tgt_plain, tgt_lang):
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
