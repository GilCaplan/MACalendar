"""The Tasks tab as a shipped description (T9 end state, the first built-in,
finished here as far as generic blocks go): add a task, the open ones as cards
with their due date, priority and list, Done, To calendar, and Edit (title,
priority, due, list, notes). Over the /todos routes; invented tasks, the Flask
test client, never the live API.

The PARITY list is what the hand-built Tasks screen does (Mac
`todo_view.py`, phone `Features/Tasks/`), covered or missing."""
from __future__ import annotations

import datetime

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, item_settings, request_for


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _cards():
    s = catalog.builtin("tasks")
    assert s is not None, "tasks.json ships and validates"
    return next(b for b in s.blocks if b.type == "cards" and b.source == "todos")


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "add a task": lambda: any(b.type == "form" and b.action == "todo.create" for b in catalog.builtin("tasks").blocks),
    "the open tasks with due date, priority and list": lambda: {"due_date", "priority", "list"}
    <= set(_cards().show),
    "tick a task done": lambda: "todo.toggle" in _cards().actions,
    "put a task on the calendar": lambda: "todo.to_event" in _cards().actions,
    "edit a task's title, priority, due date, list and notes": lambda: _cards().edit,
    "how many are open": lambda: any(b.type == "stat" for b in catalog.builtin("tasks").blocks),
    "tags: filter by one, add, remove; the tag history": None,
    "reorder by dragging; sort by priority or due date": None,
    "the completed ones: show, untick, clear": None,
    "delete a task (after a Yes)": lambda: "todo.delete" in _cards().actions,
    "quantities (x5); attachments": None,
    "link a task to an existing event, unlink it": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 5


def test_settings_are_checked():
    assert item_settings("todos", {"priority": "high", "due_date": "2030-05-01", "notes": "line 1\nline 2",
                                   "list": "general"}) == {
        "priority": "high", "due_date": "2030-05-01", "notes": "line 1\nline 2", "list": "general"}
    for bad in ({"priority": "urgent"}, {"due_date": "soon"}, {"list": "someday"}):
        with pytest.raises(ValueError):
            item_settings("todos", bad)
    assert request_for("tasks", "todo.to_event", None, 3)[:2] == ("POST", "/todos/3/event")


def test_add_edit_put_on_the_calendar_and_tick(api, tabs):
    tabs.act("tasks", "todo.create", {"title": "Renew passport"})
    data = tabs.view("tasks")["data"]
    item = data["open"]["items"][0]
    assert item["title"] == "Renew passport" and item["settings"]["priority"] == "none"
    assert data["left"]["value"] == 1 and data["open"]["edit"]["save"] == "todo.update"
    day = (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
    tabs.act("tasks", "todo.update", {"priority": "high", "due_date": day}, item["id"])
    got = tabs.view("tasks")["data"]["open"]["items"][0]
    assert (got["priority"], got["due_date"]) == ("high", day)
    tabs.act("tasks", "todo.to_event", None, item["id"])
    from assistant.db import get_db
    assert any(e["title"] == "Renew passport" for e in get_db().get_events_between(
        datetime.date.fromisoformat(day), datetime.date.fromisoformat(day)))
    tabs.act("tasks", "todo.toggle", None, item["id"])
    assert tabs.view("tasks")["data"]["open"]["items"] == []
