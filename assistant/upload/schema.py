"""What an uploaded JSON file may say, checked before anything is written.

The upload is the most exposed input the assistant takes (TASKS 68, 64): a
whole file from outside, straight to the database. So every field is from a
fixed list, every value is checked for type, format and range, strings are
cleaned and capped, and an item that fails says WHICH field and why — never
echoing what it held. Nothing here writes; `apply.py` does, item by item.

    {"version": 1,
     "events": [{"title", "date", "start_time", "end_time", ...}],
     "todos":  [{"title", ...}]}
"""
from __future__ import annotations

import datetime as _dt
import pathlib
import re

from assistant.common.wordlists import WEEKDAY_INDEX

VERSION = 1
MAX_BODY_BYTES = 1024 * 1024
#: The format, word for word: what the "Copy format" buttons put on the
#: clipboard, enough for a person or an AI to write a file that uploads.
FORMAT_PATH = pathlib.Path(__file__).with_name("FORMAT.md")
MAX_ITEMS = 500
RECURRENCES = ("daily", "weekly", "monthly", "yearly")
PRIORITIES = ("none", "low", "medium", "high")

#: field -> max length, for free text
_EVENT_TEXT = {"title": 200, "location": 300, "description": 5000, "category": 60}
_TODO_TEXT = {"title": 200, "notes": 5000, "list_name": 40}
_EVENT_FIELDS = set(_EVENT_TEXT) | {"date", "start_time", "end_time", "attendees", "recurrence",
                                    "recurrence_end", "recur_days", "recur_every", "reminder_minutes",
                                    "color", "client_token"}
_TODO_FIELDS = set(_TODO_TEXT) | {"due_date", "priority", "tags", "quantity", "client_token"}

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩]")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_TOKEN = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


class ItemError(ValueError):
    """One item is unusable. The message names the field, never its value."""


def clean_text(value, field: str, max_len: int, *, multiline: bool = False) -> str:
    if not isinstance(value, str):
        raise ItemError(f"{field} must be text")
    if not multiline:
        value = re.sub(r"[\r\n\t]", " ", value)
    value = _CONTROL.sub("", value).strip()
    if len(value) > max_len:
        raise ItemError(f"{field} is longer than {max_len} characters")
    return value


def _date(value, field: str) -> str:
    if not isinstance(value, str):
        raise ItemError(f"{field} must be a date, YYYY-MM-DD")
    try:
        d = _dt.date.fromisoformat(value)
    except ValueError:
        raise ItemError(f"{field} must be a date, YYYY-MM-DD") from None
    if not 1900 <= d.year <= 2200 or len(value) != 10:
        raise ItemError(f"{field} must be a date, YYYY-MM-DD")
    return value


def _time(value, field: str) -> str:
    if not isinstance(value, str) or not _TIME.match(value):
        raise ItemError(f"{field} must be a time, HH:MM")
    return value


