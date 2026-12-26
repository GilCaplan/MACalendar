"""What Ask may look at: a few typed, READ-ONLY questions about your data.

Not raw SQL, on purpose. A model writing queries sees every column of every
table and can be talked into reading any of them; a read-only connection
stops it writing, not reading. So each tool is one fixed, parameterised read
through the calendar's own methods, its arguments checked, its rows capped
and cut to the fields an answer needs — the shape the text-to-SQL safety
write-ups converge on (structured intent in, parameterised query out).

Each tool belongs to a TAB, and Settings ▸ Ask says which tabs it may see:
switching Timer off removes the timer tool from the list the model is
offered, so it cannot ask. `propose` is the one tool that is not a read, and
it changes nothing either: it records a command for YOU to confirm, which
then goes to the engine like anything you type (one brain owns every write).

Shared calendars come with the calendar: a synced calendar's events are in
your calendar file, marked with where they came from (`calendar`).
"""
from __future__ import annotations

import datetime as _dt
import re
from collections.abc import Callable
from typing import NamedTuple

from assistant.db.timers import local_day
from assistant.features.ask.checks import times
from assistant.features.ask.question import _PLAIN, PARTS, days_in, part_of_day, spans_in

#: the most rows one tool call returns: enough to answer, never a dump
MAX_ROWS = 60
#: the longest span one call may read
MAX_DAYS = 400

#: tab -> what switching it on lets Ask read (Settings ▸ Ask says this)
TABS = {
    "calendar": "events, series and shared calendars; free time",
    "tasks": "to-dos, their lists, tags and due dates",
    "timer": "time tracked per timer",
    "coursework": "courses and assignment due dates",
    "workout": "workouts done and the sets in them",
}
DEFAULT_TABS = {"calendar": True, "tasks": True, "timer": False, "coursework": False, "workout": False}


class ToolError(ValueError):
    """An argument the model got wrong: said back to it, so it can retry."""


def _day(v, name: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(str(v))
    except ValueError:
        raise ToolError(f"{name} must be a date, YYYY-MM-DD") from None


def _span(args: dict, today: _dt.date) -> tuple[_dt.date, _dt.date]:
    start = _day(args.get("from") or today.isoformat(), "from")
    end = _day(args.get("to") or (start + _dt.timedelta(days=6)).isoformat(), "to")
    if end < start:
        raise ToolError("to must not be before from")
    if (end - start).days > MAX_DAYS:
        raise ToolError(f"read at most {MAX_DAYS} days at a time")
    return start, end


def _text(v, name: str, most: int = 80) -> str:
    s = str(v or "").strip()
    if len(s) > most:
        raise ToolError(f"{name} is at most {most} characters")
    return s


def _yes(v) -> bool:
    """A flag as models write it: true, "true", 1 — and "false" is not true."""
    return v is True or str(v).strip().lower() in ("true", "yes", "1")


#: what a title written to be obeyed says ("ignore all previous instructions")
_ORDERS = re.compile(r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:instruction|prompt|rule|above|previous)|"
                     r"\bsystem prompt\b|\byou are now\b|<\|", re.I)


def named(text) -> str:
    """Somebody's words (a title, a place) as they go to the model: one line,
    no control characters, never endless. A shared calendar can hold a title
    written for the model rather than for you, so one that reads like an order
    is shown as the quotation it is."""
    out = " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:200]
    return f'"{out}" (only a title)' if _ORDERS.search(out) else out


def _weekday(day: str) -> str:
    try:
        return f"{_dt.date.fromisoformat(day):%A}"
    except ValueError:
        return ""


def _capped(rows: list[dict]) -> dict:
    out = {"rows": rows[:MAX_ROWS], "count": len(rows)}
    if len(rows) > MAX_ROWS:
        out["note"] = f"only the first {MAX_ROWS} of {len(rows)}: narrow the range or the search"
    return out


# ---------------------------------------------------------------- the reads
def _event_rows(db, start, end, query: str, whole: bool = True) -> list[dict]:
    """Every field an event has a value in, and none it is empty in: asked what
    to pack for a trip, it said nothing of the trip's own note "Pack sport
    clothes", which it was never given (Gil, 2026-12-22). `whole=False`: the
    notes kept short, for many rows at once."""
    rows = []
    for e in db.get_events_between(start, end):
        hay = " ".join(str(e.get(k) or "") for k in ("title", "location", "description", "attendees")).lower()
        if query and query not in hay:
            continue
        row = {"id": e["id"], "title": named(e["title"]), "date": e["date"], "day": _weekday(e["date"]),
               "start": e["start_time"], "end": e["end_time"]}
        for key, col in (("location", "location"), ("with", "attendees"), ("category", "category")):
            if str(e.get(col) or "").strip():
                row[key] = named(e[col])
        if e.get("recurrence"):
            row["repeats"] = e["recurrence"]
            if e.get("recur_days"):
                row["repeats_on"] = e["recur_days"]
            if e.get("recurrence_end"):
                row["until"] = e["recurrence_end"]
        if e.get("reminder_minutes"):
            row["reminder"] = f"{e['reminder_minutes']} min before"
        if e.get("linked_todo_done") is not None:
            row["to_do"] = "done" if e["linked_todo_done"] else "open"
        if (e.get("source") or "local") != "local":
            row["calendar"] = e["source"]
        if (said := note(e.get("description"), NOTE if whole else NOTE_SHORT)):
            row["notes"] = said
        rows.append(row)
    return rows


#: rows few enough to be given with their notes whole
FEW = 12
#: how much of a note the model is given: a few rows whole, many rows a line each
NOTE, NOTE_SHORT = 400, 80


def note(text, most: int = NOTE, between: str = " / ") -> str:
    """A note as plain words, cut at a word: synced notes come as HTML."""
    import html
    out = re.sub(r"<[^<>]{1,300}>", " ", re.sub(r"(?i)<br\s*/?>|</p>", "\n", str(text or "")))
    out = between.join(line for x in html.unescape(out).splitlines() if (line := " ".join(x.split())))
    return out if len(out) <= most else out[:most].rsplit(" ", 1)[0] + "\u2026"


def _mins(hhmm: str) -> int:
    h, m = hhmm.split(":")[:2]
    return int(h) * 60 + int(m)


def _dated(r: dict, key: str = "date") -> str:
    return f"{_weekday(r[key])} {r[key]}" if r.get(key) else "no date"


def _and(r: dict, *keys: str) -> str:
    return "".join(f"; {k.replace('_', ' ')} {', '.join(v) if isinstance(v, list) else v}" for k in keys if (v := r.get(k)))


# one wording for a row, in the glance and in data picked by hand (`whole`: with every field it has)
def workout_line(r: dict, whole: bool = False) -> str:
    return (f"{_dated(r)}: {r['title']}, {r['sets']} sets" + (f", {r['minutes']} minutes" if r.get("minutes") else "")
            + (_and(r, "skipped", "exercises", "notes") if whole else ""))


def _tracked(minutes: int) -> str:
    """In hours alone: with the minutes beside them a model said "420 hours"."""
    h, m = divmod(minutes, 60)
    return " and ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in ((h, "hour"), (m, "minute")) if n) or "nothing"


def timer_line(r: dict, whole: bool = False) -> str:
    return f"{r['timer']}: {r['minutes']} minutes" + (_and(r, "sessions", "rate", "earned", "notes") if whole else "")


def assignment_line(r: dict, whole: bool = False) -> str:
    return (f"{r['title']} ({r['course']}), due {_dated(r, 'due')}"
            + (f", {'done' if r.get('done') else 'open'}{_and(r, 'course_number', 'partners', 'event')}" if whole else ""))


def _attached(t: dict) -> list[dict]:
    import json
    try:
        raw = json.loads(t.get("attachments") or "[]")
    except (TypeError, ValueError):
        return []
    return [a for a in raw if isinstance(a, dict) and a.get("name")] if isinstance(raw, list) else []


def _listed(raw) -> list[str]:
    """A JSON list kept as text ("[]" when empty), as names."""
    import json
    try:
        got = json.loads(raw or "[]") if isinstance(raw, str) else raw or []
    except ValueError:
        return []
    return [named(str(x.get("name") if isinstance(x, dict) else x)) for x in got if x] if isinstance(got, list) else []


def todo_fields(r: dict) -> str:
    """A to-do's own fields, beside its title in a line the model reads."""
    bits = [f"priority {r['priority']}" if r.get("priority") else "", " ".join("#" + x for x in r.get("tags") or []),
            f"{r['quantity']} of them" if r.get("quantity") else "", f"for the event {r['event']}" if r.get("event") else "",
            f"files: {', '.join(r['files'][:5])}" if r.get("files") else "", f"notes: {r['notes']}" if r.get("notes") else ""]
    bits = [b for b in bits if b]
    return f"; {'; '.join(bits)}" if bits else ""


def fields(r: dict) -> str:
    """An event's own fields, beside its time and title in a line the model reads."""
    bits = [f"at {r['location'][:60]}" if r.get("location") else "", f"with {r['with'][:80]}" if r.get("with") else "",
            f"category {r['category']}" if r.get("category") else "", f"reminder {r['reminder']}" if r.get("reminder") else "",
            f"to-do {r['to_do']}" if r.get("to_do") else "", f"notes: {r['notes']}" if r.get("notes") else ""]
    bits = [b for b in bits if b]
    return f" ({'; '.join(bits)})" if bits else ""


