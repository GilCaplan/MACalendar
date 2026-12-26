"""The list under an answer: days, to-dos or free time as rows a screen draws.

The model says the answer in a sentence and, on a last line, which data goes
with it (`SHOW events 2031-03-03 2031-03-09`); the rows are read HERE, from the
calendar, so a list is never the model's retelling of one. Without that line
it is what its tools returned. `tidy` is for the words themselves.
"""
from __future__ import annotations

import datetime as _dt
import re

from assistant.features.ask import tools as _tools

#: rows one answer carries; the rest are counted
MOST = 40
SAYS = ("The screen shows the matching events, to-dos or free time under your answer, so do not list them "
        "yourself and use no bullets: say what they add up to. End with a last line naming what to show, "
        "exactly one of: SHOW events <first day> <last day> / SHOW free <first day> <last day> / SHOW todos / "
        "SHOW nothing. Days are YYYY-MM-DD.")
#: on a line of its own as told, or run on after the last sentence as some models write it
_SHOW = re.compile(r"[ \t*_`(\[]*\bSHOW[ :*_`]+((?i:events|free|todos|nothing))\b(?:[^\n\d.]{0,12}(\d{4}-\d\d-\d\d))?"
                   r"(?:[^\n\d.]{0,12}(\d{4}-\d\d-\d\d))?[^\n]*")
#: the same line with something it cannot show ("SHOW day_info 2031-03-03")
_LEFT = re.compile(r"[ \t*_`(\[]*\bSHOW[ :*_`]+(?:[a-z_]+|[A-Z_]+\b)[^\n]*$")
_RTL, _STRONG = re.compile(r"[\u0590-\u08ff]"), re.compile(r"[A-Za-z\u00c0-\u024f\u0400-\u04ff]|[\u0590-\u08ff]")


#: the line in lowercase, as a character who writes in lowercase put it (Luna, 7 of 20 in a
#: probe, 2026-12-23): taken only as the very end of the answer, which prose does not end with
_SHOW_LOW = re.compile(r"[ \t*_`(\[]*\bshow[ :]+(events|free|todos|nothing)\b(?:[ \t]+(\d{4}-\d\d-\d\d))?"
                       r"(?:[ \t]+(\d{4}-\d\d-\d\d))?[ \t.)\]*_`]*\Z")


def split(text: str) -> tuple[str, dict | None]:
    """(the answer without its SHOW line, what that line asked for)."""
    found = list(_SHOW.finditer(text))
    if not found and (low := _SHOW_LOW.search(text.rstrip())):
        kind, a, b = low.groups()
        return text.rstrip()[:low.start()].strip(), {"kind": kind, "from": a or "", "to": b or a or ""}
    if not found:
        return _LEFT.sub("", text).strip(), None
    kind, a, b = found[-1].groups()
    return _LEFT.sub("", _SHOW.sub("", text)).strip(), {"kind": kind.lower(), "from": a or "", "to": b or a or ""}


def day_name(iso: str) -> str:
    """"Mon 3 Mar"; a word that is not a date stays as it is."""
    try:
        d = _dt.date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d:%a} {d.day} {d:%b}"


def _days(a: str, b: str) -> str:
    """"Mon 3 Mar", "3 to 9 Mar", "29 Dec to 2 Jan"."""
    if a == b or not b:
        return day_name(a)
    try:
        x, y = _dt.date.fromisoformat(a[:10]), _dt.date.fromisoformat(b[:10])
    except ValueError:
        return f"{a} to {b}"
    return f"{x.day} to {y.day} {y:%b}" if (x.year, x.month) == (y.year, y.month) else f"{x.day} {x:%b} to {y.day} {y:%b}"


#: the longest note a row carries; the event itself has the rest
NOTE = 300


def _repeats(e: dict) -> str:
    """"Every week on Tuesday and Thursday, until 30 Jun"."""
    every = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}.get(e.get("recurrence") or "")
    if not every:
        return ""
    days = [d.strip().capitalize() for d in str(e.get("recur_days") or "").split(",") if d.strip()]
    end = str(e.get("recurrence_end") or "")
    return f"Every {every}" + (" on " + " and ".join(days) if days else "") + (f", until {day_name(end)}" if end else "")


