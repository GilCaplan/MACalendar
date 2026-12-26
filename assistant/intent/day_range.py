"""Days joined by a word: "from January 24 to January 28", "the 5th to the 9th
of March", "from Monday to Wednesday". The one list of shapes, for the chat's
questions and the engine's commands; each turns the two ends into dates in its
own way (a question looks back as well, a command looks ahead)."""
from __future__ import annotations

import datetime as dt
import re
from typing import NamedTuple

from assistant.common.wordlists import MONTH_INDEX, MONTHS, WEEKDAYS

_MONTH, _DAY = "|".join(MONTHS), "|".join(WEEKDAYS)
_END = (rf"(?:(?:{_DAY}),?\s+)?(?:({_MONTH})\s+)?(?:the\s+)?(?<![\d:/])(\d{{1,2}})(st|nd|rd|th)?"
        rf"(?!\s*[ap]\.?m\b)(?!\d|[:/]\d)(?:\s+(?:of\s+)?({_MONTH})(?!\s+\d{{1,2}}(?!\d)))?")
_TO = r"(\bto\b|\buntil\b|\btill\b|\bthrough\b|\band\b|-|\u2013)"
_JOINED = re.compile(rf"\b(?:(between)\s+)?{_END}\s*{_TO}\s*{_END}\b")
_WEEKDAYS = re.compile(rf"\b(from|between)\s+((?:(?:this|next)\s+)?(?:{_DAY}))\s*{_TO}\s*((?:(?:this|next)\s+)?(?:{_DAY}))\b")
#: said bare, "to" and the like only: "sunday and tuesday" is two days, not a stretch of them
_BARE = re.compile(rf"(?<!\bevery )(?<!\beach )(?<!\bother )\b((?:(?:this|next)\s+)?(?:{_DAY}))\s*(\bto\b|\buntil\b|\btill\b|\bthrough\b|-|\u2013)\s*((?:(?:this|next)\s+)?(?:{_DAY}))\b")
_HOW_MANY = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_FOR = rf"\bfor\s+(?P<n>\d{{1,2}}|{'|'.join(_HOW_MANY)})\s+(?P<unit>day|week)s?"
_DATE = (rf"(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_MONTH})|(?:{_MONTH})\s+(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)?"
         r"|the\s+\d{1,2}(?:st|nd|rd|th)")
# "for a week from today", "from tuesday": that day a week on, not a week long
_FROM = (rf"\b(?:(?:starting|beginning)\s+(?:on\s+)?(?P<day>{_DATE}|(?:next\s+)?(?:{_DAY})|(?:day after )?tomorrow|today)"
         rf"|from\s+(?P<date>{_DATE}))\b")
#: "for 5 days starting january 11", either way round
_LASTING = (re.compile(rf"{_FOR}\s+{_FROM}"), re.compile(rf"{_FROM}\s+{_FOR}\b"))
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
    if not found:
        found = [Joined(m[1], m[3], m[2], False, False, m.start(), m.end()) for m in _BARE.finditer(low)]
    return [j for j in found if j.word != "and" or (asked and j.between)]


def ahead(text: str, today: dt.date, asked: bool = False) -> Days | None:
    """The days a COMMAND covers, first to last, and where it says so. "until"
    leaves out the day it names, as it does for a series; "to" and "through"
    keep it. None for one day and for more than `MOST` days."""
    from assistant.engine.decompose_validate.resolve import resolve_date
    low = text.lower()
    found = pairs(low, asked)
    if not found and (m := next(filter(None, (p.search(low) for p in _LASTING)), None)):
        n = (int(m["n"]) if m["n"].isdigit() else _HOW_MANY[m["n"]]) * (7 if m["unit"] == "week" else 1)
        day = resolve_date(m["day"] or m["date"], today)
        if not day or not 1 < n <= MOST:
            return None
        first = dt.date.fromisoformat(day)
        return Days(first, first + dt.timedelta(days=n - 1), m.start(), m.end())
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


def _a_list(of: str) -> str:
    return rf"{of}(?:\s*,\s*(?:on\s+)?{of})*\s*,?\s+and\s+(?:on\s+)?{of}\b"


