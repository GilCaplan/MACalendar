"""An upload as people (and other apps) actually write it: a plain list,
other field names, times like 9am, a date-time in one field, no end, no
version. Brought to the format, then checked as strictly as ever (Gil,
2026-12-03: 'when i do upload with json format doesn't always work')."""
from __future__ import annotations

from assistant.upload import schema


def test_a_plain_list_with_other_names_and_times_is_brought_to_the_format():
    doc, ignored = schema.forgive([
        {"name": "Dentist", "start": "2026-12-08T09:30:00", "end": "2026-12-08 10:15", "notes": "bring card"},
        {"title": "Run", "day": "2026/12/09", "time": "7am", "duration": 45, "repeat": "Weekly", "id": 3},
        {"task": "Buy milk", "due": "2026-12-10", "priority": "HIGH", "tags": "home, #errands"},
    ])
    assert ignored == []                         # an id is the object's identity now (2026-12-08)
    assert doc["events"][1]["client_token"] == "3"
    ev = [schema.event(e) for e in doc["events"]]
    assert ev[0] == {"title": "Dentist", "date": "2026-12-08", "start_time": "09:30", "end_time": "10:15",
                     "description": "bring card"}
    assert (ev[1]["date"], ev[1]["start_time"], ev[1]["end_time"], ev[1]["recurrence"]) == (
        "2026-12-09", "07:00", "07:45", "weekly")
    td = schema.todo(doc["todos"][0])
    assert td == {"title": "Buy milk", "due_date": "2026-12-10", "priority": "high", "tags": ["home", "errands"]}


def test_tasks_and_items_and_no_version_are_taken_and_strict_checks_still_hold():
    doc, _ = schema.forgive({"tasks": [{"title": "A"}], "meta": {"x": 1}})
    assert schema.document(doc) == ([], [{"title": "A"}])
    doc, ignored = schema.forgive({"items": [{"title": "B", "date": "2026-12-08", "start_time": "9:00 pm"}]})
    assert schema.event(doc["events"][0])["start_time"] == "21:00" and ignored == []
    doc, _ = schema.forgive([{"title": "Bad", "date": "2026-12-08", "start": "25:00"}])
    try:
        schema.event(doc["events"][0])
        raise AssertionError("a 25:00 start must still be refused")
    except schema.ItemError as e:
        assert "required" in str(e) or "start_time" in str(e)


def test_the_route_names_back_what_it_left_out(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    r = api.post("/upload", json={"events": [{"title": "Walk", "date": "2026-12-08", "start": "8am",
                                              "mood": "good"}]})
    body = r.get_json()
    assert r.status_code == 200 and body.get("ignored_fields") == ["mood"]


def test_a_pasted_answer_with_a_fence_and_curly_quotes_is_read(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    pasted = "```json\n{\u201ctodos\u201d: [{\u201ctitle\u201d: \u201cCall mum\u201d}]}\n```"
    r = api.post("/upload", data=("\ufeff" + pasted).encode(), content_type="application/json")
    assert r.status_code == 200 and r.get_json()["created"] == 1
