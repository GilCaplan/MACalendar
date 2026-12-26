"""Resolvers: an item's spoken time -> concrete values. Pure, and per ITEM.

    resolve(item.time, anchor, said) -> {date, start_time, end_time,
                                         recurrence, recur_days, rounded}

WHY EVERY FUNCTION HERE TAKES ONE ITEM'S OWN TIME
-------------------------------------------------
The stage this replaces read the WHOLE transcript, produced a flat list of
dates, and pinned them to events by index (`ev_idx`, `n_events`,
`orig_event_dates`). That is the bug class: `relative_dates` returns two dates
for three events on "add gym on tuesday … and add yoga on tuesday … and add my
conference on the 20th of November", because the bare-ordinal branch correctly
refuses to claim a month-named ordinal — and the conference lands in September.
It also caused `a987aba`.

Segmentation already decided which words belong to which item. So a resolver
takes ONE item's time and nothing else, there is no list to index into, and
"which event does this date belong to" is never asked. That is the fix; the
rest of this module is just doing the arithmetic carefully.

RELATIONSHIP TO THE GOLD
------------------------
`datasets/normalization.py` is a CLOSED LOOKUP TABLE — every filler, written out
by hand. This is a GENERAL PARSER over arbitrary strings. They are deliberately
different implementations of the same conventions, which is what lets the board
catch a bug here. Copying the table would make gold and code move together and
the board would measure nothing.
"""
from __future__ import annotations

import datetime as dt
import re

from assistant.common.wordlists import MONTH_ABBR_INDEX as _MONTHS
from assistant.common.wordlists import WEEKDAY_INDEX as _WD
from assistant.common.wordlists import WEEKDAYS

#: ABBREVIATIONS are in _MONTHS too ("Oct 6", "sept 14"): without them an
#: ordinary written date resolved to nothing and left an `until` bound unapplied.
_NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4,
           "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
           "a couple of": 2, "a dozen": 12, "half a dozen": 6, "twelve": 12,
           # Stopped at twelve, so "fifteen minutes before" produced nothing at
           # all -- a lead time is the one place numbers past twelve are common.
           "eleven": 11, "thirteen": 13, "fourteen": 14, "fifteen": 15,
           "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45,
           "fifty": 50, "sixty": 60, "ninety": 90}

#: Words that make a bare 7 or 8 o'clock mean the evening. Same list the
#: convention is stated with; see `_bare_hour`.
_EVENING = re.compile(r"\b(tonight|this evening|evening|dinner|supper|drinks|maariv|arvit|mincha|pm)(?!\w)", re.I)
#: What says a bare 7 or 8 is the MORNING, now that PM is the default there.
#: `(?!\w)` and not `\b` after the dotted forms: a word boundary needs a word
#: character on one side, and after the final "." of "a.m." at the end of the
#: sentence there is none — so "\ba\.m\.\b" matched "a.m. tomorrow" and missed
#: "at 8 a.m." full stop. Found on the real-usage board, 2026-09-22 ("for 5
#: p.m." lost its clock); the same `\b` sat on every meridiem pattern here.
#: Shacharit is the morning prayer; mincha and maariv are afternoon and evening.
_MORNING = re.compile(r"\b(morning|breakfast|sunrise|dawn|shacharit|shachris|wak(?:e|ing)|am|a\.m\.)(?!\w)", re.I)
#: "8 o'clock" reads AM on both tracks and the corpus gold agrees, so the
#: PM default deliberately does not reach it.
_OCLOCK = re.compile(r"\bo'?clock\b", re.I)


# ---------------------------------------------------------------------------
# DATE
# ---------------------------------------------------------------------------

