"""A counter's presses grouped by day, week or month (Gil, 2026-12-01: "a toggle
for showing daily/weekly/monthly … weekly gives date ranges and how many
presses in that week"). One function, served at
`GET /counters/<id>/presses?group=`, so the Mac and the phone show one answer."""
from __future__ import annotations

import datetime

GROUPS = ("day", "week", "month")


def _day(p: dict) -> datetime.date | None:
    """The press's day on this machine's calendar (a phone stamp is UTC)."""
    from assistant.db import instant
    try:
        return instant(str(p.get("pressed_at") or "")).astimezone().date()
    except ValueError:
        return None


def _range(d: datetime.date, by: str, week_starts: str) -> tuple[datetime.date, datetime.date]:
    if by == "day":
        return d, d
    if by == "week":
        first = 6 if week_starts == "sunday" else 0           # weekday() of the week's first day
        a = d - datetime.timedelta(days=(d.weekday() - first) % 7)
        return a, a + datetime.timedelta(days=6)
    a = d.replace(day=1)
    nxt = (a.replace(year=a.year + 1, month=1) if a.month == 12 else a.replace(month=a.month + 1))
    return a, nxt - datetime.timedelta(days=1)


def group(presses: list[dict], by: str, week_starts: str = "sunday",
          amount_of=None) -> list[dict]:
    """Newest first: [{start, end, presses, total, amount}], where `presses`
    is how many taps, `total` their net count (+ and −) and `amount` what they
    are worth (`amount_of(press)`, when given)."""
    buckets: dict[tuple, dict] = {}
    for p in presses:
        d = _day(p)
        if d is None:
            continue
        a, b = _range(d, by, week_starts)
        g = buckets.setdefault((a, b), {"start": a.isoformat(), "end": b.isoformat(),
                                        "presses": 0, "total": 0, "amount": 0.0})
        g["presses"] += 1
        g["total"] += int(p.get("delta") or 0)
        if amount_of is not None:
            g["amount"] += float(amount_of(p) or 0)
    out = sorted(buckets.values(), key=lambda g: g["start"], reverse=True)
    for g in out:
        g["amount"] = round(g["amount"], 2)
    return out