#: "the 1st and 15th", "january 5th and 12th": the month is the first one's
_NTH = r"\d{1,2}(?:st|nd|rd|th)"
_NAMED = rf"(?:(?:(?:this|next)\s+)?(?:{_DAY})|today|tomorrow)"
#: "monday, wednesday and friday": days in a list, not a stretch of them and not a
#: repeat. All names or all dates: "friday, april 21st" is one day said twice.
_LISTED = re.compile(rf"(?<!\bbetween )(?<!\bnot )\b(?:{_a_list(_NAMED)}|{_a_list(f'(?:{_DATE})')}|(?:{_DATE})(?:,\s*{_NTH})*\s*,?\s+and\s+{_NTH}\b(?!\s+(?:of\s+)?(?:{_MONTH})))(?!\s+(?:to|until|through)\b)")


def listed(text: str) -> list[str]:
    """Each day of the one list of days in a command, as said; [] when there is none."""
    found = _LISTED.findall(low := text.lower())
    if len(found) != 1 or re.search(r"\b(?:every|each|weekly|or)\b", low):
        return []
    days = re.findall(rf"{_NAMED}|{_DATE}|{_NTH}", found[0])
    # one month for them all, said first or last: "the 3rd and 10th of february"
    month = next((m[0] for d in (days[0], days[-1]) if (m := re.search(_MONTH, d))), "the")
    days = [f"{month} {d.removeprefix('the ')}" if re.fullmatch(rf"(?:the )?{_NTH}", d) else d for d in days]
    return days if len({d.split()[-1] if d.startswith(("this ", "next ")) else d for d in days}) == len(days) else []


def without_last_day(title: str) -> str:
    """A title less the end of the list of days left on it: "pay rent and the 15th"."""
    return re.sub(rf"(?:\s*,)?\s+and\s+(?:on\s+)?(?:{_NAMED}|{_DATE}|{_NTH})\s*$", "", title, flags=re.I)


_CLOCK = r"(?:\s+(?:at\s+)?\d{1,2}(?::\d\d)?\s*(?:[ap]\.?m\b\.?)?)?(?:\s+(?:morning|afternoon|evening|night))?"
_OWN_DAY = re.compile(rf"\b(?:{_NAMED}|{_DATE}){_CLOCK}\s*,?\s+and\s+(?!on\b|at\b|{_NAMED}|{_DATE})(?:[a-z'-]+\s+){{1,4}}?(?:{_NAMED}|{_DATE})\b")


def each_its_own_day(text: str) -> bool:
    """"gym on monday and yoga on wednesday": two things, a day each."""
    return bool(_OWN_DAY.search(text.lower()))


def weekend(today: dt.date) -> tuple[dt.date, dt.date]:
    """The one going on or the next to come: Friday and Saturday, and on a Saturday what is left of it."""
    if today.weekday() == 5:
        return today, today
    friday = today + dt.timedelta(days=(4 - today.weekday()) % 7)
    return friday, friday + dt.timedelta(days=1)


_WEEK_OF = re.compile(rf"\bweek\s+of\s+(?:the\s+)?({_DATE}|\d{{1,2}}(?:st|nd|rd|th))\b")
_WHICH_WEEK = re.compile(rf"\b(first|second|third|fourth|last)\s+(week|weekend)\s+(?:of|in)\s+({_MONTH}|(?:this|next|the)\s+month)\b")
_A_MONTH = re.compile(rf"\b(?:in|for|during|throughout)\s+(?:all\s+of\s+)?({_MONTH})\b(?!\s+(?:the\s+)?\d)")


