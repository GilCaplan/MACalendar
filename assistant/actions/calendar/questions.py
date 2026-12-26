"""Answers about one event, or one hour of a day (read by `intent/one_thing.py`)."""
from __future__ import annotations

import datetime as dt
import re

from assistant import clock as _clock

SAID = {"help": "I add, move and cancel events, keep your to-dos, and answer questions about your days. Try \"lunch with Dana on Tuesday at 1\" or \"when am I free tomorrow\".",
        "weather": "I can't look up the weather. I only know your calendar and to-dos."}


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


def clock_and_feasts(about: str, day: dt.date) -> str:
    """What time it is, the next holiday, and when Shabbat starts and ends."""
    from assistant import hebrew_calendar, observance
    from assistant.actions.calendar.action import _fmt_time
    if about == "time":
        return f"It's {_fmt_time(_clock.now().strftime('%H:%M'))}."
    from assistant.features.settings import jewish_on
    if not jewish_on():
        return "Jewish features are off in Settings."
    if about in ("holiday", "fast"):
        ahead = [h for h in hebrew_calendar.enumerate_holidays(day, day + dt.timedelta(days=240))
                 if h.gregorian_erev_start >= day and (h.category == "fast") == (about == "fast")]
        one = min(ahead, key=lambda h: h.gregorian_erev_start, default=None)
        if one and about == "fast":
            return f"{one.name_en} is {_day(one.gregorian_end.isoformat())}."
        return f"{one.name_en}, from the evening of {_day(one.gregorian_erev_start.isoformat()).removeprefix('on ')}." if one else "None in the next eight months."
    friday = day + dt.timedelta(days=(4 - day.weekday()) % 7 if day.weekday() != 5 else -1)
    s = observance.current_settings()
    lit, out = observance.candle_lighting(friday, s), observance.tzeit(friday + dt.timedelta(days=1), s)
    if not lit or not out:
        return "I can't work out Shabbat times here. Set your place in Settings."
    return f"Shabbat starts at {_fmt_time(f'{lit:%H:%M}')} {_day(friday.isoformat())} and ends at {_fmt_time(f'{out:%H:%M}')} on Saturday."


def _a_to_do(db, name: str) -> str:
    """"When is the report due": a to-do's day, when no event has the name."""
    name = name.lower().removesuffix(" due").strip()
    found = [t for t in db.get_todos() if name and re.search(rf"\b{re.escape(name)}\b", t["title"].lower())]
    if not (one := min(found, key=lambda t: (bool(t.get("completed")), t.get("due_date") or "9999"), default=None)):
        return ""
    if one.get("completed"):
        return f"{one['title']} is done."
    return f"{one['title']} is due {_day(one['due_date'])}." if one.get("due_date") else f"{one['title']} has no due date."


def about_one(db, intent, first: dt.date, last: dt.date, label: str) -> str:
    """The event `intent.title` names. `first`..`last` counts only when days were said."""
    from assistant.actions.calendar.action import _find_event, _fmt_time
    about, name = intent.about or "when", intent.title
    said_days = bool(intent.date) or intent.scope != "today"
    one = _find_event(db, name, intent.date if not intent.last else None)
    if one is None and said_days:
        one = _find_event(db, name, None)
    if one is None and about == "when":                 # "when is purim"
        from assistant import named_days
        if feast := named_days.find(f"on {name}", _clock.today()):
            return f"{feast.name} is {_day(feast.date.isoformat())}."
    if one is None and about in ("when", "any") and (told := _a_to_do(db, name)):
        return told
    if one is None:
        return f"No, there's no {name} on your calendar or your lists." if about == "any" else f"I couldn't find an event called '{name}'."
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
    if about in ("after", "before"):
        that_day = dt.date.fromisoformat(ev["date"])
        side = [e for e in db.get_events_between(that_day, that_day) if not _all_day(e)
                and (e["start_time"] > ev["start_time"] if about == "after" else e["start_time"] < ev["start_time"])]
        if not side:
            return f"Nothing {about} {title}, {day}."
        beside = (min if about == "after" else max)(side, key=lambda e: e["start_time"])
        return f"{beside['title']} is {about} {title}, {day} {_at(beside)}."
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
    when = f"{label} after {_fmt_time(at)}" if until == "23:59" else f"{label} before {_fmt_time(until)}" if until and at == "00:00" else \
        f"{label} from {_fmt_time(at)} to {_fmt_time(until)}" if until else f"{label} at {_fmt_time(at)}"
    there = [e for e in events if e["start_time"] < (until or to_hhmm(min(to_minutes(at) + 1, 1439))) and _until(e) > at]
    if there:
        what = ", ".join(f"{e['title']}, {_hours(e)}" for e in there)
        return {"free": f"No, {when} you have {what}.", "busy": f"Yes, {when} you have {what}."}.get(
            intent.about or "", f"{when[0].upper()}{when[1:]} you have {what}." if until else f"You have {what}, {label}.")
    soon = next((e for e in events if at < e["start_time"] <= to_hhmm(min(to_minutes(at) + 120, 1439))), None) if not until else None
    after = f", until {soon['title']} at {_fmt_time(soon['start_time'])}" if soon else ""
    return {"free": f"Yes, you're free {when}{after}.", "busy": f"No, you're free {when}{after}."}.get(
        intent.about or "", f"Nothing {when}{after.replace(', until', '. Next is')}.")