def details(db, row: dict) -> list[str]:
    """All an entry says beside its title and hours, a line each: how long,
    where, who, its category, how it repeats, its reminder and its notes."""
    e = db.get_event(row["id"]) if db is not None and row.get("id") else None
    if not e:
        return []
    remind = e.get("reminder_minutes")
    linked = "In a linked calendar" if (e.get("source") or "local") != "local" else ""
    return [x for x in ("" if _tools.all_day(row) else _tools.long_words(row), _tools.named(e.get("location")) if e.get("location") else "",
                        f"With {_tools.named(e['attendees'])}" if e.get("attendees") else "", str(e.get("category") or ""),
                        _repeats(e), f"Reminder {remind} min before" if remind else "", linked, _tools.note(e.get("description"), NOTE, "\n")) if x]


def _todo_details(db, row: dict) -> list[str]:
    t = (db.get_todo(row["id"]) if db is not None and row.get("id") else None) or {}
    pressing = t.get("priority") or "none"
    return [x for x in (f"In {_tools.named(t['list']).capitalize()}" if t.get("list") else "",
                        f"{pressing.capitalize()} priority" if pressing != "none" else "",
                        " ".join("#" + x for x in t.get("tags") or []), f"{t['quantity']} of them" if (t.get("quantity") or 1) > 1 else "",
                        _tools.note(t.get("notes"), NOTE, "\n")) if x]


def _events(rows: list[dict], db=None) -> list[dict]:
    out: dict[str, dict] = {}
    for r in rows:
        g = out.setdefault(r["date"], {"title": day_name(r["date"]), "tags": [], "rows": []})
        more = details(db, r)
        if _tools.all_day(r) and not more:
            g["tags"].append(r["title"])
        elif _tools.all_day(r):
            g["rows"].insert(0, {"at": "", "to": "", "title": r["title"], "more": ["All day", *more]})
        else:
            g["rows"].append({"at": r["start"], "to": r["end"], "title": r["title"], "more": more})
    return [out[d] for d in sorted(out)]


def _free(rows: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for r in rows:
        out.setdefault(r["date"], {"title": day_name(r["date"]), "tags": [], "rows": []})["rows"].append(
            {"at": "" if r.get("open_start") else r["from"], "to": "" if r.get("open_start") or r.get("open_end") else r["to"],
             "title": {"until": f"Free before {r['to']}", "on": "Free for the rest of the day", "all": "Free all day"}.get(
                 "all" if r.get("open_start") and r.get("open_end") else "until" if r.get("open_start")
                 else "on" if r.get("open_end") else "", "Free")})
    return [out[d] for d in sorted(out)]


def _todos(rows: list[dict], today: _dt.date, db=None) -> list[dict]:
    out: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: r.get("due") or "9999"):
        due = str(r.get("due") or "")[:10]
        name = "No date" if not due else "Overdue" if due < today.isoformat() else "Due " + day_name(due)
        out.setdefault(name, {"title": name, "tags": [], "rows": []})["rows"].append(
            {"at": "", "to": "", "title": r["title"], "more": _todo_details(db, r)})
    return list(out.values())


#: kind -> (one, many)
_WORDS = {"events": ("event", "events"), "free": ("free time", "free times"), "todos": ("to-do", "to-dos")}


def made(kind: str, rows: list[dict], span: str, today: _dt.date, db=None) -> dict | None:
    """One answer's list, or None for nothing to show."""
    if not rows:
        return None
    kept = rows[:MOST]
    groups = _events(kept, db) if kind == "events" else _free(kept) if kind == "free" else _todos(kept, today, db)
    return {"kind": kind, "count": f"{len(rows)} {_WORDS[kind][len(rows) != 1]}", "span": span,
            "groups": groups, "left": len(rows) - len(kept)}


#: "good morning, how are you?" was answered with the week's ten events under it
_HELLO = re.compile(r"^(?:\W*(?:hi|hey|hello|good (?:morning|afternoon|evening|night)|how are you(?: doing)?(?: today)?|thank(?:s| you)(?: so much| a lot)?|there))+\W*$", re.I)