def _end_of(year: int, month: int) -> dt.date:
    """The last day of a month."""
    nxt = dt.date(year + month // 12, month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def _coming(anchor: dt.date, name: str) -> dt.date:
    """The soonest `name`, today counting as today."""
    return anchor + dt.timedelta(days=(_WD[name] - anchor.weekday()) % 7)


def week_on_if_gone(said: str, date, start, now: dt.datetime) -> str | None:
    """"friday at 3pm", said on a Friday evening, is next Friday: a weekday that
    names today, with an hour already gone. "this friday" and "today" stay."""
    name = WEEKDAYS[now.weekday()]
    if (str(date or "") != now.date().isoformat() or not start or str(start)[:5] >= f"{now:%H:%M}"
            or not re.search(rf"(?<!this )\b{name}\b", said.lower())
            or re.search(r"\b(?:today|tonight|now)\b", said.lower())):
        return None
    return (now.date() + dt.timedelta(days=7)).isoformat()


def _next_calendar_week(anchor: dt.date, name: str) -> dt.date:
    """"next tuesday" = that weekday in the NEXT calendar week, which on some
    anchors is the same day "this tuesday" would give. Both readings agreeing
    is not a bug — it is what the words mean on a Sunday."""
    return anchor + dt.timedelta(days=(7 - anchor.weekday()) + _WD[name])


def _roll_to_day(anchor: dt.date, day: int, month: int | None = None) -> dt.date | None:
    """The soonest future date with this day-of-month (and month, if named).

    A named MONTH is honoured exactly — "the 20th of November" is November,
    even when that is next year. Only a BARE ordinal rolls month by month,
    which is the distinction the old code's guard was protecting and the
    reason it returned fewer dates than events.
    """
    if month is not None:
        for year in (anchor.year, anchor.year + 1):
            try:
                cand = dt.date(year, month, day)
            except ValueError:
                continue
            if cand >= anchor:
                return cand
        return None
    cur = anchor
    for _ in range(13):
        try:
            cand = cur.replace(day=day)
        except ValueError:
            cand = None
        if cand and cand >= anchor:
            return cand
        cur = (cur.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    return None


_NTH = {w: n for n, words in enumerate(("first 1st", "second 2nd", "third 3rd", "fourth 4th", "last"))
        for w in words.split()}
_NTH_WEEKDAY = re.compile(
    rf"\b(?:the\s+)?({'|'.join(_NTH)})\s+({'|'.join(WEEKDAYS)})\s+(?:of|in)\s+"
    rf"(?:(?:the|this|(next))\s+month|((?:every|each)\s+month)|({'|'.join(sorted(_MONTHS, key=len, reverse=True))}))\b", re.I)


def nth_weekday(said: str, anchor: dt.date) -> tuple[dt.date, int, int] | None:
    """The soonest "first monday of the month" / "last friday of january" still
    to come, and where it was said. The first Monday of a December already past
    was booked a YEAR on, on a Tuesday (2026-12-26)."""
    m = _NTH_WEEKDAY.search(said or "")
    if not m:
        return None
    month = _MONTHS.get((m.group(5) or "").lower())
    nth = _NTH[m.group(1).lower()]
    first = anchor.replace(day=1)
    if m.group(3):
        first = (first + dt.timedelta(days=32)).replace(day=1)
    for _ in range(13):
        days = [d for i in range(31) if (d := first + dt.timedelta(days=i)).month == first.month
                and d.weekday() == _WD[m.group(2).lower()]]
        if month in (None, first.month) and days[-1 if nth == 4 else nth] >= anchor:
            return days[-1 if nth == 4 else nth], m.start(), m.start(4) if m.group(4) else m.end()
        first = (first + dt.timedelta(days=32)).replace(day=1)
    return None


def resolve_date(said: str, anchor: dt.date) -> str | None:
    """One item's time words -> an ISO date, or None if they name no day.

    Ordered most specific first. A month-named ordinal must be tried before the
    bare one, or "the 20th of November" is read as "the 20th" and the month is
    lost — which is exactly the live bug.
    """
    t = (said or "").lower()
    if not t.strip():
        return None

    # A DAY NAMED INSTEAD OF DATED — "12 Adar", "erev Pesach", "Rosh Chodesh
    # Kislev", "Dana's birthday" (assistant/named_days.py). First, because the
    # month branch below reads "adar 12" as nothing and the bare ordinal reads
    # "12 adar" as the 12th of THIS month. ``whole``: these are an item's time
    # words already, so no "on" is needed to make a holiday a date.
    from assistant import named_days as _named_days
    named = _named_days.find(said, anchor, whole=True)
    if named is not None:
        return named.date.isoformat()

    if nth := nth_weekday(t, anchor):
        return nth[0].isoformat()

    # "the 20th of November" / "November the 20th" / "November 20" / "13 January",
    # each tried in turn until one names a real month (2026-12-03: "13 January
    # 2027" matched nothing, and a month-day pattern that hit a non-month word
    # used to end the search). A YEAR said right after the day is honoured:
    # "January 13, 2028" was rolled to the soonest January 13 instead.
    # A number between a day and a clock is neither's month-day: "5 january
    # 15:20" is the 5th, and was booked on the 15th (2026-12-26).
    for pat in (r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)?\s+of\s+([a-z]+)",
                r"(?<!at )(?<!to )\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?=\s+\d)",
                r"\b([a-z]+)\s+the\s+(\d{1,2})(?:st|nd|rd|th)?\b",
                r"\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!:\d|\s?[ap]m\b)",
                r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]+)\b"):
        for m in re.finditer(pat, t):
            a, b = m.group(1), m.group(2)
            day, month = (int(a), _MONTHS.get(b)) if a.isdigit() else (
                int(b) if b.isdigit() else None, _MONTHS.get(a))
            if not (month and day):
                continue
            y = re.match(r"\s*,?\s*(\d{4})\b", t[m.end():])
            if y and 1900 < int(y.group(1)) < 2200:
                try:
                    return dt.date(int(y.group(1)), month, day).isoformat()
                except ValueError:
                    return None              # "February 30, 2027" is no day: never a guess
            got = _roll_to_day(anchor, day, month)
            if got:
                return got.isoformat()

    # THE END OF A MONTH names a DAY -- CLAUDE.md's ruling that "the end of
    # September" is the final date rather than a boundary past it. Placed before
    # the offset branch so "the end of the month" is not read as an "N months"
    # offset.
    # "this" and "next" too (2026-09-25): "the end of next month" read "next"
    # as the word, matched nothing, and returned no date at all.
    m = re.search(r"\bend of (?:the )?(?:(this|next) )?(\w+)\b", t)
    if m:
        word = m.group(2)
        if word == "month":
            if m.group(1) == "next":
                y, mo = (anchor.year + 1, 1) if anchor.month == 12 else (anchor.year, anchor.month + 1)
                return _end_of(y, mo).isoformat()
            return _end_of(anchor.year, anchor.month).isoformat()
        if word == "year":
            return dt.date(anchor.year, 12, 31).isoformat()
        if word in _MONTHS:
            for year in (anchor.year, anchor.year + 1):
                cand = _end_of(year, _MONTHS[word])
                if cand >= anchor:
                    return cand.isoformat()

    if re.search(r"\bchristmas eve\b", t):
        year = anchor.year + ((anchor.month, anchor.day) > (12, 24))
        return dt.date(year, 12, 24).isoformat()
    if re.search(r"\bnew year'?s day\b", t):
        year = anchor.year + ((anchor.month, anchor.day) > (1, 1))
        return dt.date(year, 1, 1).isoformat()

    if re.search(r"\bday after tomorrow\b", t):
        return (anchor + dt.timedelta(days=2)).isoformat()

    # OFFSETS BEFORE BARE WORDS. "a week from today" contains "today", and a
    # bare-today branch placed first swallowed it and returned the anchor —
    # every "a week from today" resolved to today. The longer phrase wins.
    # "in three weeks", "two weeks from now", "a week from today"
    # NOT followed by "before" -- "the 21st a day before" is a LEAD TIME on the
    # 21st, not "in a day". Read as an offset it produced tomorrow and threw
    # away the 21st entirely.
    # The lookahead sits DIRECTLY on the unit. Placed after the optional
    # `\s*` it never fired, because that had already eaten the space and the
    # lookahead saw "before" with no whitespace in front of it.
    # NOT a cadence's own unit. "once a week at 7am" contains "a week", and
    # reading it as the offset "in a week" moved the series' first instance seven
    # days out -- so a weekly series silently skipped its first week. The
    # frequency words are what distinguish "a week from now" from "once a week".
    # A CADENCE'S OWN UNIT is not an offset, in either shape it comes in:
    # "once a week" / "twice a week", and "every three weeks" -- the latter put a
    # series' first instance three weeks out and skipped the first two.
    cadence_unit = re.search(r"\b(?:once|twice|thrice|\d+\s+times)\s+a\s+"
                             r"(?:day|week|month)\b"
                             r"|\b(?:every|each)\s+\w+\s+(?:day|week|month)s\b", t)
    m = None if cadence_unit else re.search(
        # The lookahead needs every LEAD-TIME word, not just "before" -- once
        # "prior", "ahead" and "in advance" started resolving as lead times,
        # "two days prior" was still being read here as an offset first, which
        # moved the date two days and lost the reminder.
        r"\b(?:in\s+)?(\w+)\s+(day|week|month)s?\b"
        r"(?!\s+(?:before|ahead|prior|in advance))\s*"
        r"(?:from\s+(?:now|today))?", t)
    if m and (m.group(1).isdigit() or m.group(1) in _NUMBER):
        n = int(m.group(1)) if m.group(1).isdigit() else _NUMBER[m.group(1)]
        unit = m.group(2)
        if unit == "day":
            return (anchor + dt.timedelta(days=n)).isoformat()
        if unit == "week":
            return (anchor + dt.timedelta(weeks=n)).isoformat()
        month0 = anchor.month - 1 + n
        year, month = anchor.year + month0 // 12, month0 % 12 + 1
        day = min(anchor.day, [31, 29 if year % 4 == 0 else 28, 31, 30, 31, 30,
                               31, 31, 30, 31, 30, 31][month - 1])
        return dt.date(year, month, day).isoformat()

    if re.search(r"\btomorrow\b", t):
        return (anchor + dt.timedelta(days=1)).isoformat()
    if re.search(r"\b(today|tonight|this (?:morning|afternoon|evening))\b", t):
        return anchor.isoformat()

    for name in WEEKDAYS:
        if re.search(rf"\b{name}\b", t):
            if re.search(rf"\bnext\s+{name}\b|\bnext\s+week\b", t):       # "tuesday next week" too
                return _next_calendar_week(anchor, name).isoformat()
            return _coming(anchor, name).isoformat()

    if re.search(r"\bchristmas\b", t):
        year = anchor.year + (1 if (anchor.month, anchor.day) > (12, 25) else 0)
        return dt.date(year, 12, 25).isoformat()
    if re.search(r"\bnew year'?s eve\b", t):
        year = anchor.year + (1 if (anchor.month, anchor.day) > (12, 31) else 0)
        return dt.date(year, 12, 31).isoformat()

    m = re.search(r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)\b", t)
    if m:
        got = _roll_to_day(anchor, int(m.group(1)))
        if got:
            return got.isoformat()
    return None