def _free_in(events: list[dict], day: dt.date, least: int, at: str = "08:00", close: str = "22:00") -> list[str]:
    from assistant.actions.calendar.action import _fmt_time
    from assistant.common.timeutil import to_minutes
    free: list[str] = []
    if day == _clock.today():
        at = max(at, _clock.now().strftime("%H:%M"))
    for start, end in [*((e["start_time"], _until(e)) for e in sorted(events, key=lambda e: e["start_time"])), (close, close)]:
        start = min(start, close)
        if start > at and to_minutes(start) - to_minutes(at) >= least:
            free.append(f"{_fmt_time(at)} to {_fmt_time(start)}")
        at = max(at, end)
    return [" and ".join([", ".join(free[:-1]), free[-1]] if len(free) > 1 else free)] if free else []


def gaps(events: list[dict], first: dt.date, last: dt.date, label: str, least: int, part: str | None = None) -> str:
    """The free stretches of each day still to come, 8 AM to 10 PM or in the part of the
    day asked about, `least` minutes or longer."""
    from assistant.actions.calendar.action import _PARTS, _fmt_time
    lo, hi = _PARTS.get(part or "", ("08:00", "22:00"))
    lo, hi = max(lo, "08:00"), min(hi, "22:00")
    first = max(first, _clock.today()) if last >= _clock.today() else first
    days = [first + dt.timedelta(days=n) for n in range(min((last - first).days, 6) + 1)]
    free = {d: got[0] for d in days if (got := _free_in([e for e in events if e["date"] == d.isoformat()], d, least, lo, hi))}
    if not free:
        long = "half hour" if least == 30 else "hour" if least == 60 else f"{least // 60} hours" if least % 60 == 0 else f"{least} minutes"
        return f"No free {long} {label} between {_fmt_time(lo)} and {_fmt_time(hi)}."
    if len(days) == 1:
        return f"You're free {label} from {free[first]}."
    return "You're free " + "; ".join(f"{'today' if d == _clock.today() else f'{d:%A}'} {said}" for d, said in free.items()) + "."


def busiest(events: list[dict], first: dt.date, last: dt.date, label: str) -> str:
    """"what's my busiest day this week": the day with the most on it."""
    count = {d: sum(e["date"] == d.isoformat() for e in events) for d in (first + dt.timedelta(days=n) for n in range((last - first).days + 1))}
    most = max(count.values())
    if not most:
        return f"Your schedule is clear {label}. Nothing planned."
    days = [f"{d:%A}" if len(count) <= 7 else f"{d:%A, %-d %B}" for d, n in count.items() if n == most]
    if len(days) > 3:
        return f"No day stands out {label}: the most in one day is {most}."
    named = " and ".join([", ".join(days[:-1]), days[-1]] if len(days) > 1 else days)
    return f"{named} {'is your busiest day' if len(days) == 1 else 'are your busiest days'} {label}, with {most} event{'s' if most != 1 else ''}{' each' if len(days) > 1 else ''}."


def edge_of_day(events: list[dict], about: str, label: str) -> str:
    """"when do I finish on monday": the last thing that day, or the first."""
    from assistant.actions.calendar.action import _fmt_time
    timed = [e for e in events if not _all_day(e)]
    if not timed:
        return f"Only {events[0]['title']} {label}, all day." if events else f"Your schedule is clear {label}. Nothing planned."
    one = min(timed, key=lambda e: e["start_time"]) if about == "starts" else max(timed, key=_until)
    return (f"Your first event {label} is {one['title']} at {_fmt_time(one['start_time'])}." if about == "starts"
            else f"Your last event {label} is {one['title']}, until {_fmt_time(one['end_time'])}.")
