"""Putting a saved plan on the calendar: where each item lands, a preview with
clashes, applying, and taking a whole application back off (local plan T17).

A plan's cycle starts on its ANCHOR: a weekday for a week plan (Sunday to
Sunday, Tuesday to Tuesday …), a day of the month for a month plan (the 15th
to the 15th …). The start a user picks moves forward to the next anchor day,
and the preview says where it landed. A week item lands on its weekday within
the cycle's seven days; a month item on its day of the month within the cycle
(a day a short month lacks is its last day); a "days" plan lands start
+ offset. A day a month lacks is that month's last day, for the anchor and
for an item alike (the 31st in November is the 30th). `repeat` applies it again the
next week / month / span, as separate events linked by one application, so
any single day can still be changed on its own. The events are ordinary
events made by the user's choice: nothing is blocked (like a manual create).
"""
from __future__ import annotations

import calendar
import datetime

from assistant.plans.model import WEEKDAYS

_PY_WEEKDAY = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _end(item: dict) -> str:
    if not item.get("start"):
        return ""
    if item.get("end"):
        return item["end"]
    h, m = (int(x) for x in item["start"].split(":"))
    total = min(h * 60 + m + int(item.get("minutes") or 60), 23 * 60 + 59)
    return f"{total // 60:02d}:{total % 60:02d}"


def _month_day(y: int, m: int, day: int) -> datetime.date:
    """Day `day` of month m, or its last day when the month is shorter."""
    return datetime.date(y, m, min(day, calendar.monthrange(y, m)[1]))


def _add_months(y: int, m: int, k: int) -> tuple[int, int]:
    m = m - 1 + k
    return y + m // 12, m % 12 + 1


def cycle_start(plan: dict, start: datetime.date) -> datetime.date:
    """The first anchor day on or after `start`: where a use really begins."""
    if plan["span"] == "week":
        want = _PY_WEEKDAY[plan.get("anchor") or "sun"]
        return start + datetime.timedelta(days=(want - start.weekday()) % 7)
    if plan["span"] == "month":
        a = int(plan.get("anchor") or 1)
        here = _month_day(start.year, start.month, a)
        if here >= start:
            return here
        y, m = _add_months(start.year, start.month, 1)
        return _month_day(y, m, a)
    return start


def _period(plan: dict, start: datetime.date, k: int) -> tuple[datetime.date, datetime.date]:
    """[first, last) of the k-th cycle of a use that begins on `start` (an anchor day)."""
    if plan["span"] == "week":
        a = start + datetime.timedelta(days=7 * k)
        return a, a + datetime.timedelta(days=7)
    if plan["span"] == "month":
        anchor = int(plan.get("anchor") or 1)
        y, m = _add_months(start.year, start.month, k)
        y2, m2 = _add_months(start.year, start.month, k + 1)
        return _month_day(y, m, anchor), _month_day(y2, m2, anchor)
    a = start + datetime.timedelta(days=plan["span_days"] * k)
    return a, a + datetime.timedelta(days=plan["span_days"])


def placements(plan: dict, start: datetime.date, repeat: int = 1) -> tuple[list[dict], list[str]]:
    """([{date, item}], [what was skipped and why]) for `repeat` cycles from
    the first anchor day on or after `start`."""
    out, skipped = [], []
    first = cycle_start(plan, start)
    for k in range(max(1, int(repeat))):
        a, b = _period(plan, first, k)
        for it in plan["items"]:
            if plan["span"] == "week":
                want = _PY_WEEKDAY[it["day"]]
                out.append({"date": a + datetime.timedelta(days=(want - a.weekday()) % 7), "item": it})
            elif plan["span"] == "month":
                # The item's day of the month in whichever month of this cycle
                # holds it; a day the month lacks is its LAST day (Gil,
                # 2026-12-01: the 31st in November is the 30th), never skipped.
                found = None
                for y, m in ((a.year, a.month), _add_months(a.year, a.month, 1)):
                    d = _month_day(y, m, it["day"])
                    if a <= d < b:
                        found = d
                        break
                if found is None:            # only when a cycle is shorter than its own days
                    skipped.append(f"{it['title']}: no day {it['day']} between "
                                   f"{a.isoformat()} and {(b - datetime.timedelta(days=1)).isoformat()}")
                    continue
                out.append({"date": found, "item": it})
            else:
                out.append({"date": a + datetime.timedelta(days=it["day"]), "item": it})
    out.sort(key=lambda p: (p["date"], p["item"].get("start") or ""))
    return out, skipped