# ---------------------------------------------------------------------------
# CLOCK
# ---------------------------------------------------------------------------

_WORD_CLOCK = {"noon": (12, 0), "midday": (12, 0), "midnight": (0, 0)}

#: Coarse parts of the day, which imply a WINDOW rather than an instant.
#: "late afternoon" is 5-7pm (Gil, 2026-09-08). Only settled ones are here —
#: "early evening" and "around lunchtime" have no ruling yet, so they resolve
#: to nothing rather than to a number nobody chose.
#: "tonight" is listed in its own right, and as the EVENING window rather than
#: the night one -- which is also what the gold's date hint says. Without it the
#: substring match below found "night" inside it and answered 21:00.
PART_OF_DAY = {"tonight": ("19:00", "22:00"),
               "late afternoon": ("17:00", "19:00"),
               "around lunchtime": ("12:00", "13:00"),
               "lunchtime": ("12:00", "13:00"),
               # the front door reads both as 8 o'clock; one answer on both ways in
               "first thing in the morning": ("08:00", "09:00"),
               "early morning": ("08:00", "09:00"),
               "morning": ("09:00", "12:00"),
               "afternoon": ("12:00", "17:00"),
               "evening": ("19:00", "22:00"),
               "night": ("21:00", "23:00")}
#: MINUTES SPOKEN AS WORDS, signed: positive is "past", negative is "to" and
#: borrows an hour. Only half and quarter existed, so "ten past six" and "twenty
#: to seven" resolved to nothing -- ordinary ways to say a time.
_MINUTE_WORD = {"half past": 30, "quarter past": 15, "quarter to": -15,
                "five past": 5, "ten past": 10, "twenty past": 20,
                "twenty five past": 25, "twenty-five past": 25,
                "five to": -5, "ten to": -10, "twenty to": -20,
                "twenty five to": -25, "twenty-five to": -25, "half": 30}

#: SPOKEN CLOCK TIMES. Whisper writes what was said, and "ten thirty" is said
#: far more often than "10:30" — every one of the resolver's 31 missing clock
#: times was this one form. Listed longest-first so "twenty five" is read before
#: "twenty" leaves the "five" behind as a stray word.
_SPOKEN_HOUR = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
                "twelve": 12}
_SPOKEN_MINUTE = {"o'clock": 0, "oclock": 0, "twenty five": 25, "twenty-five": 25,
                  "thirty five": 35, "thirty-five": 35, "forty five": 45,
                  "forty-five": 45, "fifty five": 55, "fifty-five": 55,
                  "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
                  "fifty": 50, "ten": 10, "five": 5}

#: The lookbehinds keep this out of a past/to phrase: in "quarter past seven
#: twenty minutes before" it matched "seven twenty" and returned 07:20 for a time
#: that is 07:15. The hour after "past"/"to" belongs to that phrase, not to a
#: bare spoken clock.
_SPOKEN_CLOCK = re.compile(
    r"(?<!past\s)(?<!to\s)\b(" + "|".join(_SPOKEN_HOUR) + r")\s+(" +
    "|".join(re.escape(m) for m in _SPOKEN_MINUTE) + r")\b")


def bare_hour_is_ambiguous(said: str) -> int | None:
    """The hour, when a command says a bare 7 or 8 and nothing settles which.

    Gil, 2026-09-20 (DEVQA Q28): *"Ask the speaker when it is genuinely 7 or
    8."* 1 to 6 is not genuinely ambiguous — "gym at 5" is not 5am and the
    convention has held all year — and "8 o'clock" reads AM on both tracks
    with the corpus agreeing. What is left is the bare "at 7" / "at 8" with no
    meridiem and nothing around it to say which half of the day: 86 of the
    7,200 corpus rows, 4 of the 3,000 real utterances.

    The caller asks the speaker when the client can render a prompt; when it
    cannot, `_bare_hour` answers PM and the reply says so.
    """
    t = said or ""
    if _MORNING.search(t) or _EVENING.search(t) or _OCLOCK.search(t):
        return None
    m = re.search(r"\bat\s+(7|8|seven|eight)\b(?!\s*[:.]?\d)"
                  r"(?!\s*(?:am|pm|a\.m\.|p\.m\.))", t, re.I)
    if not m:
        return None
    word = m.group(1).lower()
    return {"seven": 7, "eight": 8}.get(word, 0) or int(word)


