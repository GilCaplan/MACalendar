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
}
DEFAULT_TABS = {"calendar": True, "tasks": True, "timer": False, "coursework": False}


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
def _event_rows(db, start, end, query: str) -> list[dict]:
    rows = []
    for e in db.get_events_between(start, end):
        hay = " ".join(str(e.get(k) or "") for k in ("title", "location", "description")).lower()
        if query and query not in hay:
            continue
        row = {"id": e["id"], "title": e["title"], "date": e["date"], "day": _weekday(e["date"]),
               "start": e["start_time"], "end": e["end_time"]}
        if e.get("location"):
            row["location"] = e["location"]
        if e.get("recurrence"):
            row["repeats"] = e["recurrence"]
        if (e.get("source") or "local") != "local":
            row["calendar"] = e["source"]
        rows.append(row)
    return rows


def events(db, args: dict, today) -> dict:
    query = _text(args.get("query"), "query").lower()
    year = (today, today + _dt.timedelta(days=365))
    if query and not args.get("from") and not args.get("to"):
        # "when is the dentist?": a week on would answer "never" to most of these
        args = {**args, "from": year[0].isoformat(), "to": year[1].isoformat()}
    start, end = _span(args, today)
    out = _capped(_event_rows(db, start, end, query))
    if query and not out["rows"]:
        # A small model narrows a search to one day and reads "none" as "never"
        near = _event_rows(db, *year, query)[:5]
        if near:
            out.update(note="none in those days, but there are these on other days", other_days=near)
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
    return out


def _gaps(db, args: dict, today) -> dict:
    start, end = _span(args, today)
    if (end - start).days > 31:
        raise ToolError("free time reads at most 31 days at a time")
    lo, hi = str(args.get("day_start") or "08:00"), str(args.get("day_end") or "22:00")
    if not (re.fullmatch(r"\d{2}:\d{2}", lo) and re.fullmatch(r"\d{2}:\d{2}", hi)) or hi <= lo:
        raise ToolError("day_start and day_end are times, HH:MM, end after start")
    try:
        least = int(args.get("min_minutes") or 30)
    except (TypeError, ValueError):
        raise ToolError("min_minutes is a whole number") from None
    least = max(5, min(least, 24 * 60))
    busy: dict[str, list[tuple[str, str]]] = {}
    for e in db.get_events_between(start, end):
        busy.setdefault(e["date"], []).append((e["start_time"], e["end_time"]))
    rows, day = [], start

    def mins(t: str) -> int:
        h, m = t.split(":")
        return int(h) * 60 + int(m)
    def gap(a: str, b: str) -> dict:
        return {"date": day.isoformat(), "day": f"{day:%A}", "from": a, "to": b, "minutes": mins(b) - mins(a)}
    while day <= end:
        at = lo
        for s, f in sorted(busy.get(day.isoformat(), [])):
            if s > at and mins(min(s, hi)) - mins(at) >= least:
                rows.append(gap(at, min(s, hi)))
            at = max(at, f)
            if at >= hi:
                break
        if at < hi and mins(hi) - mins(at) >= least:
            rows.append(gap(at, hi))
        day += _dt.timedelta(days=1)
    return _capped(rows)


def todos(db, args: dict, today) -> dict:
    query = _text(args.get("query"), "query").lower()
    done = _yes(args.get("include_done"))
    rows = []
    for t in db.get_todos(list_name=_text(args.get("list"), "list", 40) or None, include_completed=done):
        if query and query not in str(t.get("title", "")).lower():
            continue
        row = {"id": t["id"], "title": t["title"], "list": t.get("list")}
        for k, name in (("due_date", "due"), ("priority", "priority")):
            if t.get(k) and t.get(k) != "none":
                row[name] = t[k]
        if t.get("tags"):
            row["tags"] = t["tags"]
        if t.get("completed"):
            row["done"] = True
        rows.append(row)
    return _capped(rows)


def timer_totals(db, args: dict, today) -> dict:
    start, end = _span(args, today)
    rows = []
    for tm in db.get_timers():
        minutes = 0.0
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
        rows.append({"timer": tm["title"], "minutes": round(minutes), "kind": tm.get("timer_type")})
    return _capped(rows)


def assignments(db, args: dict, today) -> dict:
    open_only = not _yes(args.get("include_done"))
    rows = []
    for c in db.get_courses():
        for a in db.get_assignments(c["id"]):
            if open_only and a.get("completed"):
                continue
            rows.append({"course": c["name"], "title": a["title"], "due": a.get("due_date") or "",
                         **({"done": True} if a.get("completed") else {})})
    rows.sort(key=lambda r: r["due"] or "9999")
    return _capped(rows)


#: what every question carries: the coming days, and at most so many to-dos
GLANCE_DAYS, GLANCE_TODOS = 8, 30
_NEAR = ("today", "tomorrow", "the day after tomorrow")


