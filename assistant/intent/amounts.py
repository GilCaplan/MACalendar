"""Amounts of time in a command, read in one place: how far from now ("in 20
minutes"), how long ("for half an hour"), and how much a change moves or
stretches an event ("an hour later", "15 minutes shorter").

An amount is not a clock. Read as one, "in 20 minutes" was booked at 00:20,
"for 90 minutes" lasted an hour, and "one hour later" moved an event to today
(the 2026-12-25 device test).
"""
from __future__ import annotations

import datetime as _dt
import re

_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30,
          "thirty five": 35, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
          "a couple of": 2, "couple of": 2}
_N = r"(?:\d+(?:\.\d+)?|" + "|".join(w.replace(" ", r"[\s-]") for w in sorted(_WORDS, key=len, reverse=True)) + ")"
_HOUR, _MIN = r"(?:hours?|hrs?|h)", r"(?:minutes?|mins?|min|m)"
#: how far a change can move something, beside hours and minutes
_DAYS = rf"{_N}[\s-]?(?:days?|weeks?)(?![\w'\u2019])"
#: minutes before or after an hour, in words: "ten past six", "at twenty to seven"
MINUTES_SAID = r"twenty[\s-]+five|twenty|(?<!twenty )(?<!twenty-)five|ten"
#: "at ten to six" is 5:50; "work ten to six" is the hours between
AT_THE_CLOCK = r"(?:(?<=\bat )|(?<=\bby )|(?<=around )|(?<=about )|(?<=before )|(?<=until ))"
HOUR_SAID = r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|1[0-2]|[1-9]"
AMOUNT = (rf"(?:half\s+(?:an?\s+)?hour|(?:an?\s+|three\s+)?quarters?\s+of\s+an\s+hour"
           rf"|{_N}\s+and\s+a\s+(?:half|quarter)\s+{_HOUR}"
           rf"|{_N}[\s-]?{_HOUR}(?:\s+and\s+a\s+(?:half|quarter)|(?:\s+and)?\s+{_N}\s?{_MIN})?"
           rf"|{_N}[\s-]?{_MIN})(?![\w'\u2019])")


def minutes(said: str) -> int | None:
    """"an hour and a half" -> 90."""
    t = re.sub(r"[\s-]+", " ", (said or "").lower()).strip()
    if re.fullmatch(r"half (?:an? )?hour", t):
        return 30
    if "quarter" in t and t.endswith("of an hour"):
        return 45 if t.startswith("three") else 15
    if whole := re.fullmatch(rf"({_N}) ?(day|week)s?", t):
        n = float(whole[1]) if whole[1][0].isdigit() else _WORDS[whole[1]]
        return round(n * (1440 if whole[2] == "day" else 10080))
    total = 0.0
    for n, unit in re.findall(rf"({_N})(?: and a (?:half|quarter))? ?({_HOUR}|{_MIN})(?![a-z])", t):
        total += (float(n) if n[0].isdigit() else _WORDS[n]) * (60 if unit[0] == "h" else 1)
    if "and a half" in t:
        total += 30
    elif "and a quarter" in t:
        total += 15
    return round(total) or None


def _find(pattern: str, text: str):
    return re.search(pattern.replace("AMOUNT", f"(?P<n>{AMOUNT})"), text or "", re.I)


def from_now(text: str) -> tuple[int, int, int] | None:
    """(minutes, start, end) of "in 20 minutes", "an hour from now"."""
    m = (_find(r"\bin\s+(?:about\s+|around\s+)?AMOUNT(?:\s+time\b|\s+from\s+now\b)?", text)
         or _find(r"\bAMOUNT\s+from\s+now\b", text))
    return (minutes(m["n"]), m.start(), m.end()) if m and minutes(m["n"]) else None


def length(text: str) -> tuple[int, int, int] | None:
    """(minutes, start, end) of how long the thing said lasts: "for 90 minutes",
    "two hours long", "block two hours for", "a 45 minute call", ", 75 minutes"."""
    for pattern in (r"\b(?:for|lasting)\s+(?:about\s+|around\s+)?AMOUNT(?!\s+(?:before|after|ahead|prior|from|early|late))",
                    r"\bAMOUNT\s+long\b", r"(?<=\bblock\s)AMOUNT(?=\s+(?:for|to|of)\b)",
                    r"(?<=\bblock\soff\s)AMOUNT(?=\s+(?:for|to|of)\b)", r"(?<=\ba\s)AMOUNT(?=\s+[a-z])", r",\s*AMOUNT\s*[.!]?$"):
        m = _find(pattern, text)
        if m and minutes(m["n"]):
            return minutes(m["n"]), m.start(), m.end()
    return None


_MOVES = r"(?:move|push|shift|bring|pull|bump|delay|postpone|reschedule|put)"
#: "make A meeting 30 minutes long" asks for a new one
_TARGET = r"(?P<target>(?!(?:an?|new|another)\b)\S.*?)(?<!\bfor)(?<!\bin)"      # "postpone it to in two days" names the day
_TO = r"\s+TARGET\s+(?:down\s+)?to\s+(?:be\s+|last\s+)?AMOUNT(?:\s+long)?\s*[.!?]?$"
#: (what it says, which field, the sign), the first that fits. "Forward" with
#: move or push means later to some and earlier to others, so it is not read.
def _pattern(p: str, moves: bool = False) -> re.Pattern:
    amount = f"{AMOUNT}|{_DAYS}" if moves else AMOUNT
    return re.compile(p.replace("AMOUNT", f"(?P<n>{amount})").replace("TARGET", _TARGET), re.I)