def _bare_hour(h: int, minute: int, said: str) -> str | None:
    """THE BARE-HOUR CONVENTION: 1-8 is PM; a morning word is what says otherwise.

    A bare hour in calendar speech is far more often the afternoon — "gym at 5"
    is not 5am.

    7 AND 8 USED TO BE THE BOUNDARY and needed an evening word to go PM, which
    is how the two tracks came to disagree about the same sentence: "book team
    meeting tomorrow at 7" is 19:00 on the fast path and was 07:00 here, and
    the deep path's validate never sees the fast path's value to correct it
    (DEVQA Q28, found 2026-09-19). Gil ruled on 2026-09-20 that a genuine 7 or
    8 is ASKED about — `object_rules._rule_bare_hour_asks_first` does the asking when
    the client can render it — and this is the answer when nobody can be
    asked: the fast path's reading, so the two agree either way. A stated
    "o'clock" is left alone (it reads AM on both tracks and the corpus agrees),
    and a morning word still wins.
    """
    if h > 23 or minute > 59:
        return None                              # not a time on the clock (see resolve_clock)
    # A DAY WORD SAID WITH THE CLOCK DECIDES ITS HALF, at any bare hour (Q28's
    # day-word half, 2026-09-25). This read the morning word only for 7 and 8
    # and the evening word never, so "this morning at half past six" was
    # 18:30 and "this evening at 9:15" 09:15, while the front door read both
    # right. Found measuring the two readers before making this the only one
    # (DEVQA Q53). A 12 keeps its own reading.
    # Bounded to the hours each word can mean: a morning is 5-11 ("this
    # morning between 2 and 4" is not 2am); "tonight" / "this evening" / pm take
    # any bare hour; a MEAL word is weaker evidence and takes 5-9 ("dinner at
    # 9" is 21:00; "drinks at ten" and "birthday dinner at 11:45" stay as said).
    # Two strengths: a DAY word ("this morning", "tonight", am/pm) outranks a
    # MEAL word ("dinner reservation … at 6:45 in the morning" is 06:45).
    words = {w.group(1).lower() for w in re.finditer(
        r"\b(this evening|tonight|evening|night|pm|maariv|arvit|morning|sunrise|dawn|shacharit|shachris|am|a\.m\."
        r"|breakfast|wake|waking|dinner|supper|drinks)(?!\w)", said or "", re.I)}
    strong_m = bool(words & {"morning", "sunrise", "dawn", "shacharit", "shachris", "am", "a.m."})
    # "friday night at 10" is 22:00 (it was 10:00, 2026-12-25); at 1 or 2 it is left as said
    strong_e = bool(words & {"this evening", "tonight", "evening", "pm", "maariv", "arvit"} or ("night" in words and h >= 5))
    weak_m, weak_e = bool(words & {"breakfast", "wake", "waking"}), bool(words & {"dinner", "supper", "drinks"})
    if strong_m and not strong_e and 5 <= h <= 11:
        return f"{h:02d}:{minute:02d}"
    if strong_e and not strong_m and h < 12:
        return f"{h + 12:02d}:{minute:02d}"
    if not (strong_m or strong_e):
        if weak_m and not weak_e and 5 <= h <= 11:
            return f"{h:02d}:{minute:02d}"
        if weak_e and not weak_m and 5 <= h <= 9:
            return f"{h + 12:02d}:{minute:02d}"
    if h <= 6:
        return f"{h + 12:02d}:{minute:02d}"
    if 7 <= h <= 8 and not _MORNING.search(said or "") \
            and not _OCLOCK.search(said or ""):
        return f"{h + 12:02d}:{minute:02d}"
    return f"{h:02d}:{minute:02d}"


#: The compact clock forms (see `resolve_clock`). What may FOLLOW a bare one is
#: a whitelist — the end, punctuation, or a word that continues the time or the
#: command — because the same digits before a noun are a count.
_COMPACT_AP = re.compile(r"\b(\d{1,2}) ?(\d{2})\s*(am|pm|a\.m\.|p\.m\.)(?!\w)")   # 910am, "9 10 am" (Q42)
_COMPACT_BARE = re.compile(
    r"\b(?:at|for|from|until|till|by|around|about)\s+(\d{1,2})(\d{2})\b(?![:.]\d)"
    r"(?=\s*(?:$|[,.;!?]|(?:on|tomorrow|today|tonight|this|next|and|then|to|for|"
    r"with|in|at|the|execute|sharp|o'?clock|morning|afternoon|evening|night|"
    r"shacharit|shachris|mincha|maariv|arvit)\b))")

#: Anything that states a clock time explicitly. Used to decide whether a coarse
#: part of day still applies -- "unless stated otherwise" (Gil, 2026-09-08).
_EXPLICIT_CLOCK = re.compile(
    r"\d{1,2}\s*:\s*\d{2}"                       # 14:00, 6:45
    r"|\d{1,2}\s*(?:am|pm|a\.m\.|p\.m\.)"          # 7am, 5 pm
    r"|\d{3,4}\s*(?:am|pm|a\.m\.|p\.m\.)"          # 910am, 230pm (compact)
    r"|\b(?:at|for|from|until|till|by|around|about)\s+\d{3,4}\b(?![:.]\d|\s*min)"  # at 830, not "for 120 minutes"
    r"|\bat\s+\d{1,2}\b"                          # at 7
    r"|\b\d{1,2}\s*o'?clock\b"                    # 8 o'clock
    r"|\b(?:noon|midday|midnight)\b"
    r"|\b(?:half|quarter|five|ten|twenty|twenty[\s-]five)\s+(?:past|to)\b"
    r"|\bat\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b",
    re.I)


def part_of_day_words(said: str):
    """Every "tonight" / "morning" / "late afternoon" in the words, in order."""
    return re.finditer(r"\b(?:%s)\b" % "|".join(sorted(PART_OF_DAY, key=len, reverse=True)), said, re.I)


_MONTH_BEFORE = re.compile(rf"\b(?:{'|'.join(_MONTHS)})\s+$")


def _with_at(said: str) -> str:
    """"6 in the evening" -> "at 6 in the evening": an hour, not the evening's window."""
    return re.sub(r"(?<!at )(?<!to )(?<!past )(?<![\d:./-])(\d{1,2})(?=\s+(?:in the (?:morning|afternoon|evening)|at night)\b)",
                  lambda m: m[0] if _MONTH_BEFORE.search(said[:m.start()]) else f"at {m[1]}", said)


def window_for(said: str) -> tuple[str, str] | None:
    """The coarse window a phrase names, or None.

    Returns None when the sentence STATES a clock, because then the window is not
    what the speaker meant: "tomorrow morning at 9" is 09:00 exactly, not the
    whole 09:00-12:00 block, and its end must not be pinned to noon.

    Longest phrase first -- "late afternoon" contains "afternoon", and letting
    dict order decide put 12:00 where 17:00 belongs, five hours out.
    """
    t = _with_at((said or "").lower())
    if _EXPLICIT_CLOCK.search(t):
        return None
    # WORD BOUNDARIES, not `in`. A bare substring test found "night" inside
    # BOTH "tonight" (answering 21:00 for a phrase the gold calls evening) and
    # "fortnightly" (inventing a clock time on a cadence that names none). This
    # is the third substring bug of its kind in this module -- "pm" matched inside
    # "4pm" and "weekly" inside "biweekly" -- so the lesson is the general one:
    # a time vocabulary lives inside other English words.
    for phrase in sorted(PART_OF_DAY, key=len, reverse=True):
        if re.search(rf"\b{re.escape(phrase)}\b", t):
            return PART_OF_DAY[phrase]
    return None