def _int(value, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ItemError(f"{field} must be a whole number from {low} to {high}")
    return value


def _names(value, field: str, max_items: int, max_len: int) -> list[str]:
    if isinstance(value, str):
        value = [v for v in value.split(",")]
    if not isinstance(value, list) or len(value) > max_items:
        raise ItemError(f"{field} must be a list of at most {max_items} names")
    out = [clean_text(v, field, max_len) for v in value]
    return [v for v in out if v]


def _unknown(item: dict, allowed: set) -> None:
    extra = set(item) - allowed
    if extra:
        # Field NAMES are checked against a fixed list, so naming them is safe
        # only after confirming each is a short plain word.
        shown = sorted(k for k in extra if isinstance(k, str) and re.fullmatch(r"[a-z_]{1,32}", k))
        raise ItemError("unknown field(s): " + (", ".join(shown) if shown else "(unprintable)"))


def event(item) -> dict:
    """A clean POST /events body, or ItemError."""
    if not isinstance(item, dict):
        raise ItemError("each event must be an object")
    _unknown(item, _EVENT_FIELDS)
    for f in ("title", "date", "start_time", "end_time"):
        if f not in item:
            raise ItemError(f"{f} is required")
    out = {"title": clean_text(item["title"], "title", _EVENT_TEXT["title"]),
           "date": _date(item["date"], "date"),
           "start_time": _time(item["start_time"], "start_time"),
           "end_time": _time(item["end_time"], "end_time")}
    if not out["title"]:
        raise ItemError("title is empty")
    if out["end_time"] <= out["start_time"]:
        raise ItemError("end_time must be after start_time")
    for f in ("location", "description", "category"):
        if f in item:
            out[f] = clean_text(item[f], f, _EVENT_TEXT[f], multiline=f == "description")
    if "attendees" in item:
        out["attendees"] = ", ".join(_names(item["attendees"], "attendees", 50, 100))
    if "recurrence" in item:
        if item["recurrence"] not in RECURRENCES:
            raise ItemError("recurrence must be one of " + "|".join(RECURRENCES))
        out["recurrence"] = item["recurrence"]
    if "recurrence_end" in item:
        if "recurrence" not in out:
            raise ItemError("recurrence_end needs recurrence")
        out["recurrence_end"] = _date(item["recurrence_end"], "recurrence_end")
        if out["recurrence_end"] < out["date"]:
            raise ItemError("recurrence_end must not be before date")
    if "recur_days" in item:
        if out.get("recurrence") != "weekly":
            raise ItemError("recur_days needs recurrence weekly")
        days = [d.lower() for d in _names(item["recur_days"], "recur_days", 7, 12)]
        if not days or any(d not in WEEKDAY_INDEX for d in days):
            raise ItemError("recur_days must be weekday names, e.g. sunday")
        out["recur_days"] = days
    if "recur_every" in item:
        if "recurrence" not in out:
            raise ItemError("recur_every needs recurrence")
        out["recur_every"] = _int(item["recur_every"], "recur_every", 1, 99)
    if "reminder_minutes" in item:
        out["reminder_minutes"] = _int(item["reminder_minutes"], "reminder_minutes", 0, 10080)
    if "color" in item:
        if not isinstance(item["color"], str) or not _COLOR.match(item["color"]):
            raise ItemError("color must be #RRGGBB")
        out["color"] = item["color"]
    if "client_token" in item:
        out["client_token"] = _token(item["client_token"])
    return out


def todo(item) -> dict:
    """A clean POST /todos body, or ItemError."""
    if not isinstance(item, dict):
        raise ItemError("each to-do must be an object")
    _unknown(item, _TODO_FIELDS)
    if "title" not in item:
        raise ItemError("title is required")
    out = {"title": clean_text(item["title"], "title", _TODO_TEXT["title"])}
    if not out["title"]:
        raise ItemError("title is empty")
    if "notes" in item:
        out["notes"] = clean_text(item["notes"], "notes", _TODO_TEXT["notes"], multiline=True)
    if "list_name" in item:
        out["list_name"] = clean_text(item["list_name"], "list_name", _TODO_TEXT["list_name"]) or "today"
    if "due_date" in item:
        out["due_date"] = _date(item["due_date"], "due_date")
    if "priority" in item:
        if item["priority"] not in PRIORITIES:
            raise ItemError("priority must be one of " + "|".join(PRIORITIES))
        out["priority"] = item["priority"]
    if "tags" in item:
        out["tags"] = _names(item["tags"], "tags", 10, 40)
    if "quantity" in item:
        out["quantity"] = _int(item["quantity"], "quantity", 1, 999)
    if "client_token" in item:
        out["client_token"] = _token(item["client_token"])
    return out


def _token(value) -> str:
    if not isinstance(value, str) or not _TOKEN.match(value):
        raise ItemError("client_token must be 1-64 letters, digits or _ . : -")
    return value


#: other names people (and other apps) give the same fields
_EVENT_ALIASES = {"name": "title", "summary": "title", "day": "date", "start": "start_time", "from": "start_time",
                  "time": "start_time", "start_at": "start_time", "starts": "start_time", "end": "end_time",
                  "to": "end_time", "end_at": "end_time", "ends": "end_time", "notes": "description",
                  "details": "description", "place": "location", "where": "location", "repeat": "recurrence",
                  "repeats": "recurrence", "until": "recurrence_end", "reminder": "reminder_minutes",
                  "colour": "color", "days": "recur_days", "id": "client_token", "uid": "client_token",
                  "key": "client_token"}
_TODO_ALIASES = {"name": "title", "task": "title", "list": "list_name", "due": "due_date", "deadline": "due_date",
                 "note": "notes", "description": "notes", "details": "notes", "tag": "tags", "count": "quantity",
                 "id": "client_token", "uid": "client_token", "key": "client_token"}
_CLOCK = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?\s*$", re.IGNORECASE)


def _clock(value):
    """'9:30', '9am', '9:30 pm', '21:00:00' -> 'HH:MM'; anything else unchanged (the strict check says why)."""
    if not isinstance(value, str):
        return value
    m = _CLOCK.match(value)
    if not m:
        return value
    h, mins, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower().replace(".", "")
    if half == "pm" and h < 12:
        h += 12
    if half == "am" and h == 12:
        h = 0
    return f"{h:02d}:{mins:02d}" if 0 <= h <= 23 and 0 <= mins <= 59 else value


def _day(value):
    """'2026/12/03' or an ISO date-time -> 'YYYY-MM-DD'; anything else unchanged."""
    if isinstance(value, str):
        v = value.strip().replace("/", "-")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}([T ].*)?", v):
            return v[:10]
    return value


def _rename(item: dict, aliases: dict, allowed: set, ignored: set) -> dict:
    out = {}
    for k, v in item.items():
        key = aliases.get(k.lower(), k.lower()) if isinstance(k, str) else k
        if key in allowed and key not in out:
            out[key] = v
        elif isinstance(k, str) and re.fullmatch(r"[A-Za-z_]{1,32}", k):
            ignored.add(k)
        else:
            ignored.add("(unprintable)")
    return out


def _key_text(out: dict) -> None:
    """An object's id written as a number ("id": 7) is the same id as text."""
    v = out.get("client_token")
    if isinstance(v, int) and not isinstance(v, bool):
        out["client_token"] = str(v)


