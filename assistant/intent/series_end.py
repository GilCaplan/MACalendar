"""Where a SERIES says it stops: the one list of words, for both readers.

The front door (`rule_parser._series_bound`) and the deep track
(`decompose_validate.resolve.resolve_until`) each kept their own list, and the
two had drifted ("up until" was on one only). They turn the words after the
boundary into a date in their own ways; WHICH words open a boundary, and
whether the day named is kept, is read here.

- "until" and its family leave the named day out; "through", "including" and
  "ending" keep it (CLAUDE.md). Ingest has already turned "up to and
  including" into "through".
- "before" is a boundary only when the day it names comes round LESS often
  than the series does: "every monday before december 1" ends, while "every
  friday before shabbat", "every month before the 5th" and "every year before
  pesach" each say when in the cycle, not where the series stops.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import NamedTuple

from assistant.common.wordlists import MONTH_ABBR_INDEX, WEEKDAYS

_WORDS = re.compile(
    r"\b(?:(?P<stops>up\s+until|up\s+to|until|till|til|before)"
    r"|(?P<keeps>through|thru|including|(?:ending|ends)(?:\s+on)?))\b", re.IGNORECASE)

#: Words that mean something else without a series ("the call ending friday",
#: "finish it before friday"), so they are read only beside a cadence.
_NEEDS_SERIES = re.compile(r"before|end", re.IGNORECASE)

#: "remind me a day before": a lead time, not a boundary ("every day before" is).
_LEAD_TIME = re.compile(
    r"(?<!\bevery )(?<!\beach )(?<!\bother )\b(?:minutes?|mins?|hours?|days?|weeks?|months?)\s+$", re.IGNORECASE)

#: How often each cadence comes round, in days.
_CYCLE = {"daily": 1, "weekly": 7, "monthly": 31, "yearly": 366}
ONCE = 10_000

_LEAD = r"^[\s,]*(?:(?:the|this|next|coming|on)\s+)*"
_DONE = r"(?=\s*(?:$|[,.;!?]|(?:at|and|for|from|with|in)\b))"
_MONTH = "|".join(sorted(MONTH_ABBR_INDEX, key=len, reverse=True))
#: The day named after "before" -> how often such a day comes round.
_COMES_ROUND = [(re.compile(_LEAD + p, re.IGNORECASE), days) for p, days in (
    (r"(?:tomorrow|in\s+\w+\s+(?:days?|weeks?|months?))\b", ONCE),
    (r"\d{4}-\d{2}-\d{2}\b|^[\s,]*(?:the\s+)?next\s+(?:week|month|year)\b" + _DONE, ONCE),
    (rf"(?:end\s+of\s+)?(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?)?(?:{_MONTH})\b", 366),
    (r"\d{1,2}[/.]\d{1,2}\b", 366),
    (r"end\s+of\s+(?:the\s+)?year\b", 366),
    (r"end\s+of\s+(?:(?:the|this|next)\s+)?month\b", 31),
    (r"\d{1,2}(?:st|nd|rd|th)" + _DONE, 31),
    (rf"(?:{'|'.join(WEEKDAYS)}|shabbat|shabbos|weekend)" + _DONE, 7),
)]


class End(NamedTuple):
    start: int          # where the boundary word begins
    after: int          # where the day it names begins
    keeps_day: bool     # the series still lands on the day named


def _comes_round(phrase: str, today: dt.date) -> int:
    """How often the day *phrase* opens with comes round, in days; 0 when it names none."""
    for pattern, days in _COMES_ROUND:
        if pattern.match(phrase):
            return days
    from assistant import named_days
    named = named_days.find(phrase, today, whole=True)
    if named is not None and re.match(_LEAD + "$", phrase[:named.phrase_span[0]], re.IGNORECASE):
        return 366
    return 0


def find(text: str, today: dt.date) -> End | None:
    """The boundary *text* opens, or None. That the words after it really name
    a day is for the caller, which resolves them."""
    cadence = None
    for m in _WORDS.finditer(text or ""):
        word = m.group("stops") or m.group("keeps")
        if _NEEDS_SERIES.match(word):
            if cadence is None:
                from assistant.intent import recurrence
                cadence = recurrence.detect(re.sub(r"\beach\b", "every", text, flags=re.I)).cadence or ""
            if not cadence:
                continue
            if word.lower() == "before" and (
                    _LEAD_TIME.search(text[:m.start()])
                    or _comes_round(text[m.end():], today) <= _CYCLE.get(cadence, ONCE)):
                continue
        return End(m.start(), m.end(), bool(m.group("keeps")))
    return None
