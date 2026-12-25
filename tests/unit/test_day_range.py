"""Something over several days ("camping from january 24 to january 28") is on
every one of them; it was one hour on the first (the 2026-12-25 device test)."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.intent import day_range

TODAY = dt.date(2026, 12, 25)                       # a friday


@pytest.mark.parametrize("said, first, last", [
    ("camping from january 24 to january 28", "2027-01-24", "2027-01-28"),
    ("a trip from the 24th to the 28th of january", "2027-01-24", "2027-01-28"),
    ("vacation january 24-28", "2027-01-24", "2027-01-28"), ("fair 5 to 9 march", "2027-03-05", "2027-03-09"),
    ("conference from monday to wednesday", "2026-12-28", "2026-12-30"), ("a tour december 30 through january 2", "2026-12-30", "2027-01-02"),
    ("a visit from tuesday until thursday", "2026-12-29", "2026-12-30"),       # "until" leaves its day out
    ("conference in haifa sunday to tuesday", "2026-12-27", "2026-12-29"), ("camping next sunday through wednesday", "2027-01-03", "2027-01-06"),
    ("reserve duty for 5 days starting january 11", "2027-01-11", "2027-01-15"), ("vacation starting the 11th for a week", "2027-01-11", "2027-01-17"),
    ("i'm away january 24 until the 28th", "2027-01-24", "2027-01-27"), ("gym sunday and tuesday at 6pm", None, None),
    ("work from 9 to 5 on monday", None, None), ("dinner january 3 and january 5", None, None),
    ("reserve duty from 3/1 to 10/1", None, None), ("call from 3pm to 4pm march 5", None, None), ("gym january 5", None, None),
    ("client call between 2 and 4 march 5th", None, None), ("fair 5 to 9 march 2027", "2027-03-05", "2027-03-09")])
def test_the_days_a_command_covers(said, first, last):
    got = day_range.ahead(said, TODAY)
    assert (got and str(got.first), got and str(got.last)) == (first, last)


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions, monkeypatch):
    """The answers with no model running, as on CI: none of this may need one."""
    from assistant.api.server import create_app
    from assistant.engine import llm
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


def _days(db, title):
    return [(e["date"][5:], e["start_time"], e["end_time"]) for e in sorted(db.search_events(title), key=lambda e: e["date"])]


@pytest.mark.parametrize("said, title", [
    ("add camping from january 21 to january 25", "camping"), ("camping from january 21 to january 25", "camping"),
    ("trip to eilat from the 21st to the 25th of january", "trip to eilat")])
def test_a_trip_is_on_every_day_of_it_shabbat_too(say, fresh_calendar, said, title):
    reply = say(said)
    assert "all day from" in reply and "quiet hours" not in reply
    assert _days(fresh_calendar, title) == [(f"01-{d}", "00:00", "23:59") for d in range(21, 26)]
    assert {e["title"].lower() for e in fresh_calendar.search_events(title)} == {title}


def test_an_hour_said_with_the_days_is_that_hour_each_day(say, fresh_calendar):
    say("add yoga every day from january 4 to january 7 at 9am")
    assert _days(fresh_calendar, "yoga") == [(f"01-0{d}", "09:00", "10:00") for d in range(4, 8)]


def test_moving_something_from_one_day_to_another_makes_no_new_days(say, fresh_calendar):
    say("move camping from january 24 to january 28")
    assert not fresh_calendar.search_events("camping")


@pytest.mark.parametrize("said", ["what do I have from monday to wednesday", "what do I have between monday and wednesday"])
def test_a_question_about_several_days_is_answered_for_all_of_them(say, said):
    for day, what in (("monday", "dentist"), ("wednesday", "gym"), ("thursday", "choir")):
        say(f"add {what} on {day} at 5pm")
    reply = say(said)
    assert "dentist on Monday at 5 PM" in reply and "gym on Wednesday at 5 PM" in reply and "choir" not in reply


def test_what_the_model_built_covers_every_day_too(registry_with_real_actions, fresh_calendar):
    """The model has no field for a last day: a visit was booked on the first alone."""
    import types

    from assistant.actions.calendar.intent import CalendarIntent
    from assistant.engine.decompose_validate.object_rules import _rule_days_joined
    state = types.SimpleNamespace(text="", add_fix=lambda *a, **k: None)
    for said, hours in (("Lena is visiting from January 18 to 21", ("00:00", "23:59", True)),
                        ("workshop January 18 to 21 from 9 to 4", ("09:00", "16:00", False))):
        intent = CalendarIntent(title="x", date="2027-01-18", start_time="09:00", end_time="16:00")
        _rule_days_joined(state, item := types.SimpleNamespace(spoken=lambda s=said: s, slots={}), intent, TODAY)
        assert (intent.date, intent.recur_until, intent.recurrence) == ("2027-01-18", "2027-01-21", "daily")
        assert item.slots["recur_until"] == "2027-01-21"          # or the reply says nobody said it
        assert (intent.start_time, intent.end_time, intent.several_days) == hours


def test_between_two_days_is_a_choice_when_booking():
    assert day_range.ahead("a call between monday and wednesday", TODAY) is None


@pytest.mark.parametrize("said, reply", [
    ("what do I have next tuesday", "You have one event Tuesday, 29 December: dentist at 8 AM."),      # it said "No more events"
    ("what do I have next week", "You have one event next week: dentist on Tuesday at 8 AM."),        # it answered about today
    ("what do I have next month", "You have one event next month: choir on Tuesday, 5 January at 6 PM."),
    ("what's next", "Your next event is dentist on Tuesday, 29 December at 8 AM."),                    # it looked no further than today
    ("what do I have this week", "Your schedule is clear this week. Nothing planned.")])
def test_a_question_looks_at_the_days_it_names(say, monkeypatch, said, reply):
    from assistant import clock
    monkeypatch.setattr(clock, "today", lambda: TODAY)
    monkeypatch.setattr(clock, "now", lambda: dt.datetime(2026, 12, 25, 12, 0))
    say("add dentist on december 29 at 8am")
    say("add choir on january 5 at 6pm")
    assert say(said) == reply


def test_a_trip_beside_another_ask(say, fresh_calendar):
    say("add camping from january 21 to january 25 and add buy a tent to my list")
    assert len(_days(fresh_calendar, "camping")) == 5


@pytest.mark.parametrize("said", ["what do I have on tuesday next week", "what do I have next week on tuesday"])
def test_a_day_of_next_week_is_that_one_day(say, said):
    say("add yoga next monday at 5pm")
    say("add chess next tuesday at 9am")
    reply = say(said)
    assert "chess" in reply and "yoga" not in reply


def test_a_weekday_next_week_is_not_the_coming_one():
    from assistant.engine.decompose_validate.resolve import resolve_date
    monday = dt.date(2026, 12, 28)
    assert resolve_date("tuesday next week", monday) == resolve_date("next tuesday", monday) == "2027-01-05"
    assert resolve_date("tuesday", monday) == "2026-12-29"


def test_the_weekend_is_friday_and_saturday():
    assert day_range.asked("what do i have this weekend", dt.date(2026, 12, 23)) == {"scope": "today", "date": "2026-12-25", "last": "2026-12-26"}
    assert day_range.asked("what do i have this weekend", dt.date(2026, 12, 26)) == {"scope": "today", "date": "2026-12-26", "last": None}


def test_only_a_question_on_its_own_is_answered_without_asking_which_day(registry_with_real_actions):
    """"next week" names no one day: a question is about all of it, anything beside it waits."""
    from assistant.engine.fastrule.fastrule import FastRule
    fast = FastRule(0.5)
    assert fast.run("what do I have next week").committed
    said = fast.run("check my calendar for next week and add budget review this weekend at 8 o'clock")
    assert (said.committed, said.reason) == (False, "range-date-target")


def test_a_trip_made_on_the_phone_is_on_every_day_too(fresh_calendar):
    """The phone sends a trip as a daily series with no hour; a daily thing with one still rests on Shabbat."""
    from assistant.api.server import create_app
    client = create_app().test_client()
    for title, start in (("hiking", ""), ("run", "10:00")):
        client.post("/events", json={"title": title, "date": "2027-01-21", "start_time": start, "end_time": start and "11:00",
                                     "recurrence": "daily", "recurrence_end": "2027-01-24"})
    assert [d for d, _, _ in _days(fresh_calendar, "hiking")] == ["01-21", "01-22", "01-23", "01-24"]
    assert "01-23" not in [d for d, _, _ in _days(fresh_calendar, "run")]