def build(db, tabs: dict, asked: dict | None, found: list[tuple[str, dict, dict]], today: _dt.date,
          question: str = "") -> dict | None:
    """The list for one answer. `asked` is its SHOW line; `found` is
    [(tool, args, result)], what its tools returned, used when there is none. A
    day the QUESTION names wins over the days either of them chose, and what
    it names over everything else on those days."""
    if asked and asked["kind"] == "nothing" or _HELLO.match(question):
        return None
    look = [(n, a, got) for n, a, got in reversed(found) if n in _tools.TOOLS and _tools.TOOLS[n].card]
    kind = asked["kind"] if asked else _tools.TOOLS[look[0][0]].card if look else ""
    if not kind:
        return None
    if kind == "todos":
        return made(kind, _due(_tools.run(db, "todos", {}, tabs, today).get("rows") or [], question, today), "", today, db)
    named = _tools.days_in(question, today)
    a, b = (named[0].isoformat(), named[1].isoformat()) if named else (asked["from"], asked["to"]) if asked else ("", "")
    if not a and look and look[0][1].get("from"):
        a, b = str(look[0][1]["from"]), str(look[0][1].get("to") or look[0][1]["from"])
    if kind == "events" and look and look[0][0] == "clashes" and a:
        rows = {r["id"]: r for pair in _tools.clashing(db, _dt.date.fromisoformat(a), _dt.date.fromisoformat(b)) for r in pair}
        return made(kind, list(rows.values()), _days(a, b), today, db)
    if a:
        rows = _tools.run(db, "free_time" if kind == "free" else "events", {"from": a, "to": b}, tabs, today).get("rows") or []
        if kind == "events":
            about = [str(x["query"]) for _n, x, _g in look if x.get("query")]
            rows = [r for r in rows if any(q.lower() in _tools.who(r) for q in about)] or _tools.about(rows, question)
        if rows:
            return made(kind, rows, _days(a, b), today, db)
    for name, _args, got in look:
        rows = got.get("rows") or got.get("other_days") or got.get("other_hours") or []
        if _tools.TOOLS[name].card == kind and rows and rows[0].get("date"):
            days = [r["date"] for r in rows]
            return made(kind, rows, _days(min(days), max(days)), today, db)
    return None


#: tab -> (one, many) of what a pick finds there
_FOUND = {"calendar": ("event", "events"), "tasks": ("to-do", "to-dos"), "timer": ("timer", "timers"),
          "coursework": ("assignment", "assignments"), "workout": ("workout", "workouts")}


def of_pick(got: dict, pick: dict, today: _dt.date, db=None) -> dict:
    """What a pick finds, as the screen lists an answer: how many of each, and
    the same cards, events by day and then the rest."""
    counts = [f"{n} {_FOUND[tab][n != 1]}" for tab, n in got["found"].items()]
    groups, left = [], 0
    for tab, rows in got["rows"].items():
        if tab == "calendar":
            groups += _events(rows[:MOST], db)
        elif tab == "tasks":
            groups += _todos(rows[:MOST], today, db)
        elif rows:
            groups.append({"title": _FOUND[tab][1].capitalize(), "tags": [],
                           "rows": [{"at": "", "to": "", "title": r} for r in rows]})
        left += got["found"][tab] - min(len(rows), MOST)
    return {"count": ", ".join(counts), "span": _days(pick["from"], pick["to"]), "groups": groups, "left": left}


def _due(rows: list[dict], question: str, today: _dt.date) -> list[dict]:
    """Asked what is overdue or due then, only those; the rest only when there are none."""
    q, named = question.lower(), _tools.days_in(question, today)
    if _tools.MATTERS.search(q):
        n = re.search(r"\b(one|two|three|four|five|\d)\b(?=\s+most|\s+top|\s+highest)|\bmost\s+\w+\s+(?:task|to-?do|thing)\b", q)
        return _tools.by_weight(rows)[:3 if not n else int(n[1]) if (n[1] or "").isdigit() else {"two": 2, "three": 3, "four": 4, "five": 5}.get(n[1], 1)]
    if re.search(r"\boverdue\b|\blate\b", q):
        return [r for r in rows if "overdue" in r.get("when", "")]
    if named and re.search(r"\bdue\b|\bdeadline", q):
        return [r for r in rows if named[0].isoformat() <= str(r.get("due") or "")[:10] <= named[1].isoformat()]
    return rows


