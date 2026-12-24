"""The timers' totals over a period (the Mac's old Stats view, kept as one
computation so the tab description, both renderers and the CSV read the same
rows): the active timers picked (none picked = all of them), their sessions
started on or after the period's first day, the time tracked, the earnings per
currency, and the sessions as CSV text."""
from __future__ import annotations

import csv
import datetime
import io

from assistant.db import local_day
from assistant.features.timer.routes import _dt, _secs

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
            if first is not None and local_day(s.get("start_time") or "") < first:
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
            "sessions": len(got),
            # sessions still running: each adds a second per second until read again
            "ticking": sum(1 for _t, s, _x in got if not s.get("end_time"))}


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


def today(db, now: datetime.datetime | None = None) -> dict:
    """The old Mac top bar's line for today, over the active timers and
    counters: time tracked today (a session still running counts), how many
    counted today, money earned and money owed per currency (never netted:
    what you owe is its own words), and whether a timer runs."""
    from assistant.db import counter_press_amount
    at = (now or datetime.datetime.now()).astimezone()
    day = at.date().isoformat()
    # today is local midnight to midnight: a session counts only its part
    # inside it. It used to count a session that STARTED today whole and one
    # still running from yesterday whole, yesterday's hours included.
    day_start = at.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + datetime.timedelta(days=1)
    secs, counted, running, ticking = 0.0, 0, False, 0
    earned: dict[str, float] = {}
    owed: dict[str, float] = {}
    for t in db.get_timers(include_archived=False):
        rate, cur = _rate(t), str(t.get("currency") or "")
        for s in db.get_timer_sessions(t["id"]):
            open_ = not s.get("end_time")
            running = running or open_
            a = _dt(s["start_time"])
            b = _dt(s["end_time"]) if s.get("end_time") else at
            x = (min(b, day_end) - max(a, day_start)).total_seconds()
            if x > 0:
                secs += x
                ticking += open_
                if rate > 0:
                    bucket = owed if t.get("direction") == "i_owe" else earned
                    bucket[cur] = bucket.get(cur, 0.0) + x / 3600 * rate
    for c in db.get_counters(include_archived=False):
        price, cur = float(c.get("price_per_unit") or 0), str(c.get("currency") or "")
        for p in db.get_counter_presses(c["id"]):
            if local_day(p.get("pressed_at") or "") != day:
                continue
            counted += int(p.get("delta") or 0)
            if price > 0 or p.get("amount") is not None:
                bucket = owed if c.get("direction") == "i_owe" else earned
                bucket[cur] = bucket.get(cur, 0.0) + counter_press_amount(p, price)
    money = lambda d: [{"currency": c, "amount": round(a, 2)} for c, a in d.items()]  # noqa: E731
    return {"seconds": round(secs, 1), "counted": counted, "earned": money(earned), "owed": money(owed),
            "running": running, "ticking": ticking}
