"""Days joined by a word: "from January 24 to January 28", "the 5th to the 9th
of March", "from Monday to Wednesday". The one list of shapes, for the chat's
questions and the engine's commands; each turns the two ends into dates in its
own way (a question looks back as well, a command looks ahead)."""
from __future__ import annotations

import datetime as dt
import re
from typing import NamedTuple

from assistant.common.wordlists import MONTHS, WEEKDAYS

_MONTH, _DAY = "|".join(MONTHS), "|".join(WEEKDAYS)
_END = (rf"(?:(?:{_DAY}),?\s+)?(?:({_MONTH})\s+)?(?:the\s+)?(?<![\d:/])(\d{{1,2}})(st|nd|rd|th)?"
        rf"(?!\s*[ap]\.?m\b)(?!\d|[:/]\d)(?:\s+(?:of\s+)?({_MONTH})(?!\s+\d{{1,2}}(?!\d)))?")
_TO = r"(\bto\b|\buntil\b|\btill\b|\bthrough\b|\band\b|-|\u2013)"
_JOINED = re.compile(rf"\b(?:(between)\s+)?{_END}\s*{_TO}\s*{_END}\b")
_WEEKDAYS = re.compile(rf"\b(from|between)\s+((?:(?:this|next)\s+)?(?:{_DAY}))\s*{_TO}\s*((?:(?:this|next)\s+)?(?:{_DAY}))\b")
#: a text that names one day
A_DAY = re.compile(rf"\b(?:{_DAY}|today|tonight|tomorrow|\d{{1,2}}(?:st|nd|rd|th))\b")
#: longer than this is a slip, not a stay
MOST = 92


class Joined(NamedTuple):
    first: str          # "24 january", or "the 24th"
    second: str
    word: str           # what joins them
    between: bool
    month: bool         # either names its month
    start: int
    end: int


def joined(low: str):
    """Every pair of dates joined in a text in small letters, as said."""
    for m in _JOINED.finditer(low):
        between, m1, d1, th, m1b, word, m2, d2, _, m2b = m.groups()
        first, second = m1 or m1b, m2 or m2b
        if first or second or th:                        # "5 to 9" alone is hours
            a, b = (f"{d} {month}" if month else f"the {d}th" for d, month in ((d1, first or second), (d2, second or first)))
            yield Joined(a, b, word, bool(between), bool(first or second), m.start(), m.end())


class Days(NamedTuple):
    first: dt.date
    last: dt.date
    start: int
    end: int


def pairs(low: str, asked: bool = False) -> list[Joined]:
    """The days joined in a text in small letters, weekdays too. "between Monday
    and Wednesday" counts only when `asked` about: to book, it is a choice of one."""
    found = [*joined(low), *(Joined(m[2], m[4], m[3], m[1] == "between", False, m.start(), m.end())
                             for m in _WEEKDAYS.finditer(low))]
    return [j for j in found if j.word != "and" or (asked and j.between)]


def ahead(text: str, today: dt.date, asked: bool = False) -> Days | None:
    """The days a COMMAND covers, first to last, and where it says so. "until"
    leaves out the day it names, as it does for a series; "to" and "through"
    keep it. None for one day and for more than `MOST` days."""
    from assistant.engine.decompose_validate.resolve import resolve_date
    low = text.lower()
    found = pairs(low, asked)
    if len(found) != 1:
        return None
    j = found[0]
    a = resolve_date(j.first, today)
    b = resolve_date(j.second, dt.date.fromisoformat(a)) if a else None
    if not a or not b:
        return None
    first, last = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    if j.word in ("until", "till"):
        last -= dt.timedelta(days=1)
    lead = re.search(r"\b(?:from|on|for|between)\s+(?:the\s+)?$", low[:j.start])
    return Days(first, last, lead.start() if lead else j.start, j.end) if 0 < (last - first).days < MOST else None


def weekend(today: dt.date) -> tuple[dt.date, dt.date]:
    """The one going on or the next to come: Friday and Saturday, and on a Saturday what is left of it."""
    if today.weekday() == 5:
        return today, today
    friday = today + dt.timedelta(days=(4 - today.weekday()) % 7)
    return friday, friday + dt.timedelta(days=1)


def asked(text: str, today: dt.date) -> dict:
    """The days a schedule QUESTION covers when they are more than one, as the
    intent's own fields; {} for a single day, which is read like any other date."""
    if days := ahead(text, today, asked=True):
        return {"scope": "today", "date": days.first.isoformat(), "last": days.last.isoformat()}
    low = text.lower()
    if A_DAY.search(low):                               # "on tuesday next week" is that one day
        return {}
    if re.search(r"\b(?:this|the)\s+weekend\b", low):
        first, last = weekend(today)
        return {"scope": "today", "date": first.isoformat(), "last": last.isoformat() if last > first else None}
    m = re.search(r"\b(this|next)\s+(week|month)\b", low)
    return {"scope": m[0] if m[0] != "this week" else "week", "date": None} if m else {}
