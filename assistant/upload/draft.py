"""Draft with AI: a person's words in, an upload file out — written, never applied.

The "Draft with AI" button (T24) used to be "copy the format, paste it into a
chat app with your request, paste the answer back". This does that round trip
with the local model: ONE schema-constrained call, given the upload format,
today's date and the person's words, returns a file in the format of
`schema.py`. Nothing is written — the answer goes back into the upload box,
where the person reads it, edits it and presses Upload, and `POST /upload`
checks it as strictly as any file.

So this is not a second brain: it does not parse commands or execute
anything, and the engine is not involved. It is a writing aid for a
structured file, and `check` is the same validators the upload runs, dry.
"""
from __future__ import annotations

import datetime as _dt
import json
import re

from assistant.upload import schema

#: the most text one draft takes — a page of notes, not a book
MAX_TEXT = 4000

_DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
_TIME = {"type": "string", "pattern": r"^([01]\d|2[0-3]):[0-5]\d$"}
#: the person's own words for one item, copied — not part of the upload
#: format: it is how the answer is held to the text, and taken off after
_SAID = {"type": "string"}


def json_schema() -> dict:
    """The model's output shape, built from the upload's own field lists so
    the two cannot drift (a test holds every property to `schema.py`)."""
    event = {
        "type": "object",
        "properties": {
            "said": _SAID, "title": {"type": "string"}, "date": _DATE,
            "start_time": _TIME, "end_time": _TIME, "location": {"type": "string"},
            "recurrence": {"type": "string", "enum": list(schema.RECURRENCES)},
            "recurrence_end": _DATE,
            "recur_days": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["said", "title", "date", "start_time", "end_time"],
    }
    todo = {
        "type": "object",
        "properties": {
            "said": _SAID, "title": {"type": "string"}, "due_date": _DATE,
            "priority": {"type": "string", "enum": list(schema.PRIORITIES)},
        },
        "required": ["said", "title"],
    }
    return {"type": "object",
            "properties": {"events": {"type": "array", "items": event},
                           "todos": {"type": "array", "items": todo}},
            "required": ["events", "todos"]}


_SYSTEM = """You turn a person's notes into a file of calendar events and to-dos.
Write only what the text says: never invent an item, a date, a time or a place.
Each thing the text asks for is ONE item, and its "said" is the text's own words
for it, copied exactly.
An item with a day AND a time of day is an event; anything else is a to-do
(give it due_date when it names a day). An event with no end said lasts one hour.
Dates are YYYY-MM-DD and times are 24-hour HH:MM. Take every date for a weekday
or "tomorrow" from the table of dates below, never working one out yourself:
a weekday alone ("friday", "by friday") is the soonest one in the table.
Something that repeats at a time of day ("every sunday 7am") is ONE event:
date is its first day, recurrence is daily|weekly|monthly|yearly, recur_days
(weekday names, e.g. "sunday") only with weekly ("every weekday" is weekly,
monday to friday), and recurrence_end only when the text says when it stops.
Never write a repeating thing out day by day. Titles are short, in the
person's own words."""


def _prompt(text: str, today, categories: list[str]) -> str:
    days = [today + _dt.timedelta(days=i) for i in range(15)]
    lines = [f"Today is {today:%A} {today.isoformat()}. The next two weeks:",
             *(f"  {d:%A} {d.isoformat()}" + (" (tomorrow)" if i == 1 else "")
               for i, d in enumerate(days))]
    if categories:
        lines.append("The person's event categories: " + ", ".join(categories[:30]) + ".")
    return "\n".join(lines) + "\n\nThe notes:\n" + text


def check(doc) -> tuple[list[str], list[str]]:
    """(problems, ignored fields) — `POST /upload`'s checks without writing.
    A problem names the item and the field, as the upload's answer would."""
    doc, ignored = schema.forgive(doc)
    try:
        events, todos = schema.document(doc)
    except ValueError as e:
        return [str(e)], ignored
    problems = []
    for kind, items, judge in (("Event", events, schema.event), ("To-do", todos, schema.todo)):
        for i, item in enumerate(items):
            try:
                judge(item)
            except schema.ItemError as e:
                problems.append(f"{kind} {i + 1}: {e}")
    return problems, ignored


_WORD = re.compile(r"[^\W\d_]{3,}", re.UNICODE)


def _words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


#: words that say a time of day, besides a digit
_CLOCK_WORDS = {"noon", "midday", "midnight"}
#: words that say a thing repeats
_REPEAT_WORDS = {"every", "each", "daily", "weekly", "weekdays", "weekday"}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _hour_said(start, text: str) -> bool:
    """Whether the text says the event's hour at all — "9", "09:30", "9pm",
    "21:00", "noon". A time found nowhere in it is the model's invention."""
    m = re.match(r"^(\d{2}):\d{2}$", str(start or ""))
    if not m:
        return True                             # no usable time: the upload's check says so
    h = int(m.group(1))
    if h == 12 and set(re.findall(r"[a-z]+", text.lower())) & _CLOCK_WORDS:
        return True
    hours = {h, h % 12 or 12}
    return any(int(n) in hours for n in re.findall(r"(?<![\d:])(\d{1,2})(?=\D|$)", text))


def _repair(kind: str, item: dict, said: str, text: str, today) -> str:
    """Three readings the model gets wrong, corrected from the words, never
    from a guess: a time the text never says (the event becomes a to-do on
    its day), weekdays and repeats that disagree ("every monday" with no
    repeat is weekly; two or more days is weekly; one day alone is the day), and a lone weekday
    pushed a week late ("by friday" is this friday; "next friday" is left)."""
    words = set(re.findall(r"[a-z]+", said.lower()))
    if kind == "events" and not _hour_said(item.get("start_time"), text):
        # a time nobody said ("call the bank" at 09:00): a to-do on that day
        day = item.get("date")
        for k in ("date", "start_time", "end_time", "location", "recurrence",
                  "recurrence_end", "recur_days"):
            item.pop(k, None)
        if day:
            item["due_date"] = day
        kind = "todos"
    named = [d for d in _WEEKDAYS if d in words]
    if kind == "events" and "every" in words and named and not item.get("recurrence"):
        item["recurrence"], item["recur_days"] = "weekly", named     # "every monday", written as one day
    if kind == "events" and item.get("recur_days") and not item.get("recurrence"):
        days = item["recur_days"]
        if words & _REPEAT_WORDS or (isinstance(days, list) and len(days) > 1):
            item["recurrence"] = "weekly"      # "every sunday and wednesday": one event can't be on two days
        else:
            item.pop("recur_days")             # "thursday" is the day, not a repeat
    key = "date" if kind == "events" else "due_date"
    if len(named) == 1 and not words & (_REPEAT_WORDS | {"next", "after", "following"}) \
            and isinstance(item.get(key), str):
        try:
            got = _dt.date.fromisoformat(item[key])
        except ValueError:
            return kind
        soonest = today + _dt.timedelta(days=(_WEEKDAYS.index(named[0]) - today.weekday()) % 7)
        if got.weekday() == soonest.weekday() and got > soonest:
            item[key] = soonest.isoformat()     # "by friday" is this friday
    return kind


def _tidy(raw: dict, text: str, today) -> tuple[dict, list[str]]:
    """(the file a person reads, warnings). Each item's "said" is used, then
    taken off: an item whose words are not in the text is pointed out (said,
    not removed: the person decides), a second item for the SAME words — a
    series written out day by day — is dropped and counted, and `_repair`
    corrects what the words contradict. Empty optional fields go; the
    version comes first; an empty list is left out."""
    told, seen, repeats = _words(text), set(), 0
    lists: dict = {"events": [], "todos": []}
    doubtful: list = []
    for key in ("events", "todos"):
        for item in raw.get(key) or []:
            if not isinstance(item, dict):
                continue
            said = str(item.pop("said", "") or "").strip()
            mark = " ".join(said.lower().split())
            if said and mark in seen:
                repeats += 1
                continue
            seen.add(mark)
            item = {k: v for k, v in item.items() if v not in ("", [], None, "null")}
            kind = _repair(key, item, said, text, today)
            lists[kind].append(item)
            words = _words(said) or _words(str(item.get("title", "")))
            if words and len(words & told) * 2 < len(words):
                doubtful.append(item)
    out: dict = {"version": schema.VERSION}
    out.update({k: v for k, v in lists.items() if v})
    warnings = [f"{'Event' if k == 'events' else 'To-do'} {i + 1}: it is not in your text — check it"
                for k, v in lists.items() for i, item in enumerate(v)
                if any(item is d for d in doubtful)]
    if repeats:
        warnings.append(f"{repeats} {'copy' if repeats == 1 else 'copies'} of the same item "
                        f"{'was' if repeats == 1 else 'were'} left out")
    return out, warnings


def draft(text: str, cfg, *, today=None, categories: list[str] | None = None, call=None) -> dict:
    """{json, problems, ignored, warnings} for the person's words. Raises
    ValueError for empty or too-long text; model errors (AssistantError)
    pass through for the route to answer. `call` is the model, for tests."""
    text = (text or "").strip()
    if not text:
        raise ValueError("write what to add first")
    if len(text) > MAX_TEXT:
        raise ValueError(f"that is longer than {MAX_TEXT} characters")
    if today is None:
        from assistant import clock
        today = clock.today()
    if call is None:
        from assistant.engine import llm as _llm
        def call(system, user, shape):
            return _llm.call_json(cfg, system, user, shape)[0]
    try:
        raw = call(_SYSTEM, _prompt(text, today, categories or []), json_schema())
    except ValueError as e:                     # unreadable answer: the model's fault, not the text's
        from assistant.exceptions import ParseError
        raise ParseError("the model's answer was not readable") from e
    doc, warnings = _tidy(raw if isinstance(raw, dict) else {}, text, today)
    problems, ignored = check(doc)
    return {"json": json.dumps(doc, indent=2, ensure_ascii=False),
            "problems": problems, "ignored": ignored, "warnings": warnings,
            "count": len(doc.get("events", [])) + len(doc.get("todos", []))}