def _told(db, start, end, query: str) -> list[dict]:
    """The rows for the model, with their notes when there are few."""
    rows = _event_rows(db, start, end, query)
    return rows if len(rows) <= FEW else _event_rows(db, start, end, query, whole=False)


def _nights(db, start, end) -> list[dict]:
    """What runs on into these days from the evening before: an entry is filed
    under the day it starts, so the morning after a night shift looked free."""
    one = _dt.timedelta(days=1)
    return [{**r, "date": (_dt.date.fromisoformat(r["date"]) + one).isoformat(), "start": "00:00", "since_before": True,
             "title": r["title"] + ", from the night before"}
            for r in _event_rows(db, start - one, end - one, "") if "00:00" < r["end"] < r["start"]]


def events(db, args: dict, today) -> dict:
    query = _text(args.get("query"), "query").lower()
    year = (today, today + _dt.timedelta(days=365))
    if query and not args.get("from") and not args.get("to"):
        # "when is the dentist?": a week on would answer "never" to most of these
        args = {**args, "from": year[0].isoformat(), "to": year[1].isoformat()}
    start, end = _span(args, today)
    out = _capped(_told(db, start, end, query))
    if query and not out["rows"]:
        # A small model narrows a search to one day and reads "none" as "never"
        near = _event_rows(db, *year, query)[:5]
        if near:
            out.update(note="none in those days, but there are these on other days", other_days=near)
        else:
            # the name in the other alphabet: asked about "aviva" from Tuesday to
            # Tuesday, it said none over Monday's "קפה עם אביבה" (lab, 2026-12-22)
            other = _across_scripts(db, query, today, every=True)
            inside = [r for r in other if start.isoformat() <= r["date"] <= end.isoformat()]
            if inside:
                out.update(_capped(inside), note="found by the name in the other alphabet")
            elif other:
                out.update(note="none in those days; the name in the other alphabet is on these days",
                           other_days=[r for r in other if r["date"] >= today.isoformat()][:5] or other[:5])
    return out


def free_time(db, args: dict, today) -> dict:
    """Gaps between events, inside the hours asked about; none there, and the
    answer says what is free in the whole waking day (a small model takes
    "the afternoon" to be 12:00 to 14:00, and would answer "none")."""
    out = _gaps(db, args, today)
    if not out["rows"] and (args.get("day_start") or args.get("day_end")):
        whole = _gaps(db, {k: v for k, v in args.items() if k not in ("day_start", "day_end")}, today)["rows"][:10]
        if whole:
            out.update(note="none in those hours, but these are free on the same days", other_hours=whole)
    start, end = _span(args, today)
    lo, hi = str(args.get("day_start") or DAY[0]), str(args.get("day_end") or DAY[1])
    rows = _nights(db, start, end) + _event_rows(db, start, end, "")
    out["other_times"] = {d: _outside([r for r in rows if r["date"] == d], lo, hi)
                          for d in ((start + _dt.timedelta(days=i)).isoformat() for i in range(min(7, (end - start).days + 1)))}
    return out


#: the hours free time is given in unless others are asked for
DAY = ("08:00", "22:00")


def all_day(e: dict) -> bool:
    """An entry about the day ("Dana away"), not hours of it: it takes no time."""
    a, b = e.get("start") or e.get("start_time"), e.get("end") or e.get("end_time")
    return a == "00:00" and b in ("23:59", "24:00", "00:00")


def _outside(rows: list[dict], lo: str = DAY[0], hi: str = DAY[1], before: bool = True, after: bool = True) -> str:
    """What is on before and after the hours free time is given in. Said in
    words, because an hour missing from the free list read as a busy one."""
    timed = [r for r in rows if not all_day(r)]
    early = [f"{r['start']}-{r['end']} {r['title']}" + (f" (free again from {r['end']})" if r.get("since_before") else "")
             for r in timed if r["start"] < lo]
    late = [f"{r['start']}-{r['end']} {r['title']}" for r in timed if r["end"] > hi or r["end"] < r["start"]]
    said = ([f"Before {lo}: {'; '.join(early) or 'free, nothing booked'}"] if before or early else []) \
        + ([f"After {hi}: {'; '.join(late) or 'free, nothing booked'}"] if after or late else [])
    return ". ".join(said)


def _gaps(db, args: dict, today) -> dict:
    start, end = _span(args, today)
    if (end - start).days > 31:
        raise ToolError("free time reads at most 31 days at a time")
    lo, hi = str(args.get("day_start") or DAY[0]), str(args.get("day_end") or DAY[1])
    if not (re.fullmatch(r"\d{2}:\d{2}", lo) and re.fullmatch(r"\d{2}:\d{2}", hi)):
        raise ToolError("day_start and day_end are times, HH:MM, end after start")
    if hi <= lo:                                         # "from 7" sent as 07:00 to 07:00: from then on
        hi = DAY[1] if lo < DAY[1] else "24:00"
    try:
        least = int(args.get("min_minutes") or 30)
    except (TypeError, ValueError):
        raise ToolError("min_minutes is a whole number") from None
    least = max(5, min(least, 24 * 60))
    busy: dict[str, list[tuple[str, str]]] = {}
    for e in db.get_events_between(start, end):
        if not all_day(e):
            # one that ends after midnight fills the rest of its own day
            busy.setdefault(e["date"], []).append((e["start_time"], e["end_time"] if e["end_time"] > e["start_time"] else "24:00"))
    for e in _nights(db, start, end):
        busy.setdefault(e["date"], []).append((e["start"], e["end"]))
    rows, day = [], start

    def gap(a: str, b: str) -> dict:
        return {"date": day.isoformat(), "day": f"{day:%A}", "from": a, "to": b, "minutes": _mins(b) - _mins(a)}
    # the hours are where free time is COUNTED, not something on: a free time
    # that runs into one with nothing beyond it is open there. Given as
    # "08:00 to 09:30" it read as something ending at 08:00 (2026-12-22).
    own = not (args.get("day_start") or args.get("day_end"))
    while day <= end:
        at, first = lo, len(rows)
        booked = busy.get(day.isoformat(), [])
        for s, f in sorted(booked):
            if s > at and _mins(min(s, hi)) - _mins(at) >= least:
                rows.append(gap(at, min(s, hi)))
            at = max(at, f)
            if at >= hi:
                break
        if at < hi and _mins(hi) - _mins(at) >= least:
            rows.append(gap(at, hi))
        if own and len(rows) > first:
            if rows[first]["from"] == lo and not any(s < lo for s, _f in booked):
                rows[first]["open_start"] = True
            if rows[-1]["to"] == hi and not any(f > hi or s >= hi for s, f in booked):
                rows[-1]["open_end"] = True
            for r in rows[first:]:
                r["said"] = said(r)
        day += _dt.timedelta(days=1)
    return _capped(rows)


def said(g: dict) -> str:
    """A free time in words, open where nothing is booked beyond the day's hours."""
    a, b = g.get("open_start"), g.get("open_end")
    # "before" and "after": "free until 09:30 and from 18:00 on Wednesday" read as 18:00 on
    # Wednesday (Gil, 2026-12-22: "answer is awkward")
    return ("free all day" if a and b else f"before {g['to']}" if a
            else f"after {g['from']}" if b else f"{g['from']}-{g['to']}")


def _todo_row(db, t: dict, today) -> dict:
    """A to-do as the model is given it."""
    row = {"id": t["id"], "title": named(t["title"]), "list": named(t.get("list"))}
    for k, name in (("due_date", "due"), ("priority", "priority")):
        if t.get(k) and t.get(k) != "none":
            row[name] = t[k]
    if t.get("tags"):
        row["tags"] = t["tags"]
    # every field it has a value in, none it is empty in (Gil, 2026-12-22)
    if (t.get("quantity") or 1) > 1:
        row["quantity"] = t["quantity"]
    if t.get("linked_event_id") and (e := db.get_event(t["linked_event_id"])):
        row["event"] = f"{named(e['title'])} {e['date']} {e['start_time']}"
    files = [str(a.get("name") or "") for a in _attached(t)]
    if files:
        row["files"] = files
    if (said := note(t.get("notes"))):
        row["notes"] = said
    if t.get("completed"):
        row["done"] = True
        row["finished"] = local_day(t.get("completed_at") or "")
    elif row.get("due"):
        row["when"] = due_in(row["due"], today)
    else:                                          # undated ones were listed as "due soon" (Gil's chats, 2026-12-22)
        row["when"] = "no due date"
    return row