def resolve_clock(said: str, context: str = "") -> str | None:
    """One item's time words -> "HH:MM", or None if they name no clock time."""
    t = _with_at((said or "").lower())
    ctx = f"{t} {context or ''}"

    for word, (h, mi) in _WORD_CLOCK.items():
        if re.search(rf"\b{word}\b", t):
            return f"{h:02d}:{mi:02d}"

    # SPOKEN BEFORE THE DIGIT BRANCHES, and the compound form before the bare
    # one, so "ten thirty" is not read as a bare ten with a loose "thirty".
    m = _SPOKEN_CLOCK.search(t)
    if m:
        return _bare_hour(_SPOKEN_HOUR[m.group(1)], _SPOKEN_MINUTE[m.group(2)], ctx)

    # A BARE worded hour needs an explicit "at". "one" and "five" are ordinary
    # words — "the one I just made", "five apples" — and reading either as a
    # clock would INVENT a time nobody said, which the board counts as harm.
    # NOT when a past/to phrase follows: "at ten past six" is 18:10, and this
    # branch read the "at ten" and returned 10:00 -- eight hours out, and it beat
    # the _MINUTE_WORD loop below purely by sitting above it.
    m = re.search(rf"\bat\s+({'|'.join(_SPOKEN_HOUR)})\b(?!\s+(?:past|to)\b)", t)
    if m:
        return _bare_hour(_SPOKEN_HOUR[m.group(1)], 0, ctx)

    for phrase, delta in sorted(_MINUTE_WORD.items(), key=lambda kv: -len(kv[0])):     # "twenty five past" before "five past"
        m = re.search(rf"\b{phrase}\s+(\w+)\b(?!\s*(?:[:-]|of\b|hour|day|minute))", t)
        if m:
            word = m.group(1)
            h = int(word) if word.isdigit() else _SPOKEN_HOUR.get(word)          # "half a mile" is no hour
            if h is None:
                continue
            if delta < 0:
                h, minute = h - 1, 60 + delta
            else:
                minute = delta
            return _bare_hour(h, minute, ctx)

    # COMPACT CLOCKS — how the recogniser writes a spoken "nine ten" or "eight
    # thirty": "910am", "230PM", and after a clock preposition a bare "830" /
    # "1040". Real usage, 2026-09-22: six of the real-usage board's eight
    # remaining generic-title failures lost their time to one of these. Three
    # or four digits that split into a valid hour and minute. A meridiem makes
    # it a clock anywhere; a bare one needs a clock preposition in front AND
    # nothing noun-like after it, so "for 200 people" is never read as 14:00.
    for m in _COMPACT_AP.finditer(t):
        h, minute = int(m.group(1)), int(m.group(2))
        if 1 <= h <= 12 and minute < 60:
            ap = m.group(3)[0]
            if ap == "p" and h < 12:
                h += 12
            if ap == "a" and h == 12:
                h = 0
            return f"{h:02d}:{minute:02d}"
    for m in _COMPACT_BARE.finditer(t):
        h, minute = int(m.group(1)), int(m.group(2))
        if h <= 23 and minute < 60:
            return _bare_hour(h, minute, ctx)

    # `[:.]` — a period is the international way of writing the hour/minute
    # separator ("11.15am"), 2026-09-15: segmentation used to tear "11.15 AM"
    # into "11" + "15 AM", reading the clock as 15:00 on a real live-usage row.
    # `(?!\w)` and not `\b` after the meridiem — see `_MORNING`.
    m = re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)(?!\w)", t)
    if m:
        h, minute = int(m.group(1)), int(m.group(2) or 0)
        ap = m.group(3)[0]
        if ap == "p" and h < 12:
            h += 12
        if ap == "a" and h == 12:
            h = 0
        # NOT A TIME ON THE CLOCK (Gil, 2026-09-22: "invalid clock should be
        # handled by validate_decompose"). "9am and 2.30pm" was once torn into
        # "9am" and "30pm", and "30pm" came through here as 30:00 — hour 30 —
        # and reached the database on two live rows. An impossible reading is
        # no reading: fall through, and the object-level rule below this stage
        # refuses anything that still slips past.
        if h <= 23 and minute <= 59:
            return f"{h:02d}:{minute:02d}"

    m = re.search(r"\b(\d{1,2})[:.](\d{2})\b", t)
    if m:
        # `.` here (Gil, 2026-09-15) is the SAME call as fastseg's matching
        # bare-clock pattern, and the same trade: a bare "11.15" with no
        # am/pm and no other clock word is now read as 11:15 rather than
        # left alone, which means a plain decimal number or a price
        # ("$11.15") in the same shape is read as a clock too and pulled out
        # of whatever text it was part of.
        h, minute = int(m.group(1)), int(m.group(2))
        if h <= 23 and minute <= 59:                 # "25:00" is not a time on the clock
            # A 24-hour reading (13:00, or a leading zero) is said as it is; any
            # other colon clock is a bare hour, and a day word beside it decides
            # its half — "this evening at 9:15" is 21:15 (it was 09:15, since a
            # 9-11 colon clock skipped the convention entirely).
            if h >= 12 or m.group(1).startswith("0"):
                return f"{h:02d}:{minute:02d}"
            return _bare_hour(h, minute, ctx)

    m = re.search(r"\bat\s+(\d{1,2})\b(?!\s*:)", t) or re.search(r"\b(\d{1,2})\s*o'?clock\b", t)
    if m:
        return _bare_hour(int(m.group(1)), 0, ctx)

    # A COARSE WINDOW IS THE LAST RESORT. Gil's ruling is "unless stated
    # otherwise", so a stated clock wins -- and it only wins if it is tried
    # first. With this branch at the TOP, "this evening at 8pm" returned 19:00
    # and "tomorrow morning at 9" was right only by coincidence.
    win = window_for(said)
    return win[0] if win else None


#: Where a range's END clock stops and the rest of the sentence begins.
_RANGE_TAIL = re.compile(
    r"\s+(?:this|tomorrow|today|tonight|next|on|in|every|each|the|at\s+(?:night|the)|"
    r"morning|afternoon|evening|night|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b.*$", re.I)


#: "move my 9pm to 8am" changes one time into another: no range in it
_MOVES = re.compile(r"\b(?:move|change|push|shift(?=\s+(?:my|the|it|that|this)\b)|switch|reschedule|bring|postpone)\b", re.I)


