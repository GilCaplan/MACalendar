"""Saved plans made FROM the calendar ("save this week as a plan", local
plan T17 way (c)): the cycle that holds a date, read back as plan items that
`apply` would put back on the same days. Invented events only."""
import datetime

import pytest

from assistant.plans import apply as plan_apply
from assistant.plans.capture import cycle_holding, from_calendar

D = datetime.date


def _ev(db, title, date, start="", end="", **kw):
    return db.create_event_from_dict({
        "title": title, "date": date, "start_time": start, "end_time": end, "attendees": "",
        "location": kw.get("location", ""), "description": kw.get("notes", ""),
        "recurrence": "", "recurrence_end": "", **({"category": kw["category"]} if "category" in kw else {})})


def test_the_cycle_holding_a_date_starts_on_or_before_it():
    wed = D(2027, 3, 10)                                   # a Wednesday
    assert cycle_holding("week", "sun", wed) == D(2027, 3, 7)
    assert cycle_holding("week", "tue", wed) == D(2027, 3, 9)
    assert cycle_holding("week", "wed", wed) == wed
    assert cycle_holding("month", 15, D(2027, 3, 20)) == D(2027, 3, 15)
    assert cycle_holding("month", 15, D(2027, 3, 2)) == D(2027, 2, 15)
    assert cycle_holding("month", 31, D(2027, 3, 5)) == D(2027, 2, 28)   # Feb lacks the 31st
    assert cycle_holding("days", None, wed) == wed


def test_this_week_becomes_a_plan_that_applies_back_onto_the_same_days(fresh_calendar):
    db = fresh_calendar
    _ev(db, "Tempo run", "2027-03-07", "06:30", "07:30", location="Park")
    eid = _ev(db, "Swim", "2027-03-09", "18:00", "19:00", notes="bring goggles")
    db.create_linked_todo(eid)
    _ev(db, "Rest day", "2027-03-11")                     # all day
    _ev(db, "Next week", "2027-03-14", "06:30", "07:30")  # outside the cycle
    got = from_calendar(db, span="week", anchor="sun", around=D(2027, 3, 10), name="Base week")
    plan = got["plan"]
    assert (got["first"], got["last"]) == ("2027-03-07", "2027-03-13")
    assert plan["name"] == "Base week" and plan["span"] == "week"
    items = {i["title"]: i for i in plan["items"]}
    assert set(items) == {"Tempo run", "Swim", "Rest day"}
    assert (items["Tempo run"]["day"], items["Tempo run"]["start"], items["Tempo run"]["end"],
            items["Tempo run"]["location"]) == ("sun", "06:30", "07:30", "Park")
    assert items["Swim"]["also_todo"] is True and items["Swim"]["notes"] == "bring goggles"
    assert items["Rest day"]["start"] is None
    # and it goes back where it came from, one week on
    placed, _ = plan_apply.placements(plan, D(2027, 3, 14))
    assert sorted((p["date"].isoformat(), p["item"]["title"]) for p in placed) == [
        ("2027-03-14", "Tempo run"), ("2027-03-16", "Swim"), ("2027-03-18", "Rest day")]


def test_nothing_is_saved_by_making_a_draft(fresh_calendar):
    _ev(fresh_calendar, "Tempo run", "2027-03-07", "06:30", "07:30")
    from_calendar(fresh_calendar, around=D(2027, 3, 7))
    assert fresh_calendar.plans() == []


def test_a_month_plan_uses_days_of_the_month_and_a_days_plan_offsets(fresh_calendar):
    db = fresh_calendar
    _ev(db, "Rent", "2027-03-16", "09:00", "09:15")
    _ev(db, "Review", "2027-04-10", "10:00", "11:00")
    m = from_calendar(db, span="month", anchor=15, around=D(2027, 4, 1))["plan"]
    assert sorted((i["day"], i["title"]) for i in m["items"]) == [(10, "Review"), (16, "Rent")]
    d = from_calendar(db, span="days", span_days=3, around=D(2027, 3, 15))["plan"]
    assert [(i["day"], i["title"]) for i in d["items"]] == [(1, "Rent")]


def test_connected_calendar_events_are_left_out_and_said(fresh_calendar):
    db = fresh_calendar
    eid = _ev(db, "Team sync", "2027-03-08", "10:00", "11:00")
    with db._conn() as conn:
        conn.execute("UPDATE events SET external_source = 'ics:feed' WHERE id = ?", (eid,))
    got = from_calendar(db, around=D(2027, 3, 8))
    assert got["plan"]["items"] == []
    assert got["skipped"] == ["Team sync: from a connected calendar"]


def test_an_event_past_midnight_keeps_its_start(fresh_calendar):
    _ev(fresh_calendar, "Night shift", "2027-03-08", "22:00", "02:00")
    it = from_calendar(fresh_calendar, around=D(2027, 3, 8))["plan"]["items"][0]
    assert (it["start"], it["end"]) == ("22:00", None)


def test_a_bad_span_or_anchor_is_refused():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        from_calendar(None, span="fortnight", around=D(2027, 3, 8))
    with pytest.raises(ValidationError):
        from_calendar(None, span="week", anchor="someday", around=D(2027, 3, 8))


def test_the_route_answers_a_draft_and_refuses_in_its_own_words(fresh_calendar):
    from assistant.api.server import create_app
    _ev(fresh_calendar, "Tempo run", "2027-03-07", "06:30", "07:30")
    c = create_app().test_client()
    r = c.post("/plans/capture", json={"date": "2027-03-10", "name": "Base week"})
    assert r.status_code == 200 and r.get_json()["plan"]["items"][0]["title"] == "Tempo run"
    r = c.post("/plans/capture", json={"date": "<script>"})
    assert r.status_code == 400 and "<script>" not in r.get_data(as_text=True)
    r = c.post("/plans/capture", json={"span": "week", "anchor": "<b>x</b>"})
    assert r.status_code == 400 and "<b>" not in r.get_data(as_text=True)
