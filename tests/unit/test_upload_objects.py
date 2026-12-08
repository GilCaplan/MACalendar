"""An uploaded event or to-do is an OBJECT: the same object uploaded again is
updated, not copied and not ignored (Gil, 2026-12-08: "It should be object
dependent because if i change a field within a calendar object its still the
same object"). Every case, on a scratch calendar."""
from __future__ import annotations

import json

import pytest

from assistant.api import server

LUNCH = {"title": "Team lunch", "date": "2026-12-03", "start_time": "12:30", "end_time": "13:30"}


@pytest.fixture
def up(fresh_calendar):
    c = server.create_app().test_client()

    def send(events=(), todos=()):
        r = c.post("/upload", data=json.dumps({"events": list(events), "todos": list(todos)}),
                   content_type="application/json")
        assert r.status_code == 200, r.get_data(as_text=True)
        return r.get_json()
    return send


def _events(title=None):
    with server.get_db()._conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM events ORDER BY date, start_time")]
    return [r for r in rows if title is None or r["title"] == title]


def _todos():
    with server.get_db()._conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM todos")]


def _status(got):
    return [r["status"] for r in got["results"]]


# ------------------------------------------------------------- with an id
def test_an_id_makes_it_the_same_object_and_a_changed_field_updates_it(up):
    assert _status(up([{**LUNCH, "id": "lunch-1"}])) == ["created"]
    got = up([{**LUNCH, "id": "lunch-1"}])
    assert got["results"][0] == {**got["results"][0], "status": "skipped", "why": "unchanged"}
    got = up([{**LUNCH, "id": "lunch-1", "location": "Cafe", "start_time": "13:00", "end_time": "14:00"}])
    assert got["updated"] == 1 and got["results"][0]["changed"] == ["end_time", "location", "start_time"]
    rows = _events("Team lunch")
    assert len(rows) == 1 and rows[0]["location"] == "Cafe" and rows[0]["start_time"] == "13:00"


def test_an_id_follows_the_object_to_a_new_day_and_a_new_title(up):
    up([{**LUNCH, "id": 7}])                                      # a number is the same id as text
    got = up([{**LUNCH, "id": "7", "date": "2026-12-04", "title": "Team brunch"}])
    assert got["results"][0]["changed"] == ["date", "title"]
    assert [(r["title"], r["date"]) for r in _events()] == [("Team brunch", "2026-12-04")]


def test_different_ids_are_different_objects_even_when_alike(up):
    got = up([{**LUNCH, "id": "a"}, {**LUNCH, "id": "b", "start_time": "18:00", "end_time": "19:00"}])
    assert _status(got) == ["created", "created"] and len(_events("Team lunch")) == 2


# ------------------------------------------------------------- with no id
def test_no_id_same_file_twice_changes_nothing(up):
    up([LUNCH])
    got = up([LUNCH])
    assert got["created"] == 0 and got["updated"] == 0 and len(_events()) == 1


def test_no_id_a_changed_time_or_place_updates_the_same_event(up):
    up([LUNCH])
    got = up([{**LUNCH, "start_time": "13:00", "end_time": "14:00", "location": "Cafe"}])
    assert _status(got) == ["updated"] and len(_events()) == 1
    assert _events()[0]["start_time"] == "13:00" and _events()[0]["location"] == "Cafe"


def test_no_id_a_new_title_is_a_new_object(up):
    up([LUNCH])
    assert _status(up([{**LUNCH, "title": "Board lunch"}])) == ["created"]
    assert len(_events()) == 2


def test_no_id_two_alike_in_one_file_stay_two(up):
    two = [{**LUNCH, "title": "Standup", "start_time": "10:00", "end_time": "10:15"},
           {**LUNCH, "title": "Standup", "start_time": "14:00", "end_time": "14:15"}]
    assert _status(up(two)) == ["created", "created"]
    assert _status(up(two)) == ["skipped", "skipped"] and len(_events("Standup")) == 2