def overnight(said: str) -> tuple[str, str] | None:
    """"9pm to 1am", "from 11 pm until midnight" -> (start, end), the end on
    the day after. Every other reader takes an end before its start for a
    mistake, so a night shift could not be booked at all (2026-12-25)."""
    from assistant.engine.segmentation.fastseg.fastseg import OVERNIGHT
    t = (said or "").lower()
    m = re.search(rf"\b{OVERNIGHT}", t)
    if not m or _MOVES.search(t):
        return None
    sh, eh = int(m[1]), int(m[3] or 0)
    if not 1 <= sh <= 12 or eh > 12:
        return None
    start, end = f"{sh % 12 + 12:02d}:{m[2] or '00'}", f"{eh % 12:02d}:{m[4] or '00'}"
    return (start, end) if end < start else None


def resolve_range(said: str, context: str = "") -> tuple[str, str] | None:
    """"from 3 to 4pm" / "between 2 and 4" -> (start, end). The end is before
    the start only when the words say so (`overnight`)."""
    if night := overnight(said):
        return night
    t = (said or "").lower()
    # RIGHTMOST first. "a month from today from 2 to 4pm" has two "from"s, and
    # taking the first made the range "today from 2" .. "4pm" -- unparseable, so
    # the whole range returned None and the 4pm became the START. The offset
    # phrase is always to the LEFT of the range it precedes.
    starts = [mm.start() for mm in re.finditer(r"\b(?:from|between)\b", t)]
    m = None
    for pos in reversed(starts):
        cand = re.match(r"\b(?:from|between)\s+(.+?)\s+(?:to|until|till|and)\s+(.+?)$",
                        t[pos:])
        if cand:
            m = cand
            break
    if not m:
        return None

    def _side(part: str, ctx: str) -> str | None:
        """Inside a range, a BARE NUMBER is a clock time. Outside one it is not
        -- "buy 3 apples" must never become 03:00 -- which is why this lives
        here and not in resolve_clock. Without it "from 3 to 4pm" failed
        entirely: the start returned None and took the whole range with it."""
        got = resolve_clock(part, ctx)
        if got:
            return got
        # `:?` — inside a range the compact form counts too: "from 1030 to
        # 1130" is a clock pair by the same rule that makes "from 3 to 4" one.
        bare = re.fullmatch(r"\s*(\d{1,2})(?::?(\d{2}))?\s*", part)
        if bare:
            return _bare_hour(int(bare.group(1)), int(bare.group(2) or 0), ctx)
        # ...and a bare SPOKEN hour is one too. "from three to five" returned
        # nothing at all, because only the digit spelling was handled here.
        word = re.fullmatch(r"\s*([a-z]+)\s*", part)
        if word and word.group(1) in _SPOKEN_HOUR:
            return _bare_hour(_SPOKEN_HOUR[word.group(1)], 0, ctx)
        return None
    # THE END IS ITS CLOCK, not the rest of the sentence. The pattern runs to
    # the end of the string, so "between 2 and 4 this afternoon" read its end
    # as "4 this afternoon", which is no clock: the range failed and the
    # afternoon WINDOW (12:00-17:00) replaced the stated 14:00-16:00; "from 6
    # to 8 tonight" became 18:00-19:00 (2026-09-25). Cut where a day or
    # part-of-day phrase begins; those words stay in `context`, where they
    # still set the half of the day.
    end_part = _RANGE_TAIL.sub("", m.group(2)).strip() or m.group(2)
    end = _side(end_part, context)
    # The END carries the am/pm for both when only it has one -- "from 3 to 4pm"
    # is 15:00-16:00, not 03:00-16:00 -- so the end's words join the start's
    # context.
    start = _side(m.group(1), f"{context} {end_part}")
    if not (start and end):
        return None
    if end <= start:                      # "from 9 to 2:30" crosses midday
        eh = int(end[:2])
        if eh < 12:
            end = f"{eh + 12:02d}{end[2:]}"
    if end <= start and start >= "12" and not re.search(r"\d\s*[ap]\.?\s?m\b", m.group(1)):
        # "WORK FROM 8 TO 4": one bare hour is the evening, but a pair says a
        # day's work. 20:00 to 16:00 was refused, and the event lost its hours
        # (2026-12-26). Said of a night, it is the end that is the morning's.
        if re.search(r"\b(?:over)?night\b", f"{t} {context}", re.I) and "12" < end:
            return start, f"{int(end[:2]) - 12:02d}{end[2:]}"
        start = f"{int(start[:2]) - 12:02d}{start[2:]}"
    return (start, end) if end > start else None


# ---------------------------------------------------------------------------
# RECURRENCE
# ---------------------------------------------------------------------------

def resolve_recurrence(said: str) -> dict | None:
    """-> {cadence, days, rounded} or None.

    `cadence` is only ever daily|weekly|monthly|yearly — the product's rule.
    Anything else is ROUNDED to one of those and `rounded` says so, because
    the reply has to announce it rather than change the meaning quietly.

    `days` lets a weekly series name several weekdays ("every tuesday and
    thursday"). That is WHICH days a weekly series lands on, not a fourth
    cadence.
    """
    t = (said or "").lower()
    # The trigger missed every ONE-WORD and NUMERIC cadence -- "everyday",
    # "biweekly", "fortnightly", "twice a week", "once a week" -- so none of them
    # produced a recurrence at all. ("biweekly" never matched \bweekly\b: there
    # is no word boundary inside it.)
    if not re.search(r"\b(every|each|daily|weekly|monthly|nightly|everyday|"
                     r"biweekly|fortnightly|annually|yearly|"
                     r"(?:once|twice|thrice|\d+\s+times)\s+a)\b", t):
        return None

    days = [d for d in WEEKDAYS if re.search(rf"\b{d}\b", t)]

    # A YEARLY cadence CANNOT be rounded honestly. The nearest representable
    # value is monthly, which fires eleven extra times a year -- rounding is only
    # acceptable while it stays near the truth. Declining leaves the item with no
    # recurrence, which validate can flag; committing monthly would be wrong every
    # month until someone noticed. A real product gap, not an oversight.
    # YEARLY is representable now (Gil, 2026-09-08) rather than declined: see
    # normalization.py. A named MONTH still reads as yearly -- "every January" is
    # once a year, not once a month.
    if re.search(r"\b(every year|annually|yearly|every (?:january|february|march|"
                 r"april|may|june|july|august|september|october|november|december))\b", t):
        return {"cadence": "yearly", "days": [], "rounded": False}

    # ROUNDED cadences: representable only approximately, and the reply has to
    # SAY so. Ordered most specific first -- "every other day" is daily-rounded,
    # and a plain "every other" check would have called it weekly.
    rounded = bool(re.search(
        r"\b(every other|biweekly|fortnightly|twice a|thrice a|"
        r"every \w+ (?:days|weeks|months)|every weekday|every weekend"
        r"|every (?:second|third) (?:week|" + "|".join(WEEKDAYS) + r")(?! of)s?)\b", t))

    if re.search(r"\b(twice a day|every (?:other|second|third) day|every \w+ days|\d+ times a day)\b", t):
        return {"cadence": "daily", "days": [], "rounded": True}
    if re.search(r"\bevery weekday\b", t):
        return {"cadence": "daily", "days": [], "rounded": True}
    if re.search(r"\bevery weekend\b", t):
        return {"cadence": "weekly", "days": ["saturday"], "rounded": True}
    if re.search(r"\b(monthly|every month|every \w+ months)\b", t):
        return {"cadence": "monthly", "days": [], "rounded": rounded}
    if re.search(r"\b(daily|nightly|everyday|every day|every morning|"
                 r"every evening|every night)\b", t):
        return {"cadence": "daily", "days": [], "rounded": rounded}
    # WEEKLY NEEDS WEEKLY EVIDENCE. This was a catch-all — anything that
    # tripped the trigger above and matched no specific cadence came back
    # WEEKLY — so the word "every" alone booked a series, whatever followed it.
    #
    # Gil hit it from his phone on 2026-09-18. Whisper wrote "Every event
    # tomorrow night at 9pm" (he had not said "every"; it was a mishearing),
    # and the engine answered "Created recurring weekly event". His words:
    # "why reoccurring, i didnt say it".
    #
    # That is the expensive direction. A series nobody asked for fires forever
    # and has to be hunted down; a missed cadence is one event the speaker can
    # repeat. `assistant/intent/recurrence.detect` — the OTHER reader of the
    # same words — already answered None here, so the two disagreed and the
    # looser one was the one that committed.
    if days or re.search(r"\bweeks?\b|\bweekly\b|\bbiweekly\b|\bfortnightly\b", t):
        return {"cadence": "weekly", "days": days, "rounded": rounded}
    return None


