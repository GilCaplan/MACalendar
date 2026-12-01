"""A saved plan made FROM the calendar: "save this week as a plan" (local plan
T17, way (c) of making one).

The reverse of `apply.placements`: take the cycle that holds a date (the week
from its anchor weekday, the month from its anchor day, or N days from the
date), read the events in it, and write each one as a plan item on its
weekday, day of the month or offset. The result is a DRAFT: nothing is saved
here. The editor opens it, the user names and trims it, and saving goes
through `POST /plans` and the same validation as any plan.

Left out, and said so: events from a subscribed or connected calendar (they
are somebody else's, and applying the plan would copy them into this one),
and anything that will not validate as an item.
"""
from __future__ import annotations

import datetime

from pydantic import ValidationError

from assistant.plans.apply import _PY_WEEKDAY, _add_months, _month_day, _period
from assistant.plans.model import MAX_ITEMS, WEEKDAYS, PlanItem, SavedPlan

_WEEKDAY_OF = {v: k for k, v in _PY_WEEKDAY.items()}


def cycle_holding(span: str, anchor, around: datetime.date,
                  span_days: int | None = None) -> datetime.date:
    """The first day of the cycle that holds `around`: the anchor day on or
    BEFORE it (where `apply.cycle_start` looks on or after)."""
    if span == "week":
        want = _PY_WEEKDAY[str(anchor or "sun")[:3].lower()]
        return around - datetime.timedelta(days=(around.weekday() - want) % 7)
    if span == "month":
        a = int(anchor or 1)
        here = _month_day(around.year, around.month, a)
        if here <= around:
            return here
        y, m = _add_months(around.year, around.month, -1)
        return _month_day(y, m, a)
    return around


def _hhmm(v) -> str | None:
    v = str(v or "").strip()[:5]
    return v or None


def from_calendar(db, *, span: str = "week", anchor=None, around: datetime.date,
                  span_days: int | None = None, name: str = "", kind: str = "") -> dict:
    """{plan, first, last, skipped}: a draft plan of the cycle holding `around`.
    Raises ValidationError for a span / anchor that is not a plan's."""
    draft = SavedPlan.model_validate({          # the span and anchor, checked first
        "name": name or "From the calendar", "kind": kind, "span": span,
        "span_days": span_days, "anchor": anchor, "items": []})
    shape = draft.model_dump()
    first = cycle_holding(shape["span"], shape["anchor"], around, span_days)
    if not name:
        draft.name = f"From {first.isoformat()}"
    _, end = _period(shape, first, 0)
    items, skipped = [], []
    for ev in db.get_events_between(first, end - datetime.timedelta(days=1)):
        title = str(ev.get("title") or "").strip() or "an untitled event"
        if ev.get("external_source"):
            skipped.append(f"{title}: from a connected calendar")
            continue
        d = datetime.date.fromisoformat(str(ev["date"])[:10])
        if span == "week":
            day = _WEEKDAY_OF[d.weekday()]
        elif span == "month":
            day = d.day
        else:
            day = (d - first).days
        start = _hhmm(ev.get("start_time"))
        end_t = _hhmm(ev.get("end_time")) if start else None
        if start and end_t and end_t <= start:
            end_t = None                     # past midnight: keep the start, drop the end
        try:
            it = PlanItem.model_validate({
                "day": day, "start": start, "end": end_t, "title": ev.get("title"),
                "category": ev.get("category") or "", "location": ev.get("location") or "",
                "notes": ev.get("description") or "",
                "also_todo": ev.get("linked_todo_done") is not None})
        except ValidationError:
            skipped.append(f"{title}: not something a plan can hold")
            continue
        if len(items) >= MAX_ITEMS:
            skipped.append(f"{title}: a plan holds at most {MAX_ITEMS} items")
            continue
        items.append(it)
    draft.items = items
    out = SavedPlan.model_validate(draft.model_dump())     # the whole plan, checked once more
    plan = out.model_dump()
    plan.pop("id", None)
    return {"plan": plan, "first": first.isoformat(),
            "last": (end - datetime.timedelta(days=1)).isoformat(), "skipped": skipped}


assert set(_WEEKDAY_OF.values()) == set(WEEKDAYS)
