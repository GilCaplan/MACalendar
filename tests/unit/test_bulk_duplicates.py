"""The bulk duplicate rule (Gil, 2026-12-01), on every bulk path: an upload,
applying a saved plan, the Mac's calendar importer. An event is a duplicate
of another with the same title (capitals and spacing ignored), the same day
and the same start time; per single event, so a series keeps its new
occurrences and drops the ones already there. An open to-do is a duplicate of
one with the same title, list and due date. Forms and voice are NOT covered:
they make exactly what was asked. Invented events only."""
from __future__ import annotations

import datetime as dt
import json

import pytest

D = dt.date


def _ev(db, title, date, start="09:30", end="18:00", **kw):
    return db.create_event_from_dict({
        "title": title, "date": date, "start_time": start, "end_time": end, "attendees": "",
        "location": "", "description": "", "recurrence": kw.get("recurrence", ""),
        "recurrence_end": kw.get("recurrence_end", ""), **({"recur_days": kw["recur_days"]} if "recur_days" in kw else {})})


def _titles_on(db, date):
    return sorted(e["title"] for e in db.get_events_for_day(D.fromisoformat(date)))


# -- the rule ------------------------------------------------------------------

def test_same_title_day_and_start_is_a_duplicate_whatever_the_end(fresh_calendar):
    db = fresh_calendar
    eid = _ev(db, "Shift block", "2027-01-04", "09:30", "18:00")
    assert db.duplicate_event("  shift   BLOCK ", "2027-01-04", "09:30") == eid    # case, spacing
    assert db.duplicate_event("Shift block", "2027-01-04", "09:30") == eid          # end not compared
    assert db.duplicate_event("Shift block", "2027-01-04", "10:00") is None         # other start
    assert db.duplicate_event("Shift block", "2027-01-05", "09:30") is None         # other day
    assert db.duplicate_event("Shift blocks", "2027-01-04", "09:30") is None        # other title


def test_an_occurrence_of_a_series_counts_like_any_event(fresh_calendar):
    db = fresh_calendar
    _ev(db, "Shift block", "2027-01-03", recurrence="weekly",
        recur_days=["sunday", "monday"], recurrence_end="2027-01-31")
    assert db.duplicate_event("Shift block", "2027-01-11", "09:30") is not None    # a Monday occurrence
    assert db.duplicate_event("Shift block", "2027-01-12", "09:30") is None        # a Tuesday


def test_an_open_todo_matches_on_title_list_and_due_date_and_a_done_one_never(fresh_calendar):
    db = fresh_calendar
    tid = db.create_todo("Buy milk", list_name="today", due_date="2027-01-04")
    assert db.duplicate_todo("buy  MILK", "today", "2027-01-04") == tid
    assert db.duplicate_todo("Buy milk", "general", "2027-01-04") is None
    assert db.duplicate_todo("Buy milk", "today", "") is None
    db.toggle_todo_complete(tid)
    assert db.duplicate_todo("Buy milk", "today", "2027-01-04") is None


# -- upload ------------------------------------------------------------------

@pytest.fixture
def upload(fresh_calendar):
    from assistant.api import server
    c = server.create_app().test_client()

    def send(doc):
        return c.post("/upload", data=json.dumps({"version": 1, **doc}),
                      content_type="application/json").get_json()
    return send


def test_an_uploaded_event_already_on_the_calendar_is_skipped_and_says_why(upload, fresh_calendar):
    eid = _ev(fresh_calendar, "Shift block", "2027-01-04", "09:30", "17:00")
    got = upload({"events": [{"title": "shift block", "date": "2027-01-04",
                              "start_time": "09:30", "end_time": "18:00"}]})
    assert got["created"] == 0 and got["skipped"] == 1
    assert got["results"][0] == {"kind": "event", "index": 0, "status": "skipped", "id": eid,
                                 "why": "already on the calendar"}
    assert _titles_on(fresh_calendar, "2027-01-04") == ["Shift block"]


def test_an_uploaded_series_keeps_the_new_occurrences_and_drops_the_rest(upload, fresh_calendar):
    db = fresh_calendar
    _ev(db, "Shift block", "2027-01-05")                     # a one-off already there (a Tuesday)
    got = upload({"events": [{"title": "Shift block", "date": "2027-01-03", "start_time": "09:30",
                              "end_time": "18:00", "recurrence": "weekly",
                              "recur_days": ["sunday", "monday", "tuesday", "wednesday", "thursday"],
                              "recurrence_end": "2027-01-14"}]})
    r = got["results"][0]
    assert (r["status"], r["instances"], r["already_there"]) == ("created", 9, 1)
    assert _titles_on(db, "2027-01-05") == ["Shift block"]   # still one that day
    assert _titles_on(db, "2027-01-12") == ["Shift block"]   # the series' own Tuesday