# ---------------------------------------------------------------------------
# From the ACTION words, not the time
# ---------------------------------------------------------------------------

#: WHAT MAY FOLLOW "before" and still leave it a lead time on THIS item.
#: Either a self-reference, or the item's own time continuing the sentence —
#: "remind me 15 minutes before at ten thirty" is how the speaker orders it.
#: A BARE NOUN PHRASE is the disqualifier: "an hour before sales call" measures
#: from a DIFFERENT event, and reading it as a lead time would have fired the
#: reminder an hour before the taxes instead.
_SELF_REFERENCE = frozenset((
    "it", "that", "then", "hand", "it starts", "it begins", "the start",
    "the event", "the meeting", "the appointment", "the time", "start",
))
_TAIL_CONTINUES = re.compile(
    r"^(?:at|on|in|from|until|till|through|starting|and|tomorrow|today|tonight|"
    r"next|this|every|each)\b")


def resolve_lead_time(said: str) -> int | None:
    """"half an hour before" -> 30 minutes."""
    t = (said or "").lower()
    # HALF FIRST. "half an hour before" matched on "an hour" and returned 60 —
    # the `half` sat outside the pattern and was silently dropped, so every one
    # of these reminders fired an hour early. The fraction has to be read before
    # the unit it modifies.
    m = re.search(r"\bhalf\s+(?:an?\s+)?(hour|day|week)s?\s+before\b", t)
    if m:
        return {"hour": 30, "day": 720, "week": 5040}[m.group(1)]

    # BEFORE, AHEAD, PRIOR, IN ADVANCE all name the same offset. The resolver
    # knew only the first, so "an hour ahead" and "two days prior" -- both
    # ordinary, both in the corpus -- produced nothing.
    # `[a-z]`, NOT `\w`, in the word branch. With \w it captured "today 30" out
    # of "today 30 minutes before" -- a digit absorbed into the WORD group, whose
    # lookup then failed because _NUMBER holds words, not digits. Every plain
    # digit lead time preceded by another word silently returned None.
    m = re.search(r"(?:(\d+)|([a-z]+(?:[\s-][a-z]+)?))\s+(minute|min|hour|day|week)s?\s+"
                  r"(?:before|ahead|prior|in advance)\b", t)
    if not m:
        return None
    # BEFORE WHAT. `reminder_minutes` means "nudge me N minutes before THIS
    # item's start", so it only applies when `before` points back at this item.
    # "remind me to file the taxes an hour before sales call" is an hour before
    # a DIFFERENT event, and reading it as a lead time attached the reminder to
    # the wrong thing entirely — it would have fired an hour before the taxes.
    tail = t[m.end():].strip(" ,.")
    if tail and tail not in _SELF_REFERENCE and not _TAIL_CONTINUES.match(tail):
        return None
    word = (m.group(2) or "").strip()
    n = int(m.group(1)) if m.group(1) else (
        _NUMBER.get(word) or _NUMBER.get(word.split()[-1]))
    if n is None:
        return None
    return n * {"minute": 1, "min": 1, "hour": 60,
                "day": 1440, "week": 10080}[m.group(3)]


def resolve_duration(said: str) -> int | None:
    """"for an hour" -> 60 minutes. The event's LENGTH, not when it starts.

    Read from the ACTION words rather than the time, because segmentation keeps
    a duration in the action deliberately (it modifies the thing, it is not when
    the thing happens). Same treatment `quantity` already gets.

    MULTI-DAY spans return None on purpose: "for two weeks" is 20,160 minutes and
    adding that to a clock time would produce a nonsense end. A span of days
    needs a start/end DATE pair, which X3 does not have.
    """
    from assistant.intent.amounts import length
    got = length(said)
    return got[0] if got else None


#: Nouns that make a number a LENGTH OF TIME rather than a count of things.
_DURATION_UNIT = (r"(?:mins?|minutes?|hrs?|hours?|days?|weeks?|months?|years?|"
                  r"seconds?|secs?)\b")


def resolve_quantity(said: str) -> int | None:
    """"5 apples" / "a dozen eggs" -> the count."""
    t = (said or "").lower()
    for phrase in ("half a dozen", "a couple of", "a dozen"):
        if phrase in t:
            return _NUMBER[phrase]
    # A DURATION IS NOT A COUNT. "extend blood test by 30 minutes" was read as a
    # quantity of 30, which would have put "30" on the todo row next to an
    # instruction that is about the event's LENGTH. The unit noun settles it.
    m = re.search(rf"\b(\d+)\s+(?!{_DURATION_UNIT})\w+", t)
    if m:
        return int(m.group(1))
    m = re.search(rf"\b(two|three|four|five|six|seven|eight|nine|ten|twelve)\s+"
                  rf"(?!{_DURATION_UNIT})\w+", t)
    return _NUMBER.get(m.group(1)) if m else None


# ---------------------------------------------------------------------------

