"""Answers about one event, or one hour of a day (read by `intent/one_thing.py`)."""
from __future__ import annotations

import datetime as dt

from assistant import clock as _clock


def _day(date: str) -> str:
    """"today", "tomorrow", or the day by name."""
    from assistant.actions.calendar.action import _fmt_date
    ahead = (dt.date.fromisoformat(date) - _clock.today()).days
    return {-1: "yesterday", 0: "today", 1: "tomorrow"}.get(ahead, f"on {_fmt_date(date)}")


def _all_day(ev: dict) -> bool:
    return (ev["start_time"], ev["end_time"]) == ("00:00", "23:59")


def _hours(ev: dict) -> str:
    from assistant.actions.calendar.action import _fmt_time
    return "all day" if _all_day(ev) else f"{_fmt_time(ev['start_time'])} to {_fmt_time(ev['end_time'])}"


def _at(ev: dict) -> str:
    from assistant.actions.calendar.action import _fmt_time
    return "all day" if _all_day(ev) else f"at {_fmt_time(ev['start_time'])}"


def _until(ev: dict) -> str:
    return ev["end_time"] if ev["end_time"] > ev["start_time"] else "24:00"        # past midnight


def about_one(db, intent, first: dt.date, last: dt.date, label: str) -> str:
    """The event `intent.title` names. `first`..`last` counts only when days were said."""
    from assistant.actions.calendar.action import _find_event, _fmt_time
    about, name = intent.about or "when", intent.title
    said_days = bool(intent.date) or intent.scope != "today"
    one = _find_event(db, name, intent.date if not intent.last else None)
    if one is None and said_days:
        one = _find_event(db, name, None)
    if one is None:
        return f"No, there's no {name} on your calendar." if about == "any" else f"I couldn't find an event called '{name}'."
    now = _clock.now().strftime("%Y-%m-%d %H:%M")
    all_of_them = sorted((e for e in db.events_nearest(_clock.today().isoformat())
                          if e["title"].lower() == one["title"].lower()), key=lambda e: (e["date"], e["start_time"]))
    ahead = [e for e in all_of_them if f"{e['date']} {_until(e)}" >= now]
    there = [e for e in all_of_them if first.isoformat() <= e["date"] <= last.isoformat()] if said_days else ahead
    if about == "count":
        return f"{one['title']}: {len(there)} time{'s' * (len(there) != 1)}{f' {label}' if said_days else ' still to come'}."
    if about == "last":
        past = [e for e in (there if said_days else all_of_them) if f"{e['date']} {e['start_time']}" <= now]
        return f"{one['title']} was {_day(past[-1]['date'])}, {_at(past[-1])}." if past else f"No {name} so far. {_next(ahead, one)}"
    if not there and said_days:
        return f"No {name} {label}. {_next(ahead, one)}".strip()
    if about == "any" and len(there) > 1 and said_days:
        return f"Yes, {one['title']} is {len(there)} times {label}, first {_day(there[0]['date'])} {_at(there[0])}."
    ev = (there or all_of_them[-1:])[0]
    title, day = ev["title"], _day(ev["date"])
    is_ = "was" if f"{ev['date']} {_until(ev)}" < now else "is"
    if about == "where":
        return f"{title} {is_} at {ev['location']}, {day} {_at(ev)}." if ev.get("location") else f"{title} has no place written. It {is_} {day}, {_at(ev)}."
    if about == "who" and (ev.get("attendees") or " with " not in title.lower()):
        return f"{title} {day}: {ev['attendees']}." if ev.get("attendees") else f"Nobody is written for {title} {day}."
    if about == "end" and not _all_day(ev):
        return f"{title} {'ended' if is_ == 'was' else 'ends'} at {_fmt_time(ev['end_time'])}, {day}."
    if about == "length" and not _all_day(ev):
        from assistant.common.timeutil import to_minutes
        hours, minutes = divmod((to_minutes(ev["end_time"]) - to_minutes(ev["start_time"])) % 1440, 60)
        long = " and ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in ((hours, "hour"), (minutes, "minute")) if n)
        return f"{title} {is_} {long}, {_hours(ev)}, {day}."
    return f"{'Yes, ' if about == 'any' and there else ''}{title} {is_} {day}, {_at(ev)}."


def _next(ahead: list[dict], one: dict) -> str:
    return f"The next {one['title']} is {_day(ahead[0]['date'])}, {_at(ahead[0])}." if ahead else ""


def at_an_hour(events: list[dict], intent, label: str) -> str:
    """"am I free tomorrow at 3", "what do I have at noon"."""
    from assistant.actions.calendar.action import _fmt_time
    from assistant.common.timeutil import to_hhmm, to_minutes
    at, until = intent.at, intent.until
    when = f"{label} from {_fmt_time(at)} to {_fmt_time(until)}" if until else f"{label} at {_fmt_time(at)}"
    there = [e for e in events if e["start_time"] < (until or to_hhmm(min(to_minutes(at) + 1, 1439))) and _until(e) > at]
    if there:
        what = ", ".join(f"{e['title']}, {_hours(e)}" for e in there)
        return {"free": f"No, {when} you have {what}.", "busy": f"Yes, {when} you have {what}."}.get(
            intent.about or "", f"You have {what}, {label}.")
    soon = next((e for e in events if at < e["start_time"] <= to_hhmm(min(to_minutes(at) + 120, 1439))), None) if not until else None
    after = f", until {soon['title']} at {_fmt_time(soon['start_time'])}" if soon else ""
    return {"free": f"Yes, you're free {when}{after}.", "busy": f"No, you're free {when}{after}."}.get(
        intent.about or "", f"Nothing {when}{after.replace(', until', '. Next is')}.")


def gaps(events: list[dict], day: dt.date, label: str) -> str:
    """The free stretches of one day, 8 AM to 10 PM, half an hour or longer."""
    from assistant.actions.calendar.action import _fmt_time
    from assistant.common.timeutil import to_minutes
    at, close, free = "08:00", "22:00", []
    if day == _clock.today():
        at = max(at, _clock.now().strftime("%H:%M"))
    for start, end in [*((e["start_time"], _until(e)) for e in events), (close, close)]:
        start = min(start, close)
        if to_minutes(start) - to_minutes(at) >= 30 and start > at:
            free.append(f"{_fmt_time(at)} to {_fmt_time(start)}")
        at = max(at, end)
    return f"You're free {label} from {' and '.join([', '.join(free[:-1]), free[-1]] if len(free) > 1 else free)}." if free else f"No free half hour {label} between 8 AM and 10 PM."
