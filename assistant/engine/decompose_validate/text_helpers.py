"""Read-only readings of the TRANSCRIPT, shared across the engine.

These are not rules and they change nothing — each answers one question about the
words ("which clock times does this text say?") and several stages ask. They lived in `validate.py` because that is where they were
first needed; they are here because they belong to no single stage.

RETIRED FROM `validate.py` (Gil, 2026-09-08) along with the rest of it. The
original is in `retired/decompose-validate-v1/`.
"""
from __future__ import annotations

import re

# Cadences the data model cannot express. recurrence is one of daily, weekly,
# monthly or yearly, so anything else gets rounded to one of those and
# produces a confidently wrong series. Saying so beats approximating
# silently.
#
# "two days a week" ("every tuesday and thursday") is true only for the
# fast/rule path (`intent/recurrence.py`), which has no slot for more than
# one weekday — the deep track's `resolve.py` reads every named weekday into
# `recur_days` and loses nothing, so the caller (`object_rules.py`) skips
# this specific label when the committed object's own `recur_days` already
# has more than one day in it, rather than announcing a rounding that did
# not happen.
_FEW = r"(?:\d{1,2}|two|three|four|five|six)"
_UNSUPPORTED_CADENCE = [
    # "" is called what was said: "every three days"
    (rf"\bevery\s+(?:(?:other|second|third|{_FEW})\s+days?|{_FEW}\s+(?:weeks|months)"
     r"|(?:second|third)\s+(?:week|(?:mon|tues|wednes|thurs|fri|satur|sun)day)(?!\s+of\b))\b", ""),
    (r"\bevery\s+other\b|\bfortnight|\bbi-?weekly\b|\balternate\s+\w+days?\b",
     "every other week"),
    (r"\b(twice|three times|3 times|two times)\s+(a|per)\s+(week|day|month)\b",
     "more than once a period"),
    (r"\bevery\s+(weekday|week\s?day)\b", "weekdays only"),
    (r"\bevery\s+\w+day\s+and\s+\w+day\b", "two days a week"),
]

# Words that name no particular thing; a calendar full of "meeting" cannot be
# read back. Step 6 consumes this via is_placeholder_title().
_CONTENTLESS_TITLES = {
    "event", "events", "meeting", "meetings", "set meeting", "appointment",
    "activity", "session", "thing", "item", "task", "reminder",
}


_EMPTY_NOUNS = {"event", "events", "activity", "thing", "item"}


def unsupported_cadence(text: str) -> str | None:
    for pat, label in _UNSUPPORTED_CADENCE:
        if m := re.search(pat, text):
            return label or m[0]
    return None


def spoken_times(text: str) -> set:
    """All clock times a command mentions, as HH:MM (both readings for bare hours)."""
    out: set = set()
    t = text.lower().replace(".", ":")
    for m in re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a:m|p:m)?\b", t):
        h, mm, ap = int(m.group(1)), m.group(2) or "00", (m.group(3) or "").replace(":", "")
        if h > 24:
            continue
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        out.add(f"{h % 24:02d}:{mm}")
        if not ap and h <= 12:
            out.add(f"{(h + 12) % 24:02d}:{mm}")
    for m in re.finditer(r"\b(\d{2})(\d{2})\b", t):          # 1930, 0915
        h, mm = int(m.group(1)), m.group(2)
        if h < 24 and int(mm) < 60:
            out.add(f"{h:02d}:{mm}")
    if "noon" in t:
        out.add("12:00")
    if "midnight" in t:
        out.add("00:00")
    return out


def is_placeholder_title(title: str, cfg) -> bool:
    """Would this title be useless in a calendar? ("meeting", "event with X")"""
    t = (title or "").strip().lower().strip(" .-")
    if not t:
        return True
    configured = {k.lower() for k in getattr(cfg.nlu, "event_keywords", [])}
    if t in _CONTENTLESS_TITLES | configured:
        return True
    first, _, rest = t.partition(" ")
    return bool(rest) and first in _EMPTY_NOUNS and \
        rest.split(" ", 1)[0] in ("with", "for", "to", "on", "at", "about", "re")
