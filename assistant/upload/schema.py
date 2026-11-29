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
                                    "recurrence_end", "recur_days", "reminder_minutes",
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