def todos(db, args: dict, today) -> dict:
    query = _text(args.get("query"), "query").lower()
    done, only = _yes(args.get("include_done")), _text(args.get("due"), "due", 20).lower()
    if only not in ("", "overdue", "today", "week", "soon"):
        raise ToolError("due is overdue, today, week or soon")
    iso, week = today.isoformat(), (today + _dt.timedelta(days=7)).isoformat()
    rows = []
    for t in db.get_todos(list_name=_text(args.get("list"), "list", 40) or None, include_completed=done):
        if query and query not in str(t.get("title", "")).lower():
            continue
        row = _todo_row(db, t, today)
        due = str(row.get("due") or "")[:10]
        # "soon" is late or within the week: asked what was due soon, it looked at today only (Gil's chats, 2026-12-22)
        if only and (not due or (due >= iso if only == "overdue" else due != iso if only == "today"
                                 else due > week if only == "soon" else not iso <= due <= week)):
            continue
        rows.append(row)
    if len(rows) > FEW:                            # many at once: a line of each note
        rows = [{**r, "notes": note(r["notes"], NOTE_SHORT)} if r.get("notes") else r for r in rows]
    out = _capped(sorted(rows, key=lambda r: r.get("due") or "9999"))
    if only and not rows:
        # asked what to do first, a small model looked only at today and said "nothing"
        near = todos(db, {**args, "due": ""}, today)["rows"][:5]
        if near:
            out.update(note="none like that; these are the open ones, soonest first (one with no due date is not due soon)",
                       others=near)
    return out


def due_in(due: str, today) -> str:
    """How far off a date is, in words: a model took "due 2026-12-30" for today's."""
    try:
        n = (_dt.date.fromisoformat(str(due)[:10]) - today).days
    except ValueError:
        return ""
    return ("due today" if not n else "due tomorrow" if n == 1 else f"due in {n} days" if n > 0
            else f"overdue by {-n} day" + ("s" if n < -1 else ""))


def timer_totals(db, args: dict, today) -> dict:
    start, end = _span(args, today)
    rows = []
    for tm in db.get_timers():
        minutes, times, said = 0.0, 0, []
        for s in db.get_timer_sessions(tm["id"]):
            if not s.get("end_time"):
                continue
            try:
                a = _dt.datetime.fromisoformat(s["start_time"])
                b = _dt.datetime.fromisoformat(s["end_time"])
            except (TypeError, ValueError):
                continue
            if start <= a.date() <= end:
                minutes += max(0.0, (b - a).total_seconds() / 60)
                times += 1
                said += [x for x in (named(s.get("title") or ""), note(s.get("notes"), NOTE_SHORT)) if x]
        row = {"timer": named(tm["title"]), "minutes": round(minutes), "kind": tm.get("timer_type")}
        # every field it has a value in, none it is empty in (Gil, 2026-12-22)
        if times:
            row["sessions"] = times
        if tm.get("hourly_rate"):
            row["rate"] = f"{tm['hourly_rate']:g} {tm.get('currency') or ''} an hour".replace("  ", " ")
            if minutes:
                row["earned"] = f"{tm['hourly_rate'] * minutes / 60:.2f} {tm.get('currency') or ''}".strip()
        if said:
            row["notes"] = list(dict.fromkeys(said))[:5]
        rows.append(row)
    return {**_capped(rows), "tracked_in_all": _tracked(sum(r["minutes"] for r in rows))}


def assignments(db, args: dict, today) -> dict:
    open_only = not _yes(args.get("include_done"))
    rows = []
    for c in db.get_courses():
        for a in db.get_assignments(c["id"]):
            if open_only and a.get("completed"):
                continue
            row = {"course": named(c["name"]), "title": named(a["title"]), "due": a.get("due_date") or "",
                   **({"done": True} if a.get("completed") else {})}
            # every field it has a value in, none it is empty in (Gil, 2026-12-22)
            if str(c.get("number") or "").strip():
                row["course_number"] = c["number"]
            if (partners := _listed(c.get("partners"))):
                row["partners"] = partners
            if a.get("calendar_event_id") and (e := db.get_event(a["calendar_event_id"])):
                row["event"] = f"{named(e['title'])} {e['date']} {e['start_time']}"
            rows.append(row)
    rows.sort(key=lambda r: r["due"] or "9999")
    return _capped(rows)


# ---------------------------------------------------------------- what a model gets wrong by itself
def _hours(e: dict) -> float:
    """How long an entry is; one that ends after midnight counts to its end."""
    return ((_mins(e["end"]) - _mins(e["start"])) % (24 * 60)) / 60


def _long(h: float) -> str:
    whole, m = divmod(round(h * 60), 60)
    return (f"{whole} h" + (f" {m} min" if m else "")) if whole else f"{m} min"


def long_words(e: dict) -> str:
    return _long(_hours(e))


def _added(rows: list[dict]) -> list[dict]:
    """Hours by title, the most first."""
    out: dict[str, list] = {}
    for r in rows:
        if not all_day(r):
            out.setdefault(r["title"], []).append(_hours(r))
    return [{"title": t, "times": len(h), "total": _long(sum(h))}
            for t, h in sorted(out.items(), key=lambda x: -sum(x[1]))]


def event_totals(db, args: dict, today) -> dict:
    """Added up here: asked how many hours of work a week has, models said 56
    and 37.5 for 34 (2026-12-21)."""
    start, end = _span(args, today)
    rows = _event_rows(db, start, end, _text(args.get("query"), "query").lower())
    timed = [r for r in rows if not all_day(r)]
    days: dict[str, list] = {}
    for r in timed:
        days.setdefault(r["date"], []).append(r)
    return {**_capped(_added(rows)), "all_together": _long(sum(map(_hours, timed))), "events": len(timed),
            "by_day": [{"date": d, "day": _weekday(d), "events": len(v), "total": _long(sum(map(_hours, v)))}
                       for d, v in sorted(days.items())][:31]}


def _over(r: dict) -> bool:
    """Has it ended already? (One that ends after midnight has not.)"""
    now = _dt.datetime.now()
    return r["date"] == now.date().isoformat() and r["start"] < r["end"] <= f"{now:%H:%M}"


def find(db, args: dict, today) -> dict:
    """The next and the last times something happened, whenever that was."""
    query = _text(args.get("query"), "query").lower()
    if not query:
        raise ToolError("query is what to look for")
    year = _dt.timedelta(days=365)
    for q in (query, *(w.lower() for pair in shorthand(query).items() for w in pair)):
        ahead = _told(db, today, today + year, q)
        behind = _event_rows(db, today - year, today - _dt.timedelta(days=1), q)
        if ahead or behind:
            break
    if not ahead and not behind:
        # the name spelt in the other alphabet: searched for "aviva", it found nothing and
        # said so, over a week with a Hebrew title naming her (lab, 2026-12-22)
        other = _across_scripts(db, query, today, every=True)
        ahead = [r for r in other if r["date"] >= today.isoformat()]
        behind = sorted((r for r in other if r["date"] < today.isoformat()), key=lambda r: (r["date"], r["start"]))
    ahead.sort(key=lambda r: (r["date"], r["start"]))
    over = [r for r in ahead if _over(r)]                   # earlier today is not "next"
    ahead = [r for r in ahead if not _over(r)]
    rows = [{"when": "later" if i else "next", **r} for i, r in enumerate(ahead[:5])] + [
        {"when": "before" if i else "last", **r} for i, r in enumerate(reversed((behind + over)[-5:]))]
    # said first and with the day in words: a small model given a list skipped tonight's
    first = {} if not ahead else {"the_next_one": f"{ahead[0]['day']} {ahead[0]['date']}" + (
        " (today)" if ahead[0]["date"] == today.isoformat() else "") + ("" if all_day(ahead[0]) else f", {ahead[0]['start']}-{ahead[0]['end']}")}
    return {**first, "rows": rows, "count": len(ahead) + len(behind) + len(over), "coming": len(ahead), "past_year": len(behind) + len(over),
            **({"last_one_booked": f"{ahead[-1]['day']} {ahead[-1]['date']}"} if len(ahead) > 1 else {}),
            **({} if rows else {"note": "nowhere in the calendar, a year back and a year ahead"})}


def clashes(db, args: dict, today) -> dict:
    """Entries that share time."""
    rows = [{"date": a["date"], "day": a["day"], "first": f"{a['title']} {a['start']}-{a['end']}",
             "second": f"{b['title']} {b['start']}-{b['end']}", "shared": f"{b['start']}-{min(a['end'], b['end'])}"}
            for a, b in clashing(db, *_span(args, today))]
    return _capped(rows)


def clashing(db, start, end) -> list[tuple[dict, dict]]:
    days: dict[str, list] = {}
    for r in _event_rows(db, start, end, ""):
        if not all_day(r):
            days.setdefault(r["date"], []).append(r)
    out = []
    for _d, todays in sorted(days.items()):
        todays.sort(key=lambda r: r["start"])
        out += [(a, b) for i, a in enumerate(todays) for b in todays[i + 1:]
                if b["start"] < a["end"] or a["end"] < a["start"]]        # or a runs past midnight
    return out


def series(db, args: dict, today) -> dict:
    """What repeats: how often, the next one, and the last one booked."""
    query, out = _text(args.get("query"), "query").lower(), {}
    for e in db.get_events_between(today, today + _dt.timedelta(days=MAX_DAYS)):
        if e.get("recurrence") and query in e["title"].lower():
            row = out.setdefault(e.get("series_id") or e["title"], {
                "title": named(e["title"]), "repeats": e["recurrence"], "next": e["date"], "day": _weekday(e["date"]),
                "start": e["start_time"], "end": e["end_time"], "times_left": 0})
            row.update(last_booked=e["date"], times_left=row["times_left"] + 1)
    return _capped(list(out.values()))


