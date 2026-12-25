"""Days and parts of a day as people say them, and what a reply owes the
speaker (the 2026-12-25 device test, and Gil's rulings on it)."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.engine.ingest import repair

TODAY = dt.date.today()
DAY = TODAY + dt.timedelta(days=(2 - TODAY.weekday()) % 7 + 7)       # a wednesday ahead


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions):
    from assistant.api.server import create_app
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


def book(db, title, date, start, end, **more):
    from assistant.actions.calendar.intent import CalendarIntent
    return db.create_event(CalendarIntent(title=title, date=str(date), start_time=start, end_time=end, **more))


@pytest.mark.parametrize("said, read", [
    ("lunch tommorow at 1", "lunch tomorrow at 1"), ("gym on teusday", "gym on tuesday"),
    # words of their own, and a name
    ("a sundry list for monday", "a sundry list for monday"), ("call Mondy", "call Mondy")])
def test_a_misspelled_day_is_that_day(said, read):
    assert repair.repair_day_words(said) == read


def test_the_first_of_every_month_is_a_number():
    assert repair.repair_command_frames("rent on the first of every month") == "rent on the 1st of every month"


@pytest.mark.parametrize("said, other", [
    ("\u05ea\u05d5\u05e1\u05d9\u05e3 \u05e4\u05d2\u05d9\u05e9\u05d4 \u05de\u05d7\u05e8", True),
    ("\u0434\u043e\u0431\u0430\u0432\u044c \u0432\u0441\u0442\u0440\u0435\u0447\u0443", True),
    ("add \u05e4\u05d2\u05d9\u05e9\u05d4 tomorrow at 5", False), ("", False), ("12:30", False), ("...", False)])
def test_what_counts_as_another_language(said, other):
    assert repair.another_language(said) is other


def test_a_command_in_hebrew_is_answered_plainly(say, fresh_calendar):
    assert say("\u05ea\u05d5\u05e1\u05d9\u05e3 \u05e4\u05d2\u05d9\u05e9\u05d4 \u05de\u05d7\u05e8 \u05d1\u05e9\u05de\u05d5\u05e0\u05d4") == repair.ENGLISH_ONLY
    assert not fresh_calendar.get_events_for_day(TODAY + dt.timedelta(days=1))


def test_a_part_of_a_day_is_all_that_is_listed(say, fresh_calendar):
    book(fresh_calendar, "Swimming", DAY, "09:00", "10:00")
    book(fresh_calendar, "Dentist", DAY, "15:00", "16:00")
    said = say(f"what do I have on {DAY:%B} {DAY.day} in the afternoon")
    assert "Dentist" in said and "Swimming" not in said


@pytest.mark.parametrize("said, day, part", [
    ("am I free on january 6 in the evening", "01-06", "evening"), ("what's on wednesday morning", None, "morning"),
    ("what do I have on wednesday in the afternoon", None, "afternoon"),
    ("what's on the day after tomorrow in the evening", f"{TODAY + dt.timedelta(days=2):%m-%d}", "evening")])
def test_the_day_and_the_part_are_both_read(registry_with_real_actions, said, day, part):
    from assistant.actions import registry
    from assistant.intent.rule_parser import RuleBasedParser
    got = RuleBasedParser(registry).analyze(said, current_view="month").raw_slots["query_schedule"]
    day = day or f"{TODAY + dt.timedelta(days=(2 - TODAY.weekday()) % 7 or 7):%m-%d}"
    assert (got["date"][5:], got["part"]) == (day, part)


def test_a_number_after_a_month_is_not_an_hour(say, fresh_calendar):
    say("add dinner on january 6 in the evening")
    assert [e["date"][5:] for e in fresh_calendar.search_events("dinner")] == ["01-06"]


def test_ten_on_friday_night_is_the_evening(say, fresh_calendar):
    say("add a movie on wednesday night at 10")
    found = fresh_calendar.search_events("movie")
    assert [e["start_time"] for e in found] == ["22:00"]


def test_deleting_one_of_two_with_a_name_says_there_is_another(say, fresh_calendar):
    book(fresh_calendar, "Dentist", DAY, "15:00", "16:00")
    book(fresh_calendar, "Dentist", DAY + dt.timedelta(days=7), "11:00", "12:00")
    said = say("delete the dentist")
    assert "there is another on" in said
    assert len(fresh_calendar.search_events("dentist")) == 1
    assert "another" not in say("delete the dentist")


def test_a_birthday_stays_on_its_date_when_that_is_shabbat(fresh_calendar):
    """2027-01-04 is a monday; the 4th of january 2031 is a saturday."""
    for title in ("Dana's birthday", "Insurance"):
        book(fresh_calendar, title, "2027-01-04", "12:00", "13:00", recurrence="yearly", recur_until="2032-01-05")
    held = lambda name: "2031-01-04" in [e["date"] for e in fresh_calendar.search_events(name)]  # noqa: E731
    assert held("birthday") and not held("insurance")


def test_tonight_alone_is_still_handed_up(registry_with_real_actions):
    """It names no hour: read as a date it became an event at nine in the morning."""
    from assistant.actions import registry
    from assistant.intent.rule_parser import RuleBasedParser
    got = RuleBasedParser(registry).analyze("add book club tonight", current_view="month").raw_slots["create_event"]
    assert not got.get("date")
