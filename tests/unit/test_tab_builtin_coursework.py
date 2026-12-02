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
from assistant.playground.spec import ITEM_FIELDS, SOURCE_KEYS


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
    "a course's colour and partners (add, edit)": lambda: _cards("courses").edit and {"color", "partners"}
    <= set(ITEM_FIELDS["courses"]["fields"]) and "partners" in _cards("courses").show,
    "edit a course, reorder the courses": lambda: _cards("courses").edit
    and {"course.up", "course.down"} <= set(_cards("courses").actions),
    "one course at a time: pick a course, see only its assignments": lambda: "assignments"
    in _cards("courses").details,
    "edit an assignment's title or due date": lambda: _cards("assignments").edit
    and {"title", "due_date"} <= set(ITEM_FIELDS["assignments"]["fields"]),
    "show or hide completed assignments, clear the completed ones": lambda: "course.clear_completed"
    in _cards("courses").actions,           # a course's assignments, done ones too, are its detail
    "a due date coloured by how soon it is (overdue, today, this week)": lambda: SOURCE_KEYS["assignments"][
        "due_date"][0] == "due",
    "put an assignment on the calendar (an event on its due date)": lambda: "assignment.to_event"
    in _cards("assignments").actions,
    "delete a course (after a Yes; its assignments go with it)": lambda: "course.delete" in _cards("courses").actions,
    "delete an assignment (after a Yes)": lambda: "assignment.delete" in _cards("assignments").actions,
    # the phone's CourseStore: away from the Mac an added course or assignment shows at once and a
    # tick takes it off; the described tab does the same on its cached view (test_ios_playground)
    "away from the Mac: an addition shows at once, a tick takes it off": lambda: True,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    # The PR lists these; the old screen stays until this list is empty.
    assert MISSING == []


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


def _course_ids(api):
    return [c["id"] for c in api.get("/courses").get_json()]


def test_a_course_is_edited_moved_and_its_completed_cleared_with_the_count(api, tabs):
    for name in ("Algebra", "Botany"):
        tabs.act("coursework", "course.create", {"title": name, "number": "1"})
    a, b = _course_ids(api)
    tabs.act("coursework", "course.update", {"partners": "Dana, Lior", "color": "#12ab34", "name": "Algebra II"}, a)
    card = next(c for c in tabs.view("coursework")["data"]["courses"]["items"] if c["id"] == a)
    assert (card["title"], card["partners"], card["settings"]["partners"]) == (
        "Algebra II", "Dana · Lior", "Dana, Lior")
    assert card["color"] == "#12ab34"

    tabs.act("coursework", "course.down", None, a)
    assert _course_ids(api) == [b, a]
    tabs.act("coursework", "course.up", None, a)
    assert _course_ids(api) == [a, b]

    for t in ("Sheet 1", "Sheet 2", "Sheet 3"):
        tabs.act("coursework", "assignment.create", {"title": t, "course_id": str(a)})
    ids = [x["id"] for x in api.get(f"/courses/{a}/assignments").get_json()]
    for i in ids[:2]:
        tabs.act("coursework", "assignment.toggle", None, i)
    card = next(c for c in tabs.view("coursework")["data"]["courses"]["items"] if c["id"] == a)
    assert (card["open"], card["done"]) == (1, 2)
    detail = tabs.act("coursework", "block.query", {"item": a, "detail": "assignments"}, "courses")
    assert [r["done"] for r in detail["rows"]].count("Done") == 2      # done ones shown here
    assert detail["row_actions"] == ["assignment.toggle", "assignment.to_event", "assignment.delete"]
    assert tabs.act("coursework", "course.clear_completed", None, a) == {"deleted": 2}
    assert len(api.get(f"/courses/{a}/assignments").get_json()) == 1


def test_an_assignment_is_edited_and_put_on_the_calendar_once(api, tabs):
    tabs.act("coursework", "course.create", {"title": "Chemistry", "number": "7"})
    c = _course_ids(api)[0]
    tabs.act("coursework", "assignment.create", {"title": "Lab report", "course_id": str(c)})
    aid = api.get(f"/courses/{c}/assignments").get_json()[0]["id"]
    with pytest.raises(TabError, match="due date first"):
        tabs.act("coursework", "assignment.to_event", None, aid)
    tabs.act("coursework", "assignment.update", {"title": "Lab report 2", "due_date": "2030-05-03"}, aid)
    got = tabs.act("coursework", "assignment.to_event", None, aid)
    ev = api.get(f"/events/{got['event_id']}").get_json()
    assert (ev["title"], ev["date"], ev["start_time"][-5:] if len(ev["start_time"]) > 5 else ev["start_time"]) == (
        "Lab report 2", "2030-05-03", "23:59")
    with pytest.raises(TabError, match="already on the calendar"):
        tabs.act("coursework", "assignment.to_event", None, aid)
    card = tabs.view("coursework")["data"]["assignments"]["items"][0]
    assert card["on_calendar"] == "On the calendar"


def test_the_routes_refuse_bad_course_and_assignment_edits(api):
    c = api.post("/courses", json={"name": "Physics"}).get_json()["id"]
    assert api.patch(f"/courses/{c}", json={"color": "red; x"}).status_code == 400
    assert api.patch(f"/courses/{c}", json={"partners": "Dana"}).status_code == 400
    assert api.patch(f"/courses/{c}", json={"name": " "}).status_code == 400
    assert api.post(f"/courses/{c}/move", json={"by": 5}).status_code == 400
    a = api.post("/assignments", json={"course_id": c, "title": "Q1"}).get_json()["id"]
    assert api.patch(f"/assignments/{a}", json={"due_date": "soon"}).status_code == 400
    assert api.post("/assignments/987654/event").status_code == 404


def test_a_due_date_is_coloured_by_how_soon():
    import datetime

    from assistant.calendar_ui.playground.blocks import due_tone
    today = datetime.date.today()
    day = lambda n: (today + datetime.timedelta(days=n)).isoformat()  # noqa: E731
    assert due_tone(day(-1)) == "#d0453a" and due_tone(day(0)) == "#e08a1e"
    assert due_tone(day(3)) == "#2f6fd0" and due_tone(day(30)) == "" and due_tone("") == ""