def test_the_same_series_again_with_other_days_adds_only_the_new_days(upload, fresh_calendar):
    db = fresh_calendar
    base = {"title": "Shift block", "date": "2027-01-03", "start_time": "09:30", "end_time": "18:00",
            "recurrence": "weekly", "recurrence_end": "2027-01-14"}
    upload({"events": [dict(base, recur_days=["sunday", "monday"])]})
    got = upload({"events": [dict(base, recur_days=["sunday", "monday", "tuesday"])]})
    r = got["results"][0]
    assert (r["instances"], r["already_there"]) == (2, 4)    # two new Tuesdays; 4 already there
    for day in ("2027-01-03", "2027-01-04", "2027-01-05", "2027-01-10", "2027-01-11", "2027-01-12"):
        assert _titles_on(db, day) == ["Shift block"], day


def test_a_series_wholly_on_the_calendar_already_is_skipped(upload, fresh_calendar):
    db = fresh_calendar
    for d in ("2027-01-03", "2027-01-10"):
        _ev(db, "Shift block", d)
    got = upload({"events": [{"title": "Shift block", "date": "2027-01-03", "start_time": "09:30",
                              "end_time": "18:00", "recurrence": "weekly",
                              "recurrence_end": "2027-01-10"}]})
    assert got["results"][0]["status"] == "skipped"
    assert got["results"][0]["why"] == "every occurrence is already on the calendar"
    assert _titles_on(db, "2027-01-03") == ["Shift block"]


def test_an_uploaded_todo_already_open_is_skipped(upload, fresh_calendar):
    fresh_calendar.create_todo("Buy milk", list_name="today")
    got = upload({"todos": [{"title": "buy milk"}, {"title": "Buy bread"}]})
    assert [r["status"] for r in got["results"]] == ["skipped", "created"]
    assert got["results"][0]["why"] == "already a to-do"


def test_a_form_still_makes_exactly_what_was_asked(fresh_calendar):
    """Forms and voice are out of scope (Gil): the same event twice from the
    form is two events."""
    from assistant.api import server
    c = server.create_app().test_client()
    body = {"title": "Shift block", "date": "2027-01-04", "start_time": "09:30", "end_time": "18:00"}
    for _ in range(2):
        assert c.post("/events", json=body).status_code in (200, 201)
    assert _titles_on(fresh_calendar, "2027-01-04") == ["Shift block", "Shift block"]


# -- saved plans -------------------------------------------------------------

def test_applying_a_plan_twice_makes_nothing_the_second_time_and_the_preview_says_so(fresh_calendar):
    from assistant.plans import apply as plan_apply
    db = fresh_calendar
    plan = {"id": "p-test", "name": "Base week", "span": "week", "anchor": "sun", "items": [
        {"day": "sun", "start": "06:30", "end": "07:30", "title": "Long run"},
        {"day": "tue", "start": "18:00", "end": "19:00", "title": "Swim", "also_todo": True}]}
    first = plan_apply.apply(db, plan, D(2027, 1, 3))
    assert first["events"] == 2
    pv = plan_apply.preview(db, plan, D(2027, 1, 3))
    assert pv["items"] == []
    assert pv["skipped"] == ["Long run on 2027-01-03: already on the calendar",
                             "Swim on 2027-01-05: already on the calendar"]
    again = plan_apply.apply(db, plan, D(2027, 1, 3))
    assert again["events"] == 0 and len(again["skipped"]) == 2
    assert _titles_on(db, "2027-01-05") == ["Swim"]
    assert len([t for t in db.get_todos() if t["title"] == "Swim"]) == 1


# -- the Mac importer ----------------------------------------------------------

def test_the_importer_skips_by_the_same_rule(fresh_calendar):
    from assistant.calendar_ui.importer import import_events
    db = fresh_calendar
    _ev(db, "Shift block", "2027-01-04")
    got = import_events(db, [
        {"title": "SHIFT  block", "date": "2027-01-04", "start_time": "09:30", "end_time": "12:00"},
        {"title": "Shift block", "date": "2027-01-05", "start_time": "09:30", "end_time": "18:00"}])
    assert got == (1, 1)
