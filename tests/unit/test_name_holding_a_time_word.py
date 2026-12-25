"""A name that holds a time word is a name: "the parent EVENING".

"delete the parent evening" deleted the piano lesson (2026-12-25): "evening"
was read as 16:00, the name was dropped, and the first event at 16:00 went.
"""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.actions.calendar.action import _find_event
from assistant.intent.rule_parser import RuleBasedParser


def _day(n: int) -> str:
    return (dt.date.today() + dt.timedelta(days=n)).isoformat()


def _add(d, title: str, day: int, start: str, end: str) -> int:
    return d.create_event_from_dict(
        {"title": title, "date": _day(day), "start_time": start, "end_time": end})


@pytest.fixture(scope="module")
def parser():
    import assistant.actions.calendar  # noqa: F401
    import assistant.actions.todo  # noqa: F401
    from assistant.actions import registry
    return RuleBasedParser(registry)


@pytest.fixture
def db(fresh_calendar):
    _add(fresh_calendar, "Cello lesson", 2, "16:00", "17:00")
    _add(fresh_calendar, "Parent evening", 4, "19:00", "20:30")
    _add(fresh_calendar, "Old briefing", -9, "12:00", "12:30")
    return fresh_calendar


def _slots(parser, said: str, action: str) -> dict:
    return parser.analyze(said, current_view="month").raw_slots.get(action, {})


@pytest.mark.parametrize("said, name", [
    ("delete the parent evening", "parent evening"),
    ("cancel my afternoon walk", "afternoon walk"),
    ("remove the night shift", "night shift"),
    ("delete morning prayers", "morning prayers"),
    ("cancel movie night", "movie night"),
    ("cancel my tuesday evening class", "evening class"),
])
def test_the_whole_name_is_kept_and_is_not_a_clock(parser, said, name):
    got = _slots(parser, said, "delete_event")
    assert got.get("match_title", "").lower() == name
    assert not got.get("match_start_time")
    assert bool(got.get("match_date")) == ("tuesday" in said)


@pytest.mark.parametrize("said", [
    "delete the evening event", "delete everything this evening", "cancel the class in the evening"])
def test_a_part_of_the_day_alone_picks_nothing(parser, said):
    got = _slots(parser, said, "delete_event")
    assert not got.get("match_title") and not got.get("match_start_time")


def test_a_clock_before_the_name_still_says_when(parser):
    got = _slots(parser, "delete the 4pm lesson", "delete_event")
    assert (got["match_title"], got["match_start_time"]) == ("lesson", "16:00")


def test_moving_it_takes_the_new_time_and_not_the_one_in_its_name(parser):
    got = _slots(parser, "move game night to thursday", "update_event")
    assert got["match_title"].lower() == "game night" and got["new_date"]
    assert not got.get("new_start_time")
    assert _slots(parser, "move the parent evening to 8pm", "update_event")["new_start_time"] == "20:00"


def test_a_rename_to_a_name_with_a_time_word(parser):
    got = _slots(parser, "rename the parent evening to school night", "update_event")
    assert (got["match_title"].lower(), got["new_title"].lower()) == ("parent evening", "school night")
    assert not got.get("new_start_time")


def test_the_hour_never_stands_in_for_the_name(db):
    assert _find_event(db, "Parent evening", None, "16:00")["title"] == "Parent evening"
    assert _find_event(db, "book club", None, "16:00") is None


def test_an_hour_alone_is_the_next_one_and_only_if_it_is_one(db):
    assert _find_event(db, "", None, "16:00")["title"] == "Cello lesson"
    assert _find_event(db, "", None, "12:00") is None            # only an old one
    _add(db, "Dentist", 2, "16:00", "16:30")
    assert _find_event(db, "", None, "16:00") is None            # two of them


@pytest.mark.parametrize("said, gone", [
    ("cancel the parent evening", {"Parent evening"}),
    ("delete the parent evening", {"Parent evening"}),
    ("cancel the evening class", set()),
    ("delete the evening event", set()),
])
def test_the_whole_way_through(said, gone, db, registry_with_real_actions):
    """From the words to the calendar, with no model to help."""
    from assistant.api.server import create_app
    before = {e["title"] for e in db.events_nearest(_day(0))}
    r = create_app().test_client().post("/voice/text", json={"transcript": said, "source": "test"})
    assert r.status_code == 200
    assert before - {e["title"] for e in db.events_nearest(_day(0))} == gone
