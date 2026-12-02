"""The timers' totals over a period (the Mac's old Stats view, kept as one
computation so the tab description, both renderers and the CSV read the same
rows): the active timers picked (none picked = all of them), their sessions
started on or after the period's first day, the time tracked, the earnings per
currency, and the sessions as CSV text."""
from __future__ import annotations

import csv
import datetime
import io

from assistant.features.timer.routes import _secs

#: a CSV cell starting with one of these is read as a formula by a spreadsheet:
#: it is written with a leading apostrophe so a title is only ever text
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(v) -> str:
    text = str(v if v is not None else "")
    return "'" + text if text.startswith(_FORMULA) else text


def start_of(days: int, today: datetime.date | None = None) -> str | None:
    """The first day counted, YYYY-MM-DD, `days` back from today (0 = all time: None)."""
    if days <= 0:
        return None
    return ((today or datetime.date.today()) - datetime.timedelta(days=days)).isoformat()


def rows(db, days: int, picked: set[int] | None = None,
         today: datetime.date | None = None) -> list[tuple[dict, dict, float]]:
    """(timer, session, seconds) for each session the totals count."""
    first = start_of(days, today)
    out = []
    for t in db.get_timers(include_archived=False):
        if picked and t["id"] not in picked:
            continue
        for s in db.get_timer_sessions(t["id"]):
            if first is not None and str(s.get("start_time") or "")[:10] < first:
                continue
            out.append((t, s, _secs(s["start_time"], s.get("end_time"))))
    return out


def _rate(t: dict) -> float:
    """A work timer's hourly rate; a personal timer earns nothing."""
    return float(t.get("hourly_rate") or 0) if (t.get("timer_type") or "work") == "work" else 0.0


def totals(db, days: int, picked: set[int] | None = None, today: datetime.date | None = None) -> dict:
    """What the tiles show: seconds tracked, earnings per currency (hours a
    timer says you pay for are not earnings), how many timers and sessions."""
    got = rows(db, days, picked, today)
    earned: dict[str, float] = {}
    for t, _s, secs in got:
        rate = _rate(t)
        if rate > 0 and t.get("direction") != "i_owe":
            cur = str(t.get("currency") or "")
            earned[cur] = earned.get(cur, 0.0) + secs / 3600 * rate
    active = [t["id"] for t in db.get_timers(include_archived=False)]
    return {"seconds": round(sum(s for _t, _s, s in got), 1),
            "earnings": [{"currency": c, "amount": round(a, 2)} for c, a in earned.items()],
            "timers": len([i for i in active if not picked or i in picked]),
            "sessions": len(got)}


def to_csv(db, days: int, picked: set[int] | None = None, today: datetime.date | None = None) -> str:
    """One row per session the totals count, and a TOTAL row (the Mac's old
    Export CSV, the same columns). Rate, currency and earned stay empty for a
    personal timer and a work timer with no rate."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["project", "start", "end", "duration_hours", "hourly_rate", "currency", "earned"])
    total, earned = 0.0, {}
    for t, s, secs in rows(db, days, picked, today):
        total += secs
        rate, cur = _rate(t), str(t.get("currency") or "")
        money = secs / 3600 * rate if rate > 0 else None
        if money is not None:
            earned[cur] = earned.get(cur, 0.0) + money
        w.writerow([_cell(t.get("title")), _cell(s.get("start_time")), _cell(s.get("end_time") or ""),
                    f"{secs / 3600:.4f}", f"{rate:g}" if rate > 0 else "", _cell(cur) if rate > 0 else "",
                    f"{money:.2f}" if money is not None else ""])
    w.writerow(["TOTAL", "", "", f"{total / 3600:.4f}", "", "",
                "; ".join(f"{a:.2f} {_cell(c)}".strip() for c, a in earned.items())])
    return buf.getvalue()
