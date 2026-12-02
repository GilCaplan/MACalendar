"""The Coursework tab as a shipped description (T9 end state): open
assignments and courses as cards over the routes Coursework already has
(/courses, /assignments), through named actions; a form asks for what an
app's own item needs (spec.ADD_INPUTS), a course picked by its name.
Invented courses only, the Flask test client, never the live API.

The PARITY list is what the hand-built Coursework screen does (Mac
`coursework_view.py`, phone `CourseworkView.swift`), each line either covered
by the description (and checked here) or still missing, so the old screen
retires only when nothing is missing on either platform."""
from __future__ import annotations

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, TabError, request_for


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


def _spec():
    s = catalog.builtin("coursework")
    assert s is not None, "coursework.json ships and validates"
    return s


def _blocks(kind, **want):
    return [b for b in _spec().blocks if b.type == kind and all(getattr(b, k) == v for k, v in want.items())]


def _cards(source):
    return next(iter(_blocks("cards", source=source)), None)


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "list the courses": lambda: _cards("courses") is not None,
    "a course's number and how many assignments are open": lambda: {"number", "open"} <= set(_cards("courses").show),
    "add a course by name and number": lambda: bool(_blocks("form", action="course.create")),
    "list the open assignments with their course and due date": lambda: {"course", "due_date"}
    <= set(_cards("assignments").show),
    "tick an assignment done": lambda: "assignment.toggle" in _cards("assignments").actions,
    "add an assignment to a course, with a due date": lambda: bool(_blocks("form", action="assignment.create")),
    "a course's colour and partners (add, edit)": None,
    "delete a course (after a Yes; its assignments go with it)": lambda: "course.delete" in _cards("courses").actions,
    "edit a course, reorder the courses": None,
    "one course at a time: pick a course, see only its assignments": None,
    "delete an assignment (after a Yes)": lambda: "assignment.delete" in _cards("assignments").actions,
    "edit an assignment's title or due date": None,
    "show or hide completed assignments, clear the completed ones": None,
    "a due date coloured by how soon it is (overdue, today, this week)": None,
    "put an assignment on the calendar (an event on its due date)": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    # The PR lists these; the old screen stays until this list is empty.
    assert len(MISSING) == 7


def test_the_actions_are_fixed_routes():
    m, p, b = request_for("coursework", "course.create", {"title": " Algebra ", "number": "101"})
    assert (m, p, b["name"], b["number"]) == ("POST", "/courses", "Algebra", "101") and b["client_token"]
    m, p, b = request_for("coursework", "assignment.create", {"title": "Sheet 1", "course_id": "7",
                                                              "due_date": "2030-05-01"})
    assert (m, p, b["course_id"], b["due_date"]) == ("POST", "/assignments", 7, "2030-05-01")
    assert request_for("coursework", "assignment.toggle", None, 9)[:2] == ("PATCH", "/assignments/9/toggle")
    for bad in ({"title": "x"}, {"title": "x", "course_id": "1; drop"}, {"title": "", "course_id": "1"},
                {"title": "x", "course_id": "1", "due_date": "tomorrow"}):
        with pytest.raises(ValueError):
            request_for("coursework", "assignment.create", bad)
    with pytest.raises(ValueError):
        request_for("coursework", "course.create", {"title": "  "})


def test_the_view_reads_courses_and_assignments_and_the_actions_work(api, tabs):
    tabs.act("coursework", "course.create", {"title": "Algebra", "number": "101"})
    tabs.act("coursework", "course.create", {"title": "Physics"})
    view = tabs.view("coursework")
    pick = next(i for i in view["data"]["new_assignment"]["inputs"] if i["key"] == "course_id")
    assert pick["type"] == "pick" and [o["title"] for o in pick["options"]] == ["Algebra", "Physics"]
    algebra, physics = (o["id"] for o in pick["options"])
    tabs.act("coursework", "assignment.create", {"title": "Sheet 2", "course_id": physics})
    tabs.act("coursework", "assignment.create", {"title": "Sheet 1", "course_id": algebra, "due_date": "2030-05-01"})
    view = tabs.view("coursework")
    items = view["data"]["assignments"]["items"]
    assert [(a["title"], a["course"], a["due_date"]) for a in items] == [
        ("Sheet 1", "Algebra", "2030-05-01"), ("Sheet 2", "Physics", "")]           # dated first
    assert [(c["title"], c["number"], c["open"]) for c in view["data"]["courses"]["items"]] == [
        ("Algebra", "101", 1), ("Physics", "", 1)]
    assert [i["key"] for i in view["data"]["new_course"]["inputs"]] == ["title", "number"]
    tabs.act("coursework", "assignment.toggle", None, items[0]["id"])
    assert [a["title"] for a in tabs.view("coursework")["data"]["assignments"]["items"]] == ["Sheet 2"]
    with pytest.raises(TabError):
        tabs.act("coursework", "assignment.create", {"title": "No course"})
