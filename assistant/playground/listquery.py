"""Searching a list block's rows on screen (Gil, 2026-12-08: "basic query
features to help maneuver and top k"). Pure, so the computer and the phone
(`PlayListQuery` in PlaygroundBlocks.swift) can be held to the same answers.

A row matches when EVERY word of the query appears in its shown text (any
case). Matches are ranked by their hits (a query word standing whole in the text
scores 2, one starting a word of it 1, one inside a word 0), then the text
that starts with the query, then their order on the list. The filter keeps rows whose choice
field holds the picked value ("" = all). `top` keeps the first k.
"""
from __future__ import annotations

import re


def words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", str(text or "").lower().strip()) if w]


def _hit(word: str, text_words: list[str]) -> int:
    """2 when the word stands whole in the text, 1 when it starts one of its words."""
    return 2 if word in text_words else 1 if any(t.startswith(word) for t in text_words) else 0


def query(rows: list[tuple[str, dict]], q: str = "", field: str = "", value: str = "", top: int = 0) -> tuple[list, int]:
    """(the rows to show, how many matched before `top`). `rows` is
    [(shown text, the row's data)], in list order."""
    want = words(q)
    kept = []
    for i, (text, data) in enumerate(rows):
        if field and value and str(data.get(field) or "") != value:
            continue
        low = str(text or "").lower()
        if want and not all(w in low for w in want):
            continue
        tw = re.findall(r"[\w']+", low)
        score = sum(_hit(w, tw) for w in want)
        lead = bool(want) and low.startswith(" ".join(want))
        kept.append((-score, not lead, i, (text, data)))
    kept.sort(key=lambda k: k[:3])
    out = [k[3] for k in kept]
    return (out[:top] if top > 0 else out), len(out)