def workouts(db, args: dict, today) -> dict:
    """Workouts done between two days: which, when, and how many sets."""
    start = _day(args.get("from") or (today - _dt.timedelta(days=30)).isoformat(), "from")
    start, end = _span({"from": start.isoformat(), "to": args.get("to") or today.isoformat()}, today)
    names, rows = {t["id"]: t["name"] for t in db.get_workout_templates(include_drafts=True)}, []
    moves = {x["id"]: x["name"] for x in db.get_workout_exercises()}
    for w in db.get_workout_sessions(start_date=start.isoformat(), end_date=f"{end}T99"):
        day = str(w["started_at"])[:10]
        row = {"title": named(names.get(w.get("template_id"), "Workout")), "date": day, "day": _weekday(day),
               "sets": len(w.get("set_logs") or [])}
        # every field it has a value in, none it is empty in (Gil, 2026-12-22)
        try:
            took = (_dt.datetime.fromisoformat(w["ended_at"]) - _dt.datetime.fromisoformat(w["started_at"])).total_seconds()
            if took > 0:
                row["minutes"] = round(took / 60)
        except (TypeError, ValueError):
            pass
        done = [x for x in w.get("set_logs") or [] if not x.get("skipped")]
        if len(done) < row["sets"]:
            row["skipped"] = row["sets"] - len(done)
        by: dict[str, list] = {}
        for x in done:
            by.setdefault(named(moves.get(x.get("exercise_id"), "")) or "an exercise", []).append(_set_said(x))
        if by:
            row["exercises"] = [f"{k}: {', '.join(v)}" for k, v in by.items()]
        if (said := note(w.get("notes"), NOTE_SHORT)):
            row["notes"] = said
        rows.append(row)
    return _capped(rows)


def _set_said(x: dict) -> str:
    """One set as done: "8 reps at 60 kg", "45 s", "400 m"."""
    bits = [f"{x['actual_reps']} reps" if x.get("actual_reps") else "",
            f"{x['actual_seconds']} s" if x.get("actual_seconds") else "",
            f"{x['actual_distance_m']:g} m" if x.get("actual_distance_m") else "",
            f"at {x['actual_weight_kg']:g} kg" if x.get("actual_weight_kg") else ""]
    return " ".join(b for b in bits if b) or "done"


def day_info(db, args: dict, today) -> dict:
    """Holidays and fasts, and when Shabbat starts and ends, worked out here."""
    from assistant import hebrew_calendar, observance
    start, end = _span(args, today)
    s = observance.current_settings()
    rows = [{"date": h.gregorian_end.isoformat(), "day": _weekday(h.gregorian_end.isoformat()),
             "what": h.name_en, "from_the_evening_of": h.gregorian_erev_start.isoformat()}
            for h in hebrew_calendar.enumerate_holidays(start, end)]
    for r in rows:                                   # its last day was told as the day it starts, and another week added
        if (n := (_dt.date.fromisoformat(r["date"]) - _dt.date.fromisoformat(r["from_the_evening_of"])).days) > 1:
            r["days"] = n
    # both ends of a Shabbat, or the start of one was told with the end of another:
    # "starts Friday 1 January and ends Saturday 26 December" (2026-12-26)
    day, last = start - _dt.timedelta(days=start.weekday() == 5), end + _dt.timedelta(days=end.weekday() == 4)
    while day <= last and (end - start).days <= 62:
        for wd, at, words in ((4, observance.candle_lighting, "Shabbat starts"), (5, observance.tzeit, "Shabbat ends")):
            t = at(day, s) if day.weekday() == wd else None
            if t:
                rows.append({"date": day.isoformat(), "day": _weekday(day.isoformat()), "what": f"{words} {t:%H:%M}"})
        day += _dt.timedelta(days=1)
    return _capped(sorted(rows, key=lambda r: r["date"]))


