"""The one door for a date and a time on its way into the calendar.

A date is YYYY-MM-DD and a time HH:MM, on a real day and a real clock. Both are
compared and sorted as text everywhere, so "9:00" came after "10:00" and "30:00"
was stored as said (data review #9, 2026-12-24).
"""
from __future__ import annotations

import datetime
import re

_TIME = re.compile(r"(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?")
DATES, TIMES = {"date", "due_date", "recurrence_end"}, {"start_time", "end_time"}


class NotAWhen(ValueError):
    """Said to whoever sent it (400 over HTTP); nothing is stored."""


def tidy(fields: dict) -> dict:
    """`fields` with its dates and times written the one way; an empty one stays empty."""
    out = dict(fields)
    for k in (DATES | TIMES) & out.keys():
        said = str(out[k] or "").strip()
        m = _TIME.fullmatch(said) if k in TIMES else None
        try:
            if not said:
                out[k] = ""
            elif k in DATES:
                out[k] = datetime.date.fromisoformat(said[:10]).isoformat()
            else:
                out[k] = f"{datetime.time(int(m[1]), int(m[2])):%H:%M}"
        except (ValueError, TypeError):
            raise NotAWhen(f"{said!r} is not a {'time' if k in TIMES else 'date'}") from None
    return out