def _in_a_month(low: str, today: dt.date) -> tuple[dt.date, dt.date] | None:
    """"The week of january 10", "the last week of january", "in january": all three were
    answered with this week, or not at all (2026-12-26)."""
    if m := _WEEK_OF.search(low):
        from assistant.actions.calendar.action import _week_start
        from assistant.config import load_config
        from assistant.engine.decompose_validate.resolve import resolve_date
        if not (day := resolve_date(m[1] if re.search(_MONTH, m[1]) else f"the {m[1].removeprefix('the ')}", today)):
            return None
        first = _week_start(dt.date.fromisoformat(day), load_config())
        return first, first + dt.timedelta(days=6)
    if not (m := _WHICH_WEEK.search(low) or _A_MONTH.search(low)):
        return None
    name = m.groups()[-1]
    if month := MONTH_INDEX.get(name):
        year = today.year + (month < today.month)
        if re.search(r"\b(?:did|was|were)\b", low):
            year = today.year - (month > today.month)
        first = dt.date(year, month, 1)
    else:
        first = today.replace(day=1)
        if name.startswith("next"):
            first = (first + dt.timedelta(days=32)).replace(day=1)
    last = (first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    if m.re is _A_MONTH:
        return first, last
    n = ("first", "second", "third", "fourth", "last").index(m[1])
    if m[2] == "weekend":
        friday = first + dt.timedelta(days=(4 - first.weekday()) % 7 + 7 * n) if n < 4 else last - dt.timedelta(days=(last.weekday() - 5) % 7 + 1)
        return friday, friday + dt.timedelta(days=1)
    return (last - dt.timedelta(days=6), last) if n == 4 else (first + dt.timedelta(days=7 * n), first + dt.timedelta(days=7 * n + 6))


def asked(text: str, today: dt.date) -> dict:
    """The days a schedule QUESTION covers when they are more than one, as the
    intent's own fields; {} for a single day, which is read like any other date."""
    if days := ahead(text, today, asked=True):
        return {"scope": "today", "date": days.first.isoformat(), "last": days.last.isoformat()}
    low = text.lower()
    if got := _in_a_month(low, today):
        return {"scope": "today", "date": got[0].isoformat(), "last": got[1].isoformat()}
    if len(named := listed(low)) > 1:                   # "what's on saturday and sunday"
        from assistant.engine.decompose_validate.resolve import resolve_date
        days = sorted(filter(None, (resolve_date(d, today) for d in named)))
        if len(days) == len(named):
            return {"scope": "today", "date": days[0], "last": days[-1]}
    if A_DAY.search(low):                               # "on tuesday next week" is that one day
        return {}
    if re.search(r"\b(?:this|the)\s+weekend\b", low):
        first, last = weekend(today)
        return {"scope": "today", "date": first.isoformat(), "last": last.isoformat() if last > first else None}
    if re.search(r"\bnext\s+weekend\b", low):          # the one in the next calendar week, as "next friday" is
        first = today + dt.timedelta(days=11 - today.weekday())
        return {"scope": "today", "date": first.isoformat(), "last": (first + dt.timedelta(days=1)).isoformat()}
    if m := re.search(r"\b(?:last|previous)\s+(weekend|week|month)\b", low):     # was answered with this week
        from assistant.actions.calendar.action import _week_start
        from assistant.config import load_config
        first = _week_start(today, load_config()) - dt.timedelta(days=7)
        last = first + dt.timedelta(days=6)
        if m[1] == "weekend":
            first = today - dt.timedelta(days=(today.weekday() - 4) % 7 or 7) if today.weekday() != 5 else today - dt.timedelta(days=8)
            last = first + dt.timedelta(days=1)
        elif m[1] == "month":
            last = today.replace(day=1) - dt.timedelta(days=1)
            first = last.replace(day=1)
        return {"scope": "today", "date": first.isoformat(), "last": last.isoformat()}
    m = re.search(r"\b(this|next)\s+(week|month)\b", low)
    return {"scope": m[0] if m[0] != "this week" else "week", "date": None} if m else {}


_PART = re.compile(r"\b(?:(?:on|in|for|from|during)\s+)?(?:the\s+)?(?P<which>this|next)\s+(?P<unit>week|weekend|month)(?:['\u2019]s)?\b", re.I)


def part(text: str, today: dt.date, moves: bool) -> tuple[dt.date, dt.date, str] | None:
    """(first day, last day, the words) of the days a cancel or a move is looking IN:
    "cancel yoga next week", "move yoga this week to 8pm". None when a day is named,
    and when it is where the thing goes ("move yoga to next week", "push it next week")."""
    m = _PART.search(text)
    if not m or A_DAY.search((text[:m.end()] if moves else text).lower()) or re.search(r"\b(?:to|till?|until|by|before|after|through)\s*$", text[:m.start()], re.I):
        return None
    if not re.match(r"\s+(?:to|by|an?|half|\d+|two|three|earlier|later|back|forward|longer|shorter)\b" if moves
                    else r"[\s,.!?]*(?:please|ok|okay|thanks)?[\s.!?]*$", text[m.end():], re.I):
        return None
    which, unit = m["which"].lower(), m["unit"].lower()
    if unit == "month":
        first = today.replace(day=1) if which == "this" else (today.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        last = (first + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    elif unit == "weekend":
        got = asked(f"{which} weekend", today)
        first, last = dt.date.fromisoformat(got["date"]), dt.date.fromisoformat(got["last"] or got["date"])
    else:
        from assistant.actions.calendar.action import _week_start
        from assistant.config import load_config
        first = _week_start(today, load_config()) + dt.timedelta(days=7 * (which == "next"))
        last = first + dt.timedelta(days=6)
    return max(first, today), last, m[0]