#: THE FIRST INSTANCE, said explicitly. "every other tuesday starting this
#: coming saturday" begins on the SATURDAY -- the cadence says how often, this
#: clause says from when, and the two are different dates. Bare "from" is
#: deliberately absent: "two weeks from now" would split on it and lose the
#: offset.
_START = re.compile(r"\b(?:starting|start(?:s|ing)? on|beginning|begins)\b\s*(.+)$")


def resolve_until(said: str, anchor: dt.date) -> str | None:
    """The END of a series, or None. "every tuesday until the 21st" names two
    things, and the 21st is not its first day. Which words open an end, and
    which keep their day, is `intent/series_end.py`, shared with the front door."""
    from assistant.intent import series_end
    low = (said or "").lower()
    end = series_end.find(low, anchor)
    if not end or end.last:
        return end.last.isoformat() if end else None
    phrase = low[end.after:].strip()
    bound = resolve_date(phrase, anchor)
    # A RANGE as the bound: "until next month / week / year" is the day before
    # that range STARTS, "through next month" its last day — the front door's
    # reading (`rule_parser._bound_date`). This returned no end at all, so the
    # deep track left the series open where the fast one closed it.
    rm = re.match(r"next\s+(week|month|year)\b", phrase)
    if not bound and rm:
        unit = rm.group(1)
        if unit == "week":
            start = anchor + dt.timedelta(days=7 - anchor.weekday())       # next Monday
            end_of = start + dt.timedelta(days=6)
        elif unit == "month":
            start = (anchor.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
            end_of = (start + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
        else:
            start, end_of = dt.date(anchor.year + 1, 1, 1), dt.date(anchor.year + 1, 12, 31)
        d = end_of if end.keeps_day else start - dt.timedelta(days=1)
        return d.isoformat()
    if not bound:
        return None
    d = dt.date.fromisoformat(bound)
    # "until THE END OF october" names the final day — the project's one
    # exception to "until excludes its day" (CLAUDE.md: that phrase names the
    # final day, not a boundary past it), and the front door's reading
    # (`rule_parser._BOUND_END_OF`). This read it as the 30th (2026-09-26).
    names_the_last_day = re.match(r"(?:the\s+)?end\s+of\b", phrase)
    if not end.keeps_day and not names_the_last_day:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def resolve(said: str, anchor: dt.date, context: str = "",
            action: str = "") -> dict:
    """One item's `time` -> every value it implies. The stage's workhorse."""
    # The bound is resolved from the tail and REMOVED before the start date, so
    # a series' end can never be mistaken for its beginning.
    t = (said or "").lower()
    from assistant.intent import series_end
    ends, ms = series_end.find(t, anchor), _START.search(t)
    cut = min(([ends.start] if ends else []) + ([ms.start()] if ms else []) or [len(t)])
    head = t[:cut]

    # An explicit start clause outranks everything. Then a NON-WEEKDAY date
    # phrase in the head ("every weekday in five days"). Only if neither exists
    # does the cadence's own weekday decide, below -- resolve_date returns
    # weekdays in MONDAY ORDER, so "tuesday and thursday" said on a Wednesday
    # came back as next Tuesday, five days late and past the first instance.
    explicit = resolve_date(ms.group(1), anchor) if ms else None
    bare = re.sub(rf"\b({'|'.join(WEEKDAYS)})\b", " ", head)
    other = resolve_date(bare, anchor)

    out = {"date": explicit or other or resolve_date(head, anchor),
           "start_time": None,
           "end_time": None, "recurrence": None, "recur_days": [],
           "recurrence_rounded": False,
           "recur_until": resolve_until(said, anchor)}

    rng = resolve_range(said, context)
    if rng:
        out["start_time"], out["end_time"] = rng
    else:
        from assistant.intent.amounts import from_now
        ahead = None if out["date"] else from_now(head)
        if ahead:                              # "in 20 minutes": counted from the moment it was said
            from assistant import clock
            at = clock.now() + dt.timedelta(minutes=ahead[0])
            out["date"] = at.date().isoformat()
        out["start_time"] = f"{at:%H:%M}" if ahead else resolve_clock(said, context)
        win = window_for(said)
        if win and not resolve_duration(f"{action} {said}"):
            out["end_time"] = win[1]       # a window carries its own end, unless a length was said

    # HEAD, not `said`. resolve_recurrence over the whole string read the
    # BOUND's weekday as one of the series' days: "weekly until next wednesday"
    # became a Wednesday series starting on the wednesday of the bound. The
    # cadence is always in the head; the tail only ever names an end.
    rec = resolve_recurrence(head)
    if rec:
        out["recurrence"] = rec["cadence"]
        out["recur_days"] = rec["days"]
        out["recurrence_rounded"] = rec["rounded"]
        if rec["days"] and not (explicit or other):
            # THE SOONEST NAMED DAY, not the first one said. "every tuesday and
            # thursday" spoken on a Wednesday starts THURSDAY -- taking days[0]
            # put it five days late and skipped the first instance.
            out["date"] = min(_coming(anchor, d) for d in rec["days"]).isoformat()
        elif rec["days"] and out["date"]:
            # A SERIES STARTS ON A DAY IT NAMES (CLAUDE.md). "every monday
            # tonight" resolved the start from "tonight" and opened a Monday
            # series on a Sunday. Advance to the soonest named day instead of
            # replacing the date, so an explicit start still decides the WEEK.
            d0 = dt.date.fromisoformat(out["date"])
            if WEEKDAYS[d0.weekday()] not in rec["days"]:
                out["date"] = min(_coming(d0, d) for d in rec["days"]).isoformat()

    # A DURATION gives the END, and it is spoken in the ACTION words -- so it is
    # read from `action` and NEVER from `context`. Context is the whole
    # transcript, and taking a duration from it would let one item claim its
    # neighbour's length: the exact per-item rule this module exists to enforce.
    if out["start_time"] and not out["end_time"]:
        mins = resolve_duration(f"{action} {said}")
        if mins:
            from assistant.common.timeutil import to_hhmm, to_minutes, wrap_day
            out["end_time"] = to_hhmm(wrap_day(to_minutes(out["start_time"]) + mins))

    # THE DATE FLOOR — segmentation's rule, applied identically here so the two
    # stages cannot disagree about it: the day defaults to today, the clock is
    # never invented.
    # `date_floored` says the date is a DEFAULT rather than something the speaker
    # said. Without it a caller cannot tell "today" from "no day named", and
    # validate used the floored value as EVIDENCE — overwriting a date some other
    # producer supplied with today, for any item whose words name no day. The
    # board cannot see that bug: the gold applies the same floor, so both sides
    # agree and the item scores correct.
    out["date_floored"] = not out["date"]
    if not out["date"]:
        out["date"] = anchor.isoformat()
    return out