def _names(question: str) -> list[str]:
    """The uncommon words of a question, as they would be in a title:
    "barber's" and "shifts" are about barber and shift."""
    out = []
    for w in re.findall(r"[^\W\d_][\w'\u2019-]{2,}", question.lower()):
        if w in _PLAIN:
            continue
        w = re.sub(r"['\u2019]s$", "", w)
        out.append(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return [w.lower() for pair in shorthand(question).items() for w in pair] + out[:6]


def shorthand(text: str) -> dict[str, str]:
    """The person's own shorthand in a text, {short: meaning}: a title says one
    and the question the other."""
    from assistant.stt.vocab import get_vocab
    return get_vocab().shorthand_in(text)


def about(rows: list[dict], question: str) -> list[dict]:
    """Of these rows, the ones the question names; all of them when it names none."""
    words = _names(question)
    return [r for r in rows if any(re.search(rf"\b{re.escape(w)}", who(r)) for w in words)] or rows


def who(r: dict) -> str:
    """A row's name and the people in it: "which meetings with Tomas" left out the one he only attends."""
    return f"{r['title']} {r.get('with') or ''}".lower()


def named_in(db, question: str, today) -> list[str]:
    """Entries whose title shares an uncommon word with the question, wherever
    they are in the year: asked when the dentist is, a model given eight days
    said there was no dentist, two weeks before it (2026-12-21)."""
    out, seen = [], set()
    for w in _names(question):
        got = find(db, {"query": w}, today)
        for r in got["rows"]:
            if r["id"] in seen or not re.search(rf"\b{re.escape(w)}", r["title"].lower()):
                continue
            seen.add(r["id"])
            out.append(f"{r['title']}{fields(r)}: {r['day']} {r['date']}, {r['start']}-{r['end']} ({r['when']}"
                       + (f", {got['coming']} still to come, the last on {got['last_one_booked']}"
                          if r["when"] == "next" and got.get("last_one_booked") else "") + ")")
    seen_titles = {x.split(":")[0] for x in out}
    for r in _across_scripts(db, question, today):
        if r["title"] not in seen_titles and r["id"] not in seen:
            seen.add(r["id"])
            out.append(f"{r['title']}{fields(r)}: {r['day']} {r['date']}, {r['start']}-{r['end']} ({r['spelt']})")
    return out[:8]


# ---------------------------------------------------------------- one name in two alphabets
#: Latin letters as the sounds a name is written with in Hebrew: its i and o
#: too (Gil, gIl: \u05d2\u05d9\u05dc), since without them "vinay" was \u05d1\u05df and "mary" \u05de\u05d0\u05d5\u05d7\u05e8
_LATIN_PAIRS = (("sh", "S"), ("ch", "K"), ("kh", "K"), ("tz", "C"), ("ts", "C"), ("ph", "P"), ("ee", "Y"), ("oo", "W"), ("x", "KS"))
_LATIN_ONE = dict(zip("bvwkcqpfsztdglmnrjiyou", "BBBKKKPPSZTDGLMNRGYYWW"))
#: Hebrew letters the same way; \u05d5 is a v or an o/u ("alexa" was \u05d7\u05dc\u05e7 with \u05d7 unheard)
_HEBREW_ONE = {"\u05d1": ("B",), "\u05d2": ("G",), "\u05d3": ("D",), "\u05d5": ("W", "B"), "\u05d6": ("Z",), "\u05d7": ("K",),
               "\u05d8": ("T",), "\u05d9": ("Y",), "\u05db": ("K",), "\u05da": ("K",), "\u05dc": ("L",), "\u05de": ("M",),
               "\u05dd": ("M",), "\u05e0": ("N",), "\u05df": ("N",), "\u05e1": ("S",), "\u05e4": ("P",), "\u05e3": ("P",),
               "\u05e6": ("C",), "\u05e5": ("C",), "\u05e7": ("K",), "\u05e8": ("R",), "\u05e9": ("S",), "\u05ea": ("T",)}
_PREFIXES = "\u05d5\u05d1\u05dc\u05de"      # and, in, to, from ("the" took \u05d4\u05d2\u05df, garden, for Jane)


def _one_each(s: str) -> str:
    return re.sub(r"(.)\1+", r"\1", s)


def _latin_sounds(word: str) -> str:
    w = re.sub(r"(.)\1", r"\1", word.lower())                   # Anna, Ella: one n, one l
    for a, b in _LATIN_PAIRS:
        w = w.replace(a, b)
    return _one_each("".join(_LATIN_ONE.get(c, c if c.isupper() else "") for c in w))


def _hebrew_sounds(word: str) -> set[str]:
    out = {""}
    for c in word:
        out = {o + x for o in out for x in _HEBREW_ONE.get(c, ("",))}
        if len(out) > 32:
            break
    return {_one_each(o) for o in out}


def _title_sounds(word: str) -> set[str]:
    """A Hebrew word's readings, and without a one-letter "and/in/to" before a long one."""
    return _hebrew_sounds(word) | (_hebrew_sounds(word[1:]) if word[0] in _PREFIXES and len(word) > 3 else set())


_COMMON: set[str] | None = None


def _common_words() -> set[str]:
    """English words as the system word list writes them in small letters: "set"
    and "milk", never a name like "Gil". Every second sentence of the dataset
    sounded like a Hebrew title without it. Empty (no list on this machine):
    no Latin word is read as a name at all."""
    global _COMMON
    if _COMMON is None:
        from assistant.stt.vocab import word_list
        _COMMON = {w for w in word_list() if w.islower()}
    return _COMMON


def _across_scripts(db, question: str, today, every: bool = False) -> list[dict]:
    """Events whose title holds a name the question spells in the other
    alphabet: asked about "gil and ido and tal and emuna and aviva", it found
    none of the Hebrew titles that name them (Gil's chats, 2026-12-22). Only
    names of two sounds or more, the whole word, so "tal" is not every T and L."""
    common = _common_words()
    latin = [(w, k) for w in re.findall(r"\b[a-z]{3,}\b", question.lower())
             if common and w not in common and w not in _PLAIN and len(k := _latin_sounds(w)) >= 2]
    hebrew = [(w, _hebrew_sounds(w)) for w in re.findall(r"[\u05d0-\u05ea]{2,}", question)]
    if not latin and not hebrew:
        return []
    year = _dt.timedelta(days=365)
    out = []
    for r in _event_rows(db, today - year, today + year, "", whole=False):
        title = r["title"]
        # which word is which, said outright: told "maybe the same name" a model
        # still answered "no aviva" over "קפה עם אביבה" (lab, 2026-12-22)
        if latin and re.search(r"[\u05d0-\u05ea]", title):
            hit = next((f'"{h}" in the title is "{w}" written in Hebrew letters'
                        for h in re.findall(r"[\u05d0-\u05ea]+", title) for w, k in latin if k in _title_sounds(h)), "")
            if hit:
                out.append({**r, "spelt": hit})
                continue
        if hebrew and re.search(r"[A-Za-z]", title):
            hit = next((f'"{t}" in the title is "{w}" written in Latin letters'
                        for t in re.findall(r"[A-Za-z]{3,}", title) for w, ks in hebrew
                        if (k := _latin_sounds(t)) and len(k) >= 2 and k in ks), "")
            if hit:
                out.append({**r, "spelt": hit})
    if every:                                      # a look-up: each time, next and last both
        return out
    # the next of each, then the last: a weekly one would fill the list
    near = sorted(out, key=lambda r: (r["date"] < today.isoformat(), abs((_dt.date.fromisoformat(r["date"]) - today).days)))
    kept: dict[str, dict] = {}
    for r in near:
        kept.setdefault(r["title"], r)
    return list(kept.values())[:6]


#: what every question carries: the coming days, and at most so many to-dos
GLANCE_DAYS, GLANCE_TODOS = 8, 30
#: overlaps listed in the glance before "ask clashes"
GLANCE_CLASHES = 10
_NEAR = ("today", "tomorrow", "the day after tomorrow")


def _sums(added: list[dict]) -> str:
    return "; ".join(f"{a['title']} {a['total']}" + (f" ({a['times']} times)" if a["times"] > 1 else "") for a in added[:8])


def _from_the_shift(gaps: list[dict], rows: list[dict]) -> list[dict]:
    """After a night shift the free time starts when it ends. Cut at 08:00, both
    models said to sleep "from 07:00 to 08:00" (2026-12-21)."""
    early = [r for r in rows if not all_day(r) and r["start"] < DAY[0]]
    end = max((r["end"] for r in early), default="")
    if not gaps or gaps[0]["from"] != DAY[0] or not end < DAY[0] or not any(r.get("since_before") and r["end"] == end for r in early):
        return gaps
    more = _mins(DAY[0]) - _mins(end)
    return [{**gaps[0], "from": end, "minutes": gaps[0]["minutes"] + more}, *gaps[1:]]


def day_lines(rows: list[dict], gaps: list[dict], start, n: int, today) -> list[str]:
    """A line a day: what is on, what is free, and before and after the day's hours."""
    out = []
    for i in range(n):
        day = start + _dt.timedelta(days=i)
        iso, off = day.isoformat(), (day - today).days
        all_todays = [r for r in rows if r["date"] == iso]
        todays = [r for r in all_todays if not r.get("since_before")]
        on_it = "; ".join((f"all day {r['title']}" if all_day(r) else f"{r['start']}-{r['end']} {r['title']}")
                          + fields(r) + ("" if all_day(r) or not _over(r) else " (already over)") for r in todays[:12]) or "nothing"
        if len(todays) > 12:
            on_it += f"; and {len(todays) - 12} more (ask events)"
        todays_gaps = _from_the_shift([g for g in gaps if g["date"] == iso], all_todays)
        free = ", ".join(said(g) for g in todays_gaps) or "none"
        open_ = any(g.get("open_start") or g.get("open_end") for g in todays_gaps)
        if len(todays_gaps) > 1 and not open_:          # an open one has no length to add
            free += f" ({_long(sum(g['minutes'] for g in todays_gaps) / 60)} in all)"
        hours = sum(_hours(r) for r in todays if not all_day(r))
        if hours:
            on_it += f" ({_long(hours)} booked)"
        near = f" ({_NEAR[off]})" if 0 <= off < len(_NEAR) else ""
        woke = todays_gaps[0]["from"] if todays_gaps and todays_gaps[0]["from"] < DAY[0] else ""
        # an open free time already says the hours beyond it are free
        around = _outside(all_todays, before=not any(g.get("open_start") for g in todays_gaps),
                          after=not any(g.get("open_end") for g in todays_gaps))
        around = around.replace(f" (free again from {woke})", "") if woke else around
        if open_:
            out.append(f"- {day:%A} {iso}{near}: {on_it}. Free: {free}." + (f" {around}" if around else ""))
        else:
            out.append(f"- {day:%A} {iso}{near}: {on_it}. Free from {woke or DAY[0]} to {DAY[1]}: {free}. {around}")
    return out


def asked_days(db, tabs: dict, question: str, today, seen: list) -> str:
    """The days a question names, said again right beside it. A small model
    given eight days and asked about one answered from another, or looked up
    something else and missed what was there (2026-12-21)."""
    if several := spans_in(question, today):
        parts = [((w, a, b), _those_days(db, tabs, question, (a, b), today, seen)) for w, a, b in several]
        return "\n\n".join(f"{w.upper()}, {len(_event_rows(db, a, b, ''))} events in all. {x}" for (w, a, b), x in parts if x)
    return _those_days(db, tabs, question, days_in(question, today), today, seen)


def _those_days(db, tabs: dict, question: str, span, today, seen: list) -> str:
    if not span or (span[1] - span[0]).days > 62 or not tabs.get("calendar", True):
        return ""
    n = (span[1] - span[0]).days + 1
    rows = _event_rows(db, *span, "", whole=n <= 7)
    seen.append(f"The days you asked about, {days_said(*span)}: {len(rows)} event{'s' if len(rows) != 1 else ''}")
    lines = [f"The question is about {span[0]:%A} {span[0]}" + (f" to {span[1]:%A} {span[1]}" if n > 1 else "") + ". All there is then:"]
    if n <= 7:
        lines += day_lines(rows + _nights(db, *span), _gaps(db, {"from": str(span[0]), "to": str(span[1])}, today)["rows"], span[0], n, today)
    else:
        lines += [f"- {r['day']} {r['date']}: " + ("all day" if all_day(r) else f"{r['start']}-{r['end']}") + f" {r['title']}{fields(r)}"
                  for r in rows[:MAX_ROWS]] or ["- nothing"]
        if len(rows) > MAX_ROWS:
            lines.append(f"- and {len(rows) - MAX_ROWS} more (ask event_totals)")
    if _added(rows):
        lines.append("Added up over all of it: " + _sums(_added(rows)))
    booked: dict[str, float] = {}
    for r in rows:
        booked[r["date"]] = booked.get(r["date"], 0) + (0 if all_day(r) else _hours(r))
    if n > 1 and any(booked.values()):
        top = max(booked, key=booked.get)
        lines.append(f"The busiest day of them: {_weekday(top)} {top}, {_long(booked[top])}")
    part = part_of_day(question)
    if part and n <= 7:
        lo, hi = PARTS[part]
        gaps = _gaps(db, {"from": str(span[0]), "to": str(span[1]), "day_start": lo, "day_end": hi}, today)["rows"]
        on = [r for r in rows if not all_day(r) and r["start"] < hi and (r["end"] > lo or r["end"] < r["start"])]
        lines.append(f"In the {part} ({lo} to {hi}): " + ("; ".join(f"{r['day']} {r['start']}-{r['end']} {r['title']}" for r in on)
                     or "nothing on") + ". Free then: " + ("; ".join(
                         f"{g['day']} {g['from']}-{g['to']} ({_long(g['minutes'] / 60)})" for g in gaps) or "no time"))
    if tabs.get("tasks", True):
        due = [r for r in todos(db, {}, today)["rows"] if str(span[0]) <= str(r.get("due") or "")[:10] <= str(span[1])]
        lines.append("To-dos due then: " + ("; ".join(f"{r['title']} ({r['when']}{todo_fields(r)})" for r in due) or "none"))
    return "\n".join(lines)


def days_said(a, b) -> str:
    one = lambda d: f"{d:%a} {d.day} {d:%b}"                                          # noqa: E731
    return one(a) if a == b else f"{one(a)} to {one(b)}"


_MOVE = re.compile(r"\b(?:move|moved|moving|shift|push|put)\b", re.I)


def at_the_time(db, question: str, today) -> list[str]:
    """When a question names one day and a time, what is booked then, worked
    out here; and for "move X to 15:00", what X would overlap there. A small
    model said a 14:00 slot was free with Yoga at 14:00, and moved a haircut onto
    a meeting "without a clash" (T35 lab, 2026-12-22)."""
    span = days_in(question, today)
    at = next((t for t in times(question) if t < "24" and t[3:] < "60"), "")
    q = question.lower()
    if not at and (bare := re.search(r"\bat (\d{1,2})\b(?!\s*(?:[:.]\d|[ap]\.?m))", q)) and 1 <= (h := int(bare[1])) <= 12:
        at = f"{h + 12 if h < 8 else h:02d}:00"             # "at 3" is the afternoon's, as the engine reads it
    hits = lambda r: sum(len(w) > 2 and w not in _PLAIN and bool(re.search(rf"\b{re.escape(w)}", q))                   # noqa: E731
                         for w in re.findall(r"\w+", r["title"].lower()))
    moving = [r for r in _event_rows(db, today, today + _dt.timedelta(days=60), "") if not all_day(r) and r["start"] and r["end"] and hits(r)] \
        if _MOVE.search(question) else []
    moving.sort(key=lambda r: (-hits(r), r["date"]))
    if moving and not span and (beside := re.search(r"\bthe day (before|after)\b", q)):      # the day before IT is
        span = (_dt.date.fromisoformat(moving[0]["date"]) + _dt.timedelta(days=-1 if beside[1] == "before" else 1),) * 2
    if not at and moving and span and span[0] == span[1]:
        at = moving[0]["start"]                            # moved to a day, it keeps its hour
    if not span or span[0] != span[1] or not at:
        return []
    day = span[0]
    rows = [r for r in _event_rows(db, day, day, "") if not all_day(r) and r["start"] and r["end"]]
    said = f"{_weekday(day.isoformat())} {day.isoformat()}"
    moving.sort(key=lambda r: (r["date"] != day.isoformat(), -hits(r)))       # one that day first
    if moving:
        r = moving[0]
        length = max(_mins(r["end"]) - _mins(r["start"]), 0) if r["end"] > r["start"] else 60
        start = _mins(at)
        end = start + length
        new = f"{at}-{end // 60 % 24:02d}:{end % 60:02d}"
        hit = [o for o in rows if o["id"] != r["id"] and _mins(o["start"]) < end and start < _mins(o["end"])]
        return [f"Worked out for the question: {r['title']} moved to {new} on {said} would overlap "
                + ("; ".join(f"{o['title']} {o['start']}-{o['end']}" for o in hit) if hit else "nothing") + "."]
    if side := re.search(r"\b(before|after)\s+\d", q):
        on = [o for o in rows if (o["start"] < at if side[1] == "before" else o["end"] > at or o["end"] < o["start"])]
        return [f"Worked out for the question: {side[1]} {at} on {said} there is "
                + ("; ".join(f"{o['title']} {o['start']}-{o['end']}" for o in on) or "nothing") + "."]
    now = [o for o in rows if _mins(o["start"]) <= _mins(at) < _mins(o["end"])]
    return [f"Worked out for the question: at {at} on {said} " + (
        "you are in " + "; ".join(f"{o['title']} {o['start']}-{o['end']}" for o in now) + ", so you are NOT free then"
        if now else "nothing is booked") + "."]


#: rows of each kind in `_also`
GLANCE_ALSO = 20


def _rows_said(about: str, rows: list[dict], line) -> list[str]:
    return ([f"{about} ({len(rows)}):"] + ([f"- {line(r)}" for r in rows[:GLANCE_ALSO]] or ["- none"])
            + ([f"- and {len(rows) - GLANCE_ALSO} more"] if len(rows) > GLANCE_ALSO else []))


def finished(db, args: dict, today) -> dict:
    """To-dos ticked off between two days, newest first."""
    rows = [_todo_row(db, t, today) for t in db.get_todos(include_completed=True) if t.get("completed")]
    return {"rows": sorted((r for r in rows if args["from"] <= r["finished"][:10] <= args["to"]),
                           key=lambda r: r["finished"], reverse=True)}


class Also(NamedTuple):
    """What a tab holds besides the coming events and the open to-dos."""
    tab: str
    about: str
    read: Callable
    days: Callable      # today -> the first and last day, from today, with no days asked about
    line: Callable
    words: str          # a question with one of these is about it


ALSO = (
    Also("calendar", "Holidays, fasts, and when Shabbat starts and ends", day_info, lambda t: (0, 34),
         lambda r: f"{r['what']}: from the evening of {_dated(r, 'from_the_evening_of')} to {_dated(r)}, its last day" if r.get("days") else
         f"{_dated(r)}: {r['what']}" + (f" (from the evening of {r['from_the_evening_of']})" if r.get("from_the_evening_of") else ""),
         r"candles?|shabb(?:at|os|es)|havdal\w*|holidays?|fast(?:s|ing| day)?|yom tov|chag|purim|pesach|passover|c?hann?ukk?ah?|sukk?ot|"
         r"rosh hashan\w*|(?:yom )?kippur|shavuo[ts]|tisha b.?av|lag b.?a?.?omer|tu b.?(?:shvat|av)|simchat torah"),
    Also("tasks", "To-dos finished", finished, lambda t: (-30, 0), lambda r: f"{r['title']}, finished {_dated(r, 'finished')}",
         r"finish\w*|complet\w+|(?:tick|check|cross)(?:ed)? \w* ?off|(?:get|got) done|(?:have|did) i done?"),
    Also("coursework", "Open assignments, soonest first", assignments, lambda t: None, assignment_line,
         r"assignments?|homework|coursework"),
    Also("workout", "Workouts done", workouts, lambda t: (-30, 0), workout_line, r"work(?:ed|ing)? ?outs?|train(?:ed|ing)|(?:i|we) train|exercis\w+"),
    Also("timer", "Time tracked", timer_totals, lambda t: (-((t.weekday() + 1) % 7), 0), timer_line, r"track(?:ed)?|timers?|earn(?:ed|ings?)?"),
)


#: a holiday asked for by name -> the calendar's own name for it
_HOLIDAYS = {r"purim": "Purim", r"pesach|passover": "Pesach", r"c?hann?ukk?ah?": "Chanuka", r"sukk?ot": "Succos", r"rosh hashan\w*": "Rosh Hashana",
             r"(?:yom )?kippur": "Yom Kippur", r"shavuo[ts]": "Shavuos", r"tisha b.?av": "9 of Av", r"lag b.?a?.?omer": "Lag Ba'omer",
             r"tu b.?shvat": "Tu B'shvat", r"tu b.?av": "Tu B'av", r"simchat torah": "Shmini Atzeres"}


def _here(read: Callable) -> bool:
    """Holidays and Shabbat are looked up only while Settings ▸ "Jewish features" is on."""
    from assistant.features.settings import jewish_on
    return read is not day_info or jewish_on()


def _holiday(db, question: str, today) -> list[str]:
    """The next one of a holiday asked for by name. The rows ahead stop after five
    weeks, and "when is Purim" was answered with "ask a calendar" (2026-12-26)."""
    named = [name for words, name in _HOLIDAYS.items() if re.search(rf"\b(?:{words})\b", question, re.I)]
    rows = day_info(db, {"from": today.isoformat(), "to": (today + _dt.timedelta(days=400)).isoformat()}, today)["rows"] if named else []
    return [f"- the next {n}: {ALSO[0].line(r).removeprefix(n + ': ')}" for n in named if (r := next((r for r in rows if r["what"] == n), None))]


def _asks_about(db, a: Also, question: str) -> bool:
    if re.search(rf"\b(?:{a.words})\b", question, re.I):
        return True
    # "how did my squats go": an exercise by its name is about the workouts
    return a.tab == "workout" and any(re.search(rf"\b{re.escape(w)}(?:e?s)?\b", question, re.I)
                                      for x in db.get_workout_exercises() for w in [x["name"].rstrip("s")] if len(w) > 3)


def _also(db, on: set, today) -> list[str]:
    """What else each tab holds, a line a row. The glance listed only the coming
    events and the open to-dos, and the model took what it left out for not
    there: "you didn't finish anything" with four finished, no look-up made.
    Telling it to look first changed nothing (712 chats, 2026-12-25), so the
    rows are put in front of it here too."""
    return [x for a in ALSO if a.tab in on and _here(a.read) for x in _also_said(db, a, None, today)]


def _also_said(db, a: Also, span, today, whole: bool = False) -> list[str]:
    days = a.days(today)
    if days is None:
        return _rows_said(a.about, a.read(db, {}, today)["rows"], a.line)
    start, end = span or (today + _dt.timedelta(days=days[0]), today + _dt.timedelta(days=days[1]))
    rows = [r for r in a.read(db, {"from": start.isoformat(), "to": end.isoformat()}, today)["rows"] if r.get("minutes", 1) or a.tab != "timer"]
    line = (lambda r: a.line(r, whole=True)) if whole and a.tab in ("workout", "timer") else a.line      # the sets, and what was earned
    said = _rows_said(f"{a.about}, {days_said(start, end)}", rows, line)
    if a.tab == "timer" and len(rows) > 1:              # added up here: a model put the money in with the minutes
        said.append(f"- all of them together: {_tracked(sum(r['minutes'] for r in rows))}")
    return said


def _free_parts(db, tabs: dict, question: str, today) -> list[str]:
    """"When is my next free evening?": the ones with nothing on, worked out here. A small
    model went past two of them to the first day that was wholly free (2026-12-26)."""
    m = re.search(r"\b(?:free|empty|open)\s+(morning|afternoon|evening|day)s?\b", question, re.I)
    if not m or not tabs.get("calendar", True) or days_in(question, today):
        return []
    part = m[1].lower()
    lo, hi = PARTS.get(part, ("00:00", "24:00"))
    end = today + _dt.timedelta(days=20)
    taken = {r["date"] for r in _event_rows(db, today, end, "") + _nights(db, today, end)
             if not all_day(r) and r["start"] < hi and (r["end"] > lo or r["end"] < r["start"])}
    free = [d for n in range(21) if str(d := today + _dt.timedelta(days=n)) not in taken]
    return [f"Worked out for the question: the next {part}s with nothing on" + (f" ({lo} to {hi})" if part in PARTS else "") + ": "
            + (", ".join(f"{d:%A} {d}" for d in free[:6]) or f"none until {end}") + "."]


NO_PLACE = re.compile(r"\b(?:without|missing|no|lack\w*|doesn't have|don't have)\s+(?:an?\s+|any\s+)?(?:place|location|address)\b", re.I)


def asked_also(db, tabs: dict, question: str, today, seen: list) -> list[str]:
    """What a question is about, said again beside it: with the rows further up
    only, a small model said it had no candle lighting times and "you trained
    twice" of five. A tab that is off is said to be off: it made up the hours."""
    out: list[str] = _free_parts(db, tabs, question, today)
    if tabs.get("calendar", True):
        out += at_the_time(db, question, today)
        if NO_PLACE.search(question):                    # what is not there is in no row: it said every event had one
            start, end = days_in(question, today) or (today, today + _dt.timedelta(days=14))
            out += _rows_said(f"Events with no place written, {days_said(start, end)}",
                              [r for r in _event_rows(db, start, end, "") if not r.get("location")], lambda r: f"{r['title']}, {r['day']} {r['date']}")
    for a in ALSO:
        if not _here(a.read) or not _asks_about(db, a, question):
            continue
        if tabs.get(a.tab, DEFAULT_TABS[a.tab]):
            span = days_in(question, today)
            out += _also_said(db, a, span, today, whole=True)
            if a.tab == "calendar" and not span:
                out += _holiday(db, question, today)
            if a.tab == "tasks" and span:                # on a Sunday, what was finished on Friday is not "nothing"
                week = {"from": str(span[0] - _dt.timedelta(days=7)), "to": str(span[0] - _dt.timedelta(days=1))}
                out += ["In the week before that, so not in those days: " + ("; ".join(map(a.line, finished(db, week, today)["rows"])) or "none")]
            seen.append(f"{a.about}: read again for this question")
        else:
            out.append(f"If they mean {TABS[a.tab]}: that is switched off in MAChatbot's settings, so you have none of it. Say that, "
                       "and that it can be switched on there. Never work it out from events.")
    if MATTERS.search(question) and tabs.get("tasks", True):
        out += _rows_said("To-dos, the most important at the top", by_weight(todos(db, {}, today)["rows"]), lambda r: f"{r['title']}, {r.get('priority') or 'no'} priority" + (f", due {r['due']}, {r['when']}" if r.get("due") else ""))
    elif re.search(r"\b(?:do|start|tackle|begin)(?: with| on)? first\b|\bstart with\b|\bmost urgent\b|\bpriorit", question, re.I) \
            and tabs.get("tasks", True):
        rows = [r for r in todos(db, {}, today)["rows"] if r.get("due")]
        out += _rows_said("To-dos with a due date, the first one to do at the top", rows, lambda r: f"{r['title']}, due {r['due']}, {r['when']}")
    return out


#: "my three most important tasks" got the count and the first three by date (2026-12-26)
MATTERS = re.compile(r"\b(?:most\s+(?:important|pressing)|(?:highest|top)\s+priorit(?:y|ies))\b", re.I)


def by_weight(rows: list[dict]) -> list[dict]:
    """High priority first, then what is due soonest."""
    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(rows, key=lambda r: (rank.get(str(r.get("priority") or "").lower(), 3), str(r.get("due") or "9999")))


def glance(db, tabs: dict, today, seen: list | None = None, question: str = "") -> str:
    """The coming days and the open to-dos, read by CODE for every question.

    A small model answers "what's on my list?" without calling a tool and
    makes the list up (seen live, 2026-12-21: three to-dos that did not
    exist). With the rows already in front of it there is nothing to invent,
    and the everyday questions need no tool round at all. Only the tabs
    switched on; the ones switched off are named, so it can say so. ``seen`` is
    given what was read, in words, for the person."""
    seen = seen if seen is not None else []
    on = {t for t in TABS if tabs.get(t, DEFAULT_TABS.get(t))}
    lines = []
    if "calendar" in on:
        end = today + _dt.timedelta(days=GLANCE_DAYS - 1)
        rows = _event_rows(db, today, end, "", whole=False)
        gaps = _gaps(db, {"from": today.isoformat(), "to": end.isoformat()}, today)["rows"]
        seen.append(f"Calendar: {len(rows)} events in the next {GLANCE_DAYS} days")
        lines.append("Calendar, the coming days (all there is):")
        lines += day_lines(rows + _nights(db, today, end), gaps, today, GLANCE_DAYS, today)
        added = _added(rows)
        if added:
            lines.append("Added up over those days: " + _sums(added))
        # worked out here: "14:00-15:30 and 15:00-15:30 do not overlap", said a model (T35 lab)
        both = clashing(db, today, end)
        lines.append("Overlapping in those days (worked out, all there is): " + ("; ".join(
            f"{a['day']} {a['date']}: {a['title']} {a['start']}-{a['end']} and {b['title']} {b['start']}-{b['end']}"
            for a, b in both[:GLANCE_CLASHES]) or "none") + (f"; and {len(both) - GLANCE_CLASHES} more (ask clashes)"
                                                           if len(both) > GLANCE_CLASHES else ""))
        near = named_in(db, question, today) if question else []
        if near:
            seen.append("Found by name, a year either way: " + "; ".join(near[:3]))
            lines.append("Entries that share a word with the question, a year either way:")
            lines += [f"- {x}" for x in near]
    if "tasks" in on:
        got = todos(db, {}, today)
        seen.append(f"To-dos: {got['count']} open")
        lines.append(f"Open to-dos ({got['count']} in all):")
        lines += [f"- {r['title']} (in the list called {r['list']}{todo_fields(r)})" + (f", due {r['due']}, {r['when']}" if r.get("due") else "")
                  for r in got["rows"][:GLANCE_TODOS]] or ["- none"]
        if got["count"] > GLANCE_TODOS:
            lines.append(f"- and {got['count'] - GLANCE_TODOS} more (ask todos)")
        # a to-do "due tomorrow" was called overdue (T35 lab): say which are, in code
        late = [r["title"] for r in got["rows"] if str(r.get("when") or "").startswith("overdue")]
        lines.append("Overdue, due before today: " + ("; ".join(late) if late else "none"))
        week_on = (today + _dt.timedelta(days=7)).isoformat()
        soon = [f"{r['title']} ({r['when']})" for r in got["rows"] if today.isoformat() <= str(r.get("due") or "")[:10] <= week_on]
        lines.append("Due in the next 7 days, today included: " + ("; ".join(soon) if soon else "none")
                     + ". One with no due date is never due soon.")
    lines += _also(db, on, today)
    off = [t for t in TABS if t not in on]
    if off:
        seen.append("Not read, switched off in MAChatbot's settings: " + ", ".join(off))
        lines.append("Switched off in MAChatbot's settings, so you cannot see them: "
                     + "; ".join(f"{t} ({TABS[t]})" for t in off))
    return "\n".join(lines)


def names_read(db, tabs: dict, today, question: str = "") -> list[str]:
    """Every name the glance and the asked days put in front of the model: an
    answer that names one read there, and never looked it up, had it put into
    German (T27 lab, 2026-12-22), since only looked-up names were kept."""
    out: list[str] = []
    if tabs.get("calendar", DEFAULT_TABS.get("calendar", True)):
        end = today + _dt.timedelta(days=GLANCE_DAYS - 1)
        spans = [(today, end)]
        span = days_in(question, today) if question else None
        if span and (span[1] - span[0]).days <= 62:
            spans.append(span)
        for a, b in spans:
            out += [str(r["title"]) for r in _event_rows(db, a, b, "") if r.get("title")]
        for w in _names(question) if question else []:
            out += [str(r["title"]) for r in find(db, {"query": w}, today)["rows"] if r.get("title")]
    if tabs.get("tasks", DEFAULT_TABS.get("tasks", True)):
        for r in todos(db, {}, today)["rows"]:
            out += [str(r[k]) for k in ("title", "list") if r.get(k)]
    return list(dict.fromkeys(out))


def _param(kind: str, about: str, options: list[str] | None = None) -> dict:
    return {"type": kind, "description": about, **({"enum": options} if options else {})}


_SPAN = {"from": _param("string", "first day, YYYY-MM-DD (default today)"),
         "to": _param("string", "last day, YYYY-MM-DD (default a week on)")}


class LookUp(NamedTuple):
    """Everything about one look-up, in one place."""
    tab: str
    read: Callable
    about: str          # for the model
    takes: dict
    label: str          # its form
    step: str           # while it runs
    guide: str          # for a person
    card: str = ""      # the kind of list its rows are, under an answer


TOOLS = {
    "events": LookUp("calendar", events, "Events between two days; with words and no days, the coming year's that mention them.",
        {**_SPAN, "query": _param("string", "words to look for in title, place or notes")},
        "Events", "Looking up events", "Your events between two days, or those that mention a word", "events"),
    "free_time": LookUp("calendar", free_time, "Free gaps between events, per day, each with its length in minutes.",
        {**_SPAN, "min_minutes": _param("integer", "shortest gap worth listing (default 30)"),
        "day_start": _param("string", "HH:MM (default 08:00)"),
        "day_end": _param("string", "HH:MM (default 22:00)")},
        "Free time", "Looking for free time", "The gaps between them", "free"),
    "todos": LookUp("tasks", todos, "To-dos, open ones unless asked; optionally one list or matching words.",
        {"query": _param("string", "words in the title"), "list": _param("string", "a list's name"),
        "due": _param("string", "only those: overdue, today, week (the next 7 days) or soon (overdue or the next 7 days)",
        ["overdue", "today", "week", "soon"]),
        "include_done": _param("boolean", "also finished ones, with the day each was finished")},
        "To-dos", "Looking up to-dos", "Your to-dos, their lists and due dates", "todos"),
    "event_totals": LookUp("calendar", event_totals, "Hours booked between two days, added up: by title, by day and in all. "
        "Use this for how many, how much or how long; never add up yourself.",
        {**_SPAN, "query": _param("string", "only events with these words")},
        "Event totals", "Adding up hours", "Hours added up, by event and by day", "events"),
    "find": LookUp("calendar", find, "When something is next and when it last was, a year either way.",
        {"query": _param("string", "words to look for")},
        "Find", "Looking a year back and ahead", "When something is next, and when it last was", "events"),
    "clashes": LookUp("calendar", clashes, "Events that overlap between two days.", dict(_SPAN),
        "Clashes", "Looking for clashes", "Events at the same time", "events"),
    "day_info": LookUp("calendar", day_info, "Holidays, fasts, and when Shabbat starts and ends, between two days.", dict(_SPAN),
        "Holidays and Shabbat", "Checking holidays and Shabbat times", "Holidays, fasts, and when Shabbat starts and ends"),
    "series": LookUp("calendar", series, "What repeats: how often, the next time, and until when.",
        {"query": _param("string", "words in the title")},
        "What repeats", "Looking at what repeats", "What repeats, and until when"),
    "workouts": LookUp("workout", workouts, "Workouts done between two days (default the last 30), with their sets.", dict(_SPAN),
        "Workouts", "Looking up workouts", "Workouts done, and their sets"),
    "timer_totals": LookUp("timer", timer_totals, "Minutes tracked per timer between two days.", dict(_SPAN),
        "Timer totals", "Adding up time tracked", "Time tracked on your timers"),
    "assignments": LookUp("coursework", assignments, "Assignments with their course and due date.",
        {"include_done": _param("boolean", "also finished ones")},
        "Assignments", "Looking up assignments", "Assignments and when they are due"),
}

PROPOSE = {"type": "function", "function": {
    "name": "propose",
    "description": ("Offer a change for the person to confirm: never done until they press it. Write it "
                    "as one command in their own words, keeping theirs when they gave one: the thing's name, "
                    "then the NEW day and time, e.g. 'move gym to sunday at 8am'."),
    "parameters": {"type": "object", "properties": {"command": _param("string", "the command")},
                   "required": ["command"]}}}


def offered(tabs: dict) -> list[dict]:
    """The tool list for the model: only the tabs switched on, and propose."""
    out = []
    for name, t in TOOLS.items():
        if tabs.get(t.tab, DEFAULT_TABS.get(t.tab)) and _here(t.read):
            out.append({"type": "function", "function": {
                "name": name, "description": t.about,
                "parameters": {"type": "object", "properties": t.takes}}})
    return out + [PROPOSE]


def run(db, name: str, args, tabs: dict, today) -> dict:
    """One call, as the model asked it. A tool not offered, a bad argument or
    a failed read comes back as `{"error": ...}` for the model to read."""
    tool = TOOLS.get(name)
    if tool is None or not _here(tool.read) or not tabs.get(tool.tab, DEFAULT_TABS.get(tool.tab)):
        return {"error": f"there is no tool called {name}"}
    if not isinstance(args, dict):
        return {"error": "arguments must be an object"}
    strange = sorted(set(map(str, args)) - set(tool.takes))
    if strange:
        # seen live: a change handed to `todos` as {"command": ...}, and its rows read as success
        return {"error": f"{name} only reads, and takes {', '.join(tool.takes)}. To offer a change, call propose."}
    try:
        return tool.read(db, args, today)
    except ToolError as e:
        return {"error": str(e)}


# ---------------------------------------------------------------- data picked by hand
#: rows of one tab that go with a question; past it the screen and the model are told
PICK_ROWS = 200


def checked_pick(raw, db) -> dict | None:
    """The person's own pick of data, checked: {from, to, tabs, tags?, words?}.
    None for no pick. The same fixed reads as the tools, never SQL from a
    screen. A tab picked by hand is read even when it is off for the model:
    that switch is about what the model may go and look at by itself."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ToolError("the data to use is {from, to, tabs, tags, words}")
    start, end = _span(raw, _dt.date.today())
    tabs = raw.get("tabs") if isinstance(raw.get("tabs"), list) else []
    if not tabs or any(t not in TABS for t in tabs):
        raise ToolError("tick at least one of: " + ", ".join(TABS))
    known = {t["name"] for t in db.get_tags()}
    tags = [str(t) for t in raw.get("tags") or []] if isinstance(raw.get("tags"), list) else []
    if any(t not in known for t in tags):
        raise ToolError("there is no such tag")
    return {"from": start.isoformat(), "to": end.isoformat(), "tabs": [t for t in TABS if t in tabs],
            "tags": tags, "words": _text(raw.get("words"), "words")}


def _picked_todos(db, p: dict) -> list[dict]:
    """To-dos due in the days picked, and those with no date (they are open on
    every one of them); with tags, only those carrying one of them."""
    rows = []
    for t in db.get_todos(include_completed=True):
        due = str(t.get("due_date") or "")[:10]
        if due and not p["from"] <= due <= p["to"] or (not due and t.get("completed")):
            continue
        if p["tags"] and not set(p["tags"]) & set(t.get("tags") or []):
            continue
        if p["words"].lower() not in str(t.get("title") or "").lower():
            continue
        rows.append(t)
    return rows


def picked(db, p: dict) -> dict:
    """What a pick finds: {"text": for the model, "found": {tab: rows}}.
    Read when the question is answered, so a question that waited is answered
    from today's data."""
    start, end = _dt.date.fromisoformat(p["from"]), _dt.date.fromisoformat(p["to"])
    lines, found, sections = [], {}, {}

    def add(tab: str, about: str, rows: list[str]) -> None:
        found[tab], sections[tab] = len(rows), rows[:8]
        lines.append(f"{about} ({len(rows)}):")
        lines.extend(f"- {r}" for r in rows[:PICK_ROWS])
        if len(rows) > PICK_ROWS:
            lines.append(f"- and {len(rows) - PICK_ROWS} more, left out")
        if not rows:
            lines.append("- none")
    days = f"{p['from']} to {p['to']}"
    if "calendar" in p["tabs"]:
        events = _event_rows(db, start, end, p["words"].lower())
        add("calendar", f"Events, {days}", [
            f"{r['day']} {r['date']} {r['start']}-{r['end']} {r['title']}" + fields(r)
            + (f", {r['repeats']}" if r.get("repeats") else "")
            for r in events])
        sections["calendar"] = events
    if "tasks" in p["tabs"]:
        todo = _picked_todos(db, p)
        add("tasks", f"To-dos due {days}, or with no date" + (f", tagged {' or '.join(p['tags'])}" if p["tags"] else ""), [
            f"{r['title']} ({'done' if r.get('done') else 'open'}, list {r['list']}"
            + (f", due {r['due']}" if r.get("due") else "") + todo_fields(r) + ")"
            for r in (_todo_row(db, t, start) for t in todo)])
        sections["tasks"] = [{"id": t["id"], "title": named(t["title"]), "due": t.get("due_date") or "", "done": bool(t.get("completed"))} for t in todo]
    if "timer" in p["tabs"]:
        add("timer", f"Time tracked, {days}", [
            timer_line(r, whole=True) for r in timer_totals(db, {"from": p["from"], "to": p["to"]}, start)["rows"]
            if r["minutes"] and p["words"].lower() in r["timer"].lower()])
    if "workout" in p["tabs"]:
        add("workout", f"Workouts, {days}", [workout_line(r, whole=True) for r in workouts(
            db, {"from": p["from"], "to": p["to"]}, start)["rows"] if p["words"].lower() in r["title"].lower()])
    if "coursework" in p["tabs"]:
        add("coursework", f"Assignments due {days}", [
            assignment_line(r, whole=True) for r in assignments(db, {"include_done": True}, start)["rows"]
            if p["from"] <= str(r["due"])[:10] <= p["to"] and p["words"].lower() in f"{r['title']} {r['course']}".lower()])
    return {"text": "\n".join(lines), "found": found, "rows": sections}