def _forgive_event(item, ignored: set):
    if not isinstance(item, dict):
        return item
    raw = dict(item)
    for k in ("start", "start_at", "starts", "start_time"):          # a date-time in one field
        v = raw.get(k)
        if isinstance(v, str) and re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2}[T ]\d{1,2}:\d{2}.*", v.strip()):
            raw.setdefault("date", v.strip()[:10].replace("/", "-"))
            raw[k] = v.strip()[11:16]
    for k in ("end", "end_at", "ends", "end_time"):
        v = raw.get(k)
        if isinstance(v, str) and re.fullmatch(r"\d{4}[-/]\d{2}[-/]\d{2}[T ]\d{1,2}:\d{2}.*", v.strip()):
            raw[k] = v.strip()[11:16]
    duration = raw.pop("duration_minutes", None) if "duration_minutes" in raw else raw.pop("duration", None)
    out = _rename(raw, _EVENT_ALIASES, _EVENT_FIELDS, ignored)
    _key_text(out)
    for k in ("start_time", "end_time"):
        if k in out:
            out[k] = _clock(out[k])
    for k in ("date", "recurrence_end"):
        if k in out:
            out[k] = _day(out[k])
    if isinstance(out.get("recurrence"), str):
        out["recurrence"] = out["recurrence"].strip().lower()
    if "start_time" in out and "end_time" not in out and _TIME.match(str(out["start_time"])):
        mins = duration if isinstance(duration, int) and not isinstance(duration, bool) and 1 <= duration <= 1440 else 60
        h, m = map(int, str(out["start_time"]).split(":"))
        end = min(h * 60 + m + mins, 23 * 60 + 59)            # no end said: an hour (or its duration)
        out["end_time"] = f"{end // 60:02d}:{end % 60:02d}"
    return out


def _forgive_todo(item, ignored: set):
    if not isinstance(item, dict):
        return item
    out = _rename(item, _TODO_ALIASES, _TODO_FIELDS, ignored)
    _key_text(out)
    if "due_date" in out:
        out["due_date"] = _day(out["due_date"])
    if isinstance(out.get("priority"), str):
        out["priority"] = out["priority"].strip().lower()
    if isinstance(out.get("quantity"), str) and out["quantity"].strip().isdigit():
        out["quantity"] = int(out["quantity"])
    if isinstance(out.get("tags"), str):
        out["tags"] = [t.strip().lstrip("#") for t in re.split(r"[,\s]+", out["tags"]) if t.strip()]
    return out


def forgive(doc) -> tuple[object, list[str]]:
    """The file as people (and other apps) actually write it, brought to the
    format before the strict checks: a plain list of items (each an event when
    it has a date and a start, else a to-do), `tasks` or `items` for the lists,
    other common field names, times like 9:30 or 9am, date-times, no end (an
    hour), no version. Fields still unknown are left out and named back.
    Every value is then checked as strictly as before."""
    ignored: set[str] = set()
    if isinstance(doc, list):
        events = [i for i in doc if isinstance(i, dict) and ("date" in i or "day" in i or "start" in i)
                  and any(k in i for k in ("start_time", "start", "time", "from", "start_at"))]
        doc = {"events": events, "todos": [i for i in doc if not any(i is e for e in events)]}
    if isinstance(doc, dict):
        doc = dict(doc)
        for alias in ("tasks", "to_dos", "to-dos"):
            if alias in doc and "todos" not in doc:
                doc["todos"] = doc.pop(alias)
        if "items" in doc and "events" not in doc and "todos" not in doc:
            return forgive(doc.pop("items"))
        for k in list(doc):
            if k not in ("version", "events", "todos"):
                ignored.add(k if isinstance(k, str) and re.fullmatch(r"[A-Za-z_]{1,32}", k) else "(unprintable)")
                doc.pop(k)
        if isinstance(doc.get("events"), list):
            doc["events"] = [_forgive_event(i, ignored) for i in doc["events"]]
        if isinstance(doc.get("todos"), list):
            doc["todos"] = [_forgive_todo(i, ignored) for i in doc["todos"]]
    return doc, sorted(ignored)


def document(doc) -> tuple[list, list]:
    """The file's two lists, after the checks that refuse the WHOLE file:
    not an object, a wrong version, unknown top-level keys, lists that are
    not lists, or too many items. Items themselves are checked one by one."""
    if not isinstance(doc, dict):
        raise ValueError("the file must be a JSON object")
    if set(doc) - {"version", "events", "todos"}:
        raise ValueError("the file may only hold version, events and todos")
    if doc.get("version", VERSION) != VERSION:
        raise ValueError(f"version must be {VERSION}")
    events, todos = doc.get("events", []), doc.get("todos", [])
    if not isinstance(events, list) or not isinstance(todos, list):
        raise ValueError("events and todos must be lists")
    if len(events) + len(todos) > MAX_ITEMS:
        raise ValueError(f"at most {MAX_ITEMS} items per file")
    return events, todos