def glance(db, tabs: dict, today) -> str:
    """The coming days and the open to-dos, read by CODE for every question.

    A small model answers "what's on my list?" without calling a tool and
    makes the list up (seen live, 2026-12-21: three to-dos that did not
    exist). With the rows already in front of it there is nothing to invent,
    and the everyday questions need no tool round at all. Only the tabs
    switched on; the ones switched off are named, so it can say so."""
    on = {t for t in TABS if tabs.get(t, DEFAULT_TABS.get(t))}
    lines = []
    if "calendar" in on:
        end = today + _dt.timedelta(days=GLANCE_DAYS - 1)
        rows = _event_rows(db, today, end, "")
        gaps = _gaps(db, {"from": today.isoformat(), "to": end.isoformat()}, today)["rows"]
        lines.append("Calendar, the coming days (all there is; free means between 08:00 and 22:00):")
        for i in range(GLANCE_DAYS):
            day = today + _dt.timedelta(days=i)
            iso, near = day.isoformat(), f" ({_NEAR[i]})" if i < len(_NEAR) else ""
            todays = [r for r in rows if r["date"] == iso]
            on_it = "; ".join(f"{r['start']}-{r['end']} {r['title']}" for r in todays[:12]) or "nothing"
            if len(todays) > 12:
                on_it += f"; and {len(todays) - 12} more (ask events)"
            free = ", ".join(f"{g['from']}-{g['to']}" for g in gaps if g["date"] == iso) or "none"
            lines.append(f"- {day:%A} {iso}{near}: {on_it}. Free: {free}")
    if "tasks" in on:
        got = todos(db, {}, today)
        lines.append(f"Open to-dos ({got['count']} in all):")
        lines += [f"- {r['title']} (in the list called {r['list']})" + (f", due {r['due']}" if r.get("due") else "")
                  for r in got["rows"][:GLANCE_TODOS]] or ["- none"]
        if got["count"] > GLANCE_TODOS:
            lines.append(f"- and {got['count'] - GLANCE_TODOS} more (ask todos)")
    off = [t for t in TABS if t not in on]
    if off:
        lines.append("Switched off in Ask's settings, so you cannot see them: "
                     + "; ".join(f"{t} ({TABS[t]})" for t in off))
    return "\n".join(lines)


def _param(kind: str, about: str) -> dict:
    return {"type": kind, "description": about}


_SPAN = {"from": _param("string", "first day, YYYY-MM-DD (default today)"),
         "to": _param("string", "last day, YYYY-MM-DD (default a week on)")}

#: name -> (tab, function, description, parameters)
TOOLS = {
    "events": ("calendar", events, "Events between two days; with words and no days, the coming year's that mention them.",
               {**_SPAN, "query": _param("string", "words to look for in title, place or notes")}),
    "free_time": ("calendar", free_time, "Free gaps between events, per day, each with its length in minutes.",
                  {**_SPAN, "min_minutes": _param("integer", "shortest gap worth listing (default 30)"),
                   "day_start": _param("string", "HH:MM (default 08:00)"),
                   "day_end": _param("string", "HH:MM (default 22:00)")}),
    "todos": ("tasks", todos, "To-dos, open ones unless asked; optionally one list or matching words.",
              {"query": _param("string", "words in the title"), "list": _param("string", "a list's name"),
               "include_done": _param("boolean", "also finished ones")}),
    "timer_totals": ("timer", timer_totals, "Minutes tracked per timer between two days.", dict(_SPAN)),
    "assignments": ("coursework", assignments, "Assignments with their course and due date.",
                    {"include_done": _param("boolean", "also finished ones")}),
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
    for name, (tab, _fn, about, params) in TOOLS.items():
        if tabs.get(tab, DEFAULT_TABS.get(tab)):
            out.append({"type": "function", "function": {
                "name": name, "description": about,
                "parameters": {"type": "object", "properties": params}}})
    return out + [PROPOSE]


def run(db, name: str, args, tabs: dict, today) -> dict:
    """One call, as the model asked it. A tool not offered, a bad argument or
    a failed read comes back as `{"error": ...}` for the model to read."""
    tool = TOOLS.get(name)
    if tool is None or not tabs.get(tool[0], DEFAULT_TABS.get(tool[0])):
        return {"error": f"there is no tool called {name}"}
    if not isinstance(args, dict):
        return {"error": "arguments must be an object"}
    strange = sorted(set(map(str, args)) - set(tool[3]))
    if strange:
        # seen live: a change handed to `todos` as {"command": ...}, and its rows read as success
        return {"error": f"{name} only reads, and takes {', '.join(tool[3])}. To offer a change, call propose."}
    try:
        return tool[1](db, args, today)
    except ToolError as e:
        return {"error": str(e)}