def test_no_id_never_rewrites_an_event_made_in_the_app(up):
    db = server.get_db()
    db.create_event_from_dict({**LUNCH, "title": "Standup", "start_time": "10:00", "end_time": "10:15",
                               "description": "mine"})
    got = up([{**LUNCH, "title": "Standup", "start_time": "14:00", "end_time": "14:15"}])
    assert _status(got) == ["created"]                             # a second one, not a move
    got = up([{**LUNCH, "title": "Standup", "start_time": "10:00", "end_time": "10:15", "description": "file"}])
    assert _status(got) == ["skipped"]
    assert [e["description"] for e in _events("Standup") if e["start_time"] == "10:00"] == ["mine"]


# ------------------------------------------------------------- repeating
def test_a_repeating_event_with_an_id_updates_its_series(up):
    weekly = {**LUNCH, "title": "Run", "date": "2026-12-06", "start_time": "07:00", "end_time": "08:00",
              "recurrence": "weekly", "recurrence_end": "2027-01-03", "id": "run"}
    up([weekly])
    n = len(_events("Run"))
    got = up([{**weekly, "recurrence_end": "2027-01-31", "location": "Park"}])
    assert got["results"][0]["status"] == "updated"
    assert set(got["results"][0]["changed"]) >= {"recurrence_end", "location"}
    runs = _events("Run")
    assert len(runs) > n and {r["location"] for r in runs} == {"Park"}
    got = up([{**weekly, "recurrence_end": "2027-01-31", "location": "Park", "date": "2026-12-13"}])
    assert got["results"][0]["changed"] == ["date"] and _events("Run")[0]["date"] == "2026-12-13"


# ------------------------------------------------------------- to-dos
def test_a_todo_with_an_id_is_updated(up):
    up(todos=[{"title": "Buy milk", "id": "milk"}])
    got = up(todos=[{"title": "Buy oat milk", "id": "milk", "priority": "high"}])
    assert got["results"][0]["changed"] == ["priority", "title"]
    assert [(t["title"], t["priority"]) for t in _todos()] == [("Buy oat milk", "high")]


def test_a_todo_with_no_id_takes_a_new_due_date(up):
    up(todos=[{"title": "Submit report", "due_date": "2026-12-10"}])
    got = up(todos=[{"title": "Submit report", "due_date": "2026-12-12", "notes": "two pages"}])
    assert _status(got) == ["updated"] and len(_todos()) == 1 and _todos()[0]["due_date"] == "2026-12-12"


# ------------------------------------------------------------- a mixed file
def test_a_mixed_file_reports_each_item(up):
    up([{**LUNCH, "id": "l"}], [{"title": "Milk", "id": "m"}])
    got = up([{**LUNCH, "id": "l", "location": "Cafe"}, {**LUNCH, "title": "New", "id": "n"},
              {**LUNCH, "id": "bad", "end_time": "11:00"}],
             [{"title": "Milk", "id": "m"}])
    assert _status(got) == ["updated", "created", "error", "skipped"]
    assert (got["created"], got["updated"], got["skipped"], got["errors"]) == (1, 1, 1, 1)


def test_both_screens_say_what_was_updated():
    import pathlib

    from assistant.calendar_ui.upload_dialog import summarise
    text = summarise(200, {"created": 0, "updated": 1, "skipped": 0, "errors": 0,
                           "results": [{"kind": "event", "index": 0, "status": "updated",
                                        "changed": ["location", "start_time"]}]})
    assert text.startswith("0 added, 1 updated") and "Event 1: updated location, start." in text
    swift = (pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/API/APIClient.swift").read_text()
    assert '(r["status"] as? String) == "updated"' in swift and "updated \\(changed.joined" in swift


def test_the_format_tells_people_about_ids():
    from assistant.upload import schema
    text = schema.FORMAT_PATH.read_text()
    assert "Each item is an object" in text and "`id`" in text