def _new_only(db, rows: list[dict], skipped: list[str]) -> list[dict]:
    """The placements not already on the calendar (the bulk duplicate rule,
    `db/duplicates.py`: same title, day and start time). Each one left out is
    named in `skipped`, so the preview says exactly what applying will skip."""
    keep = []
    for p in rows:
        it, d = p["item"], p["date"]
        if db.duplicate_event(it["title"], d.isoformat(), it.get("start") or "") is not None:
            skipped.append(f"{it['title']} on {d.isoformat()}: already on the calendar")
        else:
            keep.append(p)
    return keep


def preview(db, plan: dict, start: datetime.date, repeat: int = 1) -> dict:
    """What applying would create, and what each would overlap."""
    rows, skipped = placements(plan, start, repeat)
    rows = _new_only(db, rows, skipped)
    out = []
    for p in rows:
        it, d = p["item"], p["date"]
        s, e = it.get("start") or "", _end(it)
        clashes = []
        if s:
            for ev in db.get_events_for_day(d):
                es, ee = ev.get("start_time") or "", ev.get("end_time") or ""
                if es and ee and es < e and s < ee:
                    clashes.append(ev.get("title") or "")
        out.append({"date": d.isoformat(), "start": s, "end": e, "title": it["title"],
                    "also_todo": bool(it.get("also_todo")), "clashes": clashes})
    return {"starts": cycle_start(plan, start).isoformat(), "items": out, "skipped": skipped}


def apply(db, plan: dict, start: datetime.date, repeat: int = 1) -> dict:
    rows, skipped = placements(plan, start, repeat)
    rows = _new_only(db, rows, skipped)
    made = [_make(db, p["item"], p["date"]) for p in rows]
    first = cycle_start(plan, start)
    aid = db.add_plan_application(plan, first.isoformat(), repeat, made)
    return {"application_id": aid, "starts": first.isoformat(), "events": len(made), "skipped": skipped}


def current_use(db, plan: dict, today: datetime.date | None = None) -> dict | None:
    """The use of this plan whose period holds today, if any: what the editor's
    "also change the current week/month" checkbox needs (Gil, 2026-12-01:
    shown only when relevant)."""
    today = today or datetime.date.today()
    for app in db.plan_applications():
        if app["plan_id"] != plan["id"]:
            continue
        start = datetime.date.fromisoformat(app["start_date"])
        for k in range(int(app.get("repeat") or 1)):
            a, b = _period(plan, start, k)
            if a <= today < b:
                return {"application_id": app["id"], "period_start": a.isoformat(),
                        "period_end": (b - datetime.timedelta(days=1)).isoformat(), "k": k}
    return None


def redo_current(db, plan: dict, today: datetime.date | None = None) -> int:
    """After an edit: replace the CURRENT period's events of its use with the
    edited plan's, leaving every other period as it was. How many it made."""
    cur = current_use(db, plan, today)
    if cur is None:
        return 0
    a = datetime.date.fromisoformat(cur["period_start"])
    b = datetime.date.fromisoformat(cur["period_end"])
    old = []
    for row in db.plan_application_items(cur["application_id"]):
        ev = db.get_event(row["event_id"]) if row.get("event_id") else None
        if ev and a.isoformat() <= ev["date"] <= b.isoformat():
            old.append(row["event_id"])
            if row.get("todo_id") and db.get_todo(row["todo_id"]):
                db.delete_todo(row["todo_id"])
            db.delete_event(row["event_id"])
    db.drop_plan_application_items(cur["application_id"], old)
    rows, _ = placements(plan, a, 1)
    rows = _new_only(db, rows, [])
    made = []
    for p in rows:
        made.append(_make(db, p["item"], p["date"]))
    db.add_plan_application_items(cur["application_id"], made)
    return len(made)


def _make(db, it: dict, d: datetime.date) -> tuple[int, int | None]:
    data = {"title": it["title"], "date": d.isoformat(), "start_time": it.get("start") or "",
            "end_time": _end(it), "location": it.get("location", ""),
            "description": it.get("notes", ""), "attendees": "",
            "recurrence": "", "recurrence_end": ""}
    if it.get("category"):
        data["category"] = it["category"]
    eid = db.create_event_from_dict(data)
    tid = db.create_linked_todo(eid) if it.get("also_todo") else None
    return eid, tid


def remove(db, application_id: str) -> int:
    """Take a whole application back off: its events (their linked to-dos go
    with them, as for any event) and its record. How many events went."""
    gone = 0
    for row in db.plan_application_items(application_id):
        if row.get("event_id") and db.get_event(row["event_id"]):
            db.delete_event(row["event_id"])
            gone += 1
        if row.get("todo_id") and db.get_todo(row["todo_id"]):
            db.delete_todo(row["todo_id"])
    db.forget_plan_application(application_id)
    return gone


assert set(_PY_WEEKDAY) == set(WEEKDAYS)