def said(asked: dict | None, card: dict | None) -> str:
    """The answer in a sentence made here, for a model that gave only the list."""
    if not card:
        kind = (asked or {}).get("kind")
        days = f" ({_days(asked['from'], asked['to'])})" if asked and asked.get("from") else ""
        return {"events": f"Nothing is on then{days}.", "free": f"There is no free time then{days}.",
                "todos": "There is nothing like that on your lists."}.get(kind, "")
    rows = [(g, r) for g in card["groups"] for r in g["rows"]]
    if len(rows) <= 3 and card["kind"] != "free" and not card["left"]:
        words = [f"{r['title']}" + (f", {g['title']} {r['at']} to {r['to']}" if r["at"] else
                                    f", all day {g['title']}" if card["kind"] == "events" else   # an event is never "due"
                                    "" if g["title"] == "No date" else f" ({g['title'].lower() if g['title'] == 'Overdue' else 'due ' + g['title'][4:]})")
                 for g, r in rows] + [f"{t}, all of {g['title']}" for g in card["groups"] for t in g["tags"]]
        return "; ".join(words) + "."
    out = card["count"] + (f", {card['span']}" if card["span"] else "") + "."
    most = max(card["groups"], key=lambda g: len(g["rows"]))
    if card["kind"] == "todos":
        out += f" The first: {', '.join(r['title'] for _, r in rows[:3])}."
    if card["kind"] == "events" and len(card["groups"]) > 1 and len(most["rows"]) > 1:
        out += f" The fullest day is {most['title']}, with {len(most['rows'])}."
    return out


#: how many there are in all, in either language: nothing that names only some of them
_HOW_MANY = re.compile(r"^\W*(?:how\s+many\s+(?:events|things)\s+(?:do\s+i\s+have|are\s+there|have\s+i\s+got)\b(?!.*\b(?:with|about|at|called)\b)"
                       r"|\u05db\u05de\u05d4 (?:\u05d0\u05d9\u05e8\u05d5\u05e2\u05d9\u05dd|\u05d3\u05d1\u05e8\u05d9\u05dd) \u05d9\u05e9 \u05dc\u05d9(?: \u05d1\S+){0,2}(?: \u05d4\u05d1\u05d0)?\W*$)", re.I)


def counted(text: str, card: dict | None, question: str) -> str:
    """The number of events is the list's: a model said 7 above a list of 9 (2026-12-26)."""
    if not card or card["kind"] != "events" or not _HOW_MANY.search(question):
        return text
    if _tools.spans_in(question, _dt.date.today()):        # "this month and next month": the list holds both together
        return text
    told = re.search(r"\b(\d+)\s+(?:\w+\s+)?events?\b", text)
    return said(None, card) if told and told[1] != card["count"].split()[0] else text


def in_a_sentence(text: str, card: dict | None) -> str:
    """An answer that listed what the screen lists anyway, without its list.
    When nothing but "you have the following:" is left of it, what they add up
    to is said here."""
    lines = text.split("\n")
    kept = [x for x in lines if not re.match(r"\s*(?:[*+\-\u2022]|\d+[.)])\s", x)]
    if card and kept == lines:                          # the list promised and never written (Hebrew, 2026-12-26)
        return re.sub(r"(?mi)^[^\n]*\b(?:following|these)\b[^\n]*:[ \t]*(?=\n[ \t]*\n|\s*\Z)", lambda m: said(None, card), text, count=1)
    if not card or len(lines) - len(kept) < 2:
        return text
    left = "\n".join(kept).strip()
    if not left or left.endswith(":"):
        return said(None, card)
    # "you have the following events:" with more after it: what followed is said in its place
    return re.sub(r"(?m)^[^\n]*\b(?:following|these)\b[^\n]*:$", lambda m: said(None, card), left, count=1)