_CHANGES = tuple((_pattern(p, field == "shift_minutes"), field, sign) for p, field, sign in (
    (rf"\b{_MOVES}\s+TARGET\s+(?:by\s+)?AMOUNT\s+(?:later|back)\b", "shift_minutes", 1),
    (rf"\b{_MOVES}\s+TARGET\s+(?:by\s+)?AMOUNT\s+(?:earlier|sooner)\b", "shift_minutes", -1),
    (rf"\b{_MOVES}\s+TARGET\s+(?:back|later)\s+(?:by\s+)?AMOUNT\s*[.!?]?$", "shift_minutes", 1),
    (rf"\b{_MOVES}\s+TARGET\s+(?:earlier|up)\s+(?:by\s+)?AMOUNT\s*[.!?]?$", "shift_minutes", -1),
    (r"\b(?:bring|pull)\s+TARGET\s+forward\s+(?:by\s+)?AMOUNT\s*[.!?]?$", "shift_minutes", -1),
    (r"\b(?:delay|postpone)\s+TARGET\s+(?:by\s+|for\s+)?AMOUNT\s*[.!?]?$", "shift_minutes", 1),
    (r"\b(?:push|move|shift)\s+back\s+TARGET\s+(?:by\s+)?AMOUNT\s*[.!?]?$", "shift_minutes", 1),
    (r"\b(?:bring|pull|move)\s+(?:forward|up)\s+TARGET\s+(?:by\s+)?AMOUNT\s*[.!?]?$", "shift_minutes", -1),
    (r"\bpush\s+TARGET\s+by\s+AMOUNT\s*[.!?]?$", "shift_minutes", 1),
    (r"\b(?:make|have)\s+TARGET\s+(?:start\s+)?AMOUNT\s+later\b", "shift_minutes", 1),
    (r"\b(?:make|have)\s+TARGET\s+(?:start\s+)?AMOUNT\s+earlier\b", "shift_minutes", -1),
    (r"^\s*(?:please\s+)?(?:start|begin)\s+TARGET\s+AMOUNT\s+later\b", "shift_minutes", 1),
    (r"^\s*(?:please\s+)?(?:start|begin)\s+TARGET\s+AMOUNT\s+(?:early|earlier|sooner)\b", "shift_minutes", -1),
    (r"^\s*(?:please\s+)?(?:end|finish)\s+TARGET\s+AMOUNT\s+later\b", "stretch_minutes", 1),
    (r"^\s*(?:please\s+)?(?:end|finish)\s+TARGET\s+AMOUNT\s+(?:early|earlier|sooner)\b", "stretch_minutes", -1),
    (r"\b(?:make|keep)\s+TARGET\s+AMOUNT\s+longer\b", "stretch_minutes", 1),
    (r"\b(?:make|keep)\s+TARGET\s+AMOUNT\s+shorter\b", "stretch_minutes", -1),
    (r"\b(?:make|set)\s+TARGET\s+(?:last\s+|be\s+)?AMOUNT(?:\s+long|\s+in\s+length|\s*[.!?]?$)", "length_minutes", 1),
    (r"\b(?:extend|lengthen|stretch|prolong|shorten|trim|cut|change)" + _TO, "length_minutes", 1),
    (r"\b(?:extend|lengthen|stretch|prolong)\s+TARGET\s+(?:by\s+|for\s+)?(?:another\s+|an\s+extra\s+)?AMOUNT\s*(?:more|longer)?\s*[.!?]?$", "stretch_minutes", 1),
    (r"\b(?:shorten|trim|cut)\s+TARGET\s+(?:by|for)\s+AMOUNT\s*[.!?]?$", "stretch_minutes", -1)))


def change(text: str, verbs=frozenset()) -> tuple[str, str, int, tuple[int, int]] | None:
    """(what is changed, the field, the minutes, where the words after its name
    are): "push the dentist back an hour" -> ("the dentist", "shift_minutes", 60, ...). `verbs` are the person's own words for a new length."""
    own = "|".join(map(re.escape, sorted(verbs)))
    for pattern, field, sign in (*_CHANGES, *(((_pattern(rf"\b(?:{own}){_TO}"), "length_minutes", 1),) if own else ())):
        m = pattern.search(text or "")
        if m and minutes(m["n"]):
            return m["target"], field, sign * minutes(m["n"]), (m.end("target"), m.end())
    return None


def changed(start: str, end: str, day: str, shift: int = 0, stretch: int = 0, long: int = 0) -> dict | str:
    """What a change by an amount does to an event: the new values, or why it cannot be done."""
    if shift % 1440 == 0 and not (stretch or long):          # whole days: the hours stay, all day too
        return {"date": (_dt.date.fromisoformat(day) + _dt.timedelta(days=shift // 1440)).isoformat()}
    if start[:5] == "00:00" and (end or "")[:5] == "23:59":
        return "it is an all-day event"
    at = _dt.datetime.fromisoformat(f"{day}T{start[:5]}")
    ends = _dt.datetime.fromisoformat(f"{day}T{(end or start)[:5]}")
    ends += _dt.timedelta(days=ends < at)
    to = at + _dt.timedelta(minutes=shift)
    until = to + (_dt.timedelta(minutes=long) if long else ends - at + _dt.timedelta(minutes=stretch))
    if until <= to:
        return "it would have no length left"
    if not shift and until.date() > to.date() and ends.date() == at.date():
        return "it would run past midnight"
    return {"date": to.date().isoformat(), "start_time": f"{to:%H:%M}", "end_time": f"{until:%H:%M}"}
