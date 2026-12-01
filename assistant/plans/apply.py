"""Putting a saved plan on the calendar: where each item lands, a preview with
clashes, applying, and taking a whole application back off (local plan T17).

A week plan is anchored on its start day and each weekday item lands on that
weekday within the seven days from it; a month plan lands on day N of the
start's month (a day the month lacks, like the 31st of April, is skipped and
said so); a "days" plan lands start + offset. `repeat` applies it again the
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


def placements(plan: dict, start: datetime.date, repeat: int = 1) -> tuple[list[dict], list[str]]:
    """([{date, item}], [what was skipped and why]) for `repeat` uses from `start`."""
    out, skipped = [], []
    for k in range(max(1, int(repeat))):
        if plan["span"] == "week":
            base = start + datetime.timedelta(days=7 * k)
            for it in plan["items"]:
                want = _PY_WEEKDAY[it["day"]]
                d = base + datetime.timedelta(days=(want - base.weekday()) % 7)
                out.append({"date": d, "item": it})
        elif plan["span"] == "month":
            y, m = start.year, start.month + k
            y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
            last = calendar.monthrange(y, m)[1]
            for it in plan["items"]:
                if it["day"] > last:
                    skipped.append(f"{it['title']}: {calendar.month_name[m]} has no day {it['day']}")
                    continue
                out.append({"date": datetime.date(y, m, it["day"]), "item": it})
        else:
            base = start + datetime.timedelta(days=plan["span_days"] * k)
            for it in plan["items"]:
                out.append({"date": base + datetime.timedelta(days=it["day"]), "item": it})
    out.sort(key=lambda p: (p["date"], p["item"].get("start") or ""))
    return out, skipped


def preview(db, plan: dict, start: datetime.date, repeat: int = 1) -> dict:
    """What applying would create, and what each would overlap."""
    rows, skipped = placements(plan, start, repeat)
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
    return {"items": out, "skipped": skipped}


def apply(db, plan: dict, start: datetime.date, repeat: int = 1) -> dict:
    rows, skipped = placements(plan, start, repeat)
    made = [_make(db, p["item"], p["date"]) for p in rows]
    aid = db.add_plan_application(plan, start.isoformat(), repeat, made)
    return {"application_id": aid, "events": len(made), "skipped": skipped}


def _period(plan: dict, start: datetime.date, k: int) -> tuple[datetime.date, datetime.date]:
    """[first, last) of the k-th period of a use that began on `start`."""
    if plan["span"] == "week":
        a = start + datetime.timedelta(days=7 * k)
        return a, a + datetime.timedelta(days=7)
    if plan["span"] == "month":
        m = start.month - 1 + k
        a = datetime.date(start.year + m // 12, m % 12 + 1, 1)
        m += 1
        return a, datetime.date(start.year + m // 12, m % 12 + 1, 1)
    a = start + datetime.timedelta(days=plan["span_days"] * k)
    return a, a + datetime.timedelta(days=plan["span_days"])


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