#: "Monday, 2031-03-03" and its like, brackets and all
_ISO = re.compile(r"(?:\b(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s*\(?)?\b(\d{4})-(\d\d)-(\d\d)\b\)?", re.I)


def days_in_words(text: str, today: _dt.date) -> str:
    """Dates as people say them. The weekday is worked out here, so one the
    model got wrong is put right."""
    def day(m) -> str:
        try:
            d = _dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return m[0]
        shut = ")" if m[0].endswith(")") and "(" not in m[0] else ""
        return f"{d:%A} {d.day} {d:%B}" + ("" if abs((d - today).days) < 200 else f" {d.year}") + shut
    return _ISO.sub(day, text)


def follow_ups(card: dict | None, question: str) -> list[str]:
    """Two or three things to ask next, by what the answer was about."""
    kind = (card or {}).get("kind")
    out = {"events": ("When am I free this week?", "What's due soon?", "What should I move to make room?"),
           "free": ("What's on this week?", "What should I do in that time?", "What's due soon?"),
           "todos": ("What should I do first?", "When could I fit these in?", "What's on this week?")}.get(
               kind, ("What's on this week?", "What's due soon?"))
    said = question.strip().lower().rstrip("?")
    return [q for q in out if q.lower().rstrip("?") != said][:3]


#: what a model writes for a screen that draws markdown: a code fence, a table's rule and its rows
_FENCE = re.compile(r"^\s*(```|~~~)")
_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_ROW = re.compile(r"^\s*\|.*\|\s*$")


def as_written(text: str, names) -> str:
    """Their names in their own case. A character who writes in lowercase
    wrote "dinner with dana" for their "Dinner with Dana" (Luna, 9 of 20 in a
    probe, 2026-12-23). A name of one word that is also an English word
    ("Work", "Gym") is left alone: lowercase it is just the word."""
    from assistant.stt.vocab import _english
    english = _english()
    for name in sorted({str(n) for n in names if n}, key=len, reverse=True):
        if len(name) < 3 or name.lower() == name or (" " not in name and name.lower() in english):
            continue
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", name, text, flags=re.I)
    return text


def tidy(text: str, card: dict | None = None) -> str:
    """The model's words as a screen shows them, which draws no markdown: no
    stars or hashes, one kind of bullet, and every line in the direction of
    the answer. Without that a line starting with a Hebrew title jumped to the
    other side, and the times after a title swapped places."""
    lines = []
    for line in text.splitlines():
        if _FENCE.match(line) or _RULE.match(line):
            continue                               # ``` and |---|---| draw as themselves on a plain screen (T31)
        if _ROW.match(line):                       # | a | b | -> a · b
            line = " \u00b7 ".join(c.strip() for c in line.strip().strip("|").split("|") if c.strip())
        line = re.sub(r"`([^`\n]+)`", r"\1", line)
        line = re.sub(r"^(\s*)#{1,6}\s+", r"\1", line)
        line = re.sub(r"^\s*[*+\-\u2022]\s+", "\u2022 ", line)
        lines.append(re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m[1] or m[2], line).rstrip())
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    first = _STRONG.search(out)
    if not first or not _RTL.search(out):
        return out
    names = {r["title"] for g in (card or {}).get("groups", []) for r in g["rows"]} | {
        t for g in (card or {}).get("groups", []) for t in g["tags"]}
    for name in sorted((n for n in names if _RTL.search(n)), key=len, reverse=True):
        out = out.replace(name, f"\u2068{name}\u2069")

    # the answer's way by its OWN words, the held titles left out: "פא עם עמית (due 22 Dec);
    # Work, Tue 22 Dec 09:30 to 18:00." began with a Hebrew title and was laid out right
    # to left, its hours and full stop at the wrong ends (Gil's phone, 2026-12-22)
    own = _STRONG.search(re.sub("\u2068[^\u2069]*\u2069", "", out)) or first
    mark = "\u200f" if _RTL.match(own[0]) else "\u200e"
    return "\n".join(mark + line if line else line for line in out.split("\n"))
