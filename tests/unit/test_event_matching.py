"""Unit tests for `_find_event` in assistant/actions/calendar/action.py — the
token-based fuzzy matcher that every voice update_event/delete_event command
depends on to find which event the user means. Previously untested despite
being one of the trickiest pieces of logic in the app: stop-word filtering,
generic-title fallback ("the event at 6pm"), anaphora resolution, and
date-mismatch recovery all live here.

Uses a real temp-file CalendarDB (not mocks) since the matcher queries the DB
directly via `db._conn()`.
"""
from __future__ import annotations

import pytest

from assistant.actions.calendar.action import _find_event
from assistant.db import CalendarDB
from assistant.intent.context import context_memory


@pytest.fixture
def db(tmp_path) -> CalendarDB:
    return CalendarDB(path=str(tmp_path / "matching_test.db"))


def _add_event(db, title, date, start_time, end_time="10:00") -> int:
    return db.create_event_from_dict({
        "title": title, "date": date, "start_time": start_time, "end_time": end_time,
    })


# ---------------------------------------------------------------------------
# Basic fuzzy title matching
# ---------------------------------------------------------------------------

def test_exact_title_match(db):
    _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    result = _find_event(db, match_title="Dentist appointment", match_date=None)
    assert result["title"] == "Dentist appointment"


def test_partial_title_match_via_token_overlap(db):
    _add_event(db, "Meeting with Rina about progress", "2026-04-08", "17:15")
    result = _find_event(db, match_title="rina", match_date=None)
    assert result["title"] == "Meeting with Rina about progress"


def test_best_scoring_event_wins_among_multiple_candidates(db):
    _add_event(db, "Meeting with Adin", "2026-04-15", "14:00")
    _add_event(db, "Meeting with Ofir", "2026-04-15", "16:00")
    result = _find_event(db, match_title="meeting with ofir", match_date=None)
    assert result["title"] == "Meeting with Ofir"


def test_no_match_returns_none(db):
    _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    result = _find_event(db, match_title="quantum physics symposium", match_date=None)
    assert result is None


# ---------------------------------------------------------------------------
# Generic-title fallback: "the event at 6pm" shouldn't try to fuzzy-match
# the word "event" against real titles — it should look up by time instead.
# ---------------------------------------------------------------------------

def test_generic_title_with_time_falls_back_to_time_lookup(db):
    _add_event(db, "Team standup", "2026-04-14", "18:00")
    result = _find_event(db, match_title="event", match_date="2026-04-14", match_start_time="18:00")
    assert result["title"] == "Team standup"


def test_generic_title_alone_with_no_date_or_time_finds_nothing_useful(db):
    """'the meeting' with zero other context can't disambiguate among several —
    scored fuzzy matching still applies since there's no date/time to fall back to.
    """
    _add_event(db, "Standup", "2026-04-14", "09:00")
    result = _find_event(db, match_title="meeting", match_date=None)
    # "meeting" doesn't overlap with "Standup" at all — no match.
    assert result is None


# ---------------------------------------------------------------------------
# Date mismatch recovery — LLM/rule parser got the date wrong
# ---------------------------------------------------------------------------

def test_wrong_date_falls_back_to_closest_event_by_title(db):
    """If no event exists on the given date, search all events (by title match)
    instead of returning nothing.
    """
    _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    result = _find_event(db, match_title="dentist", match_date="2026-05-01")
    assert result["title"] == "Dentist appointment"


def test_wrong_date_with_no_title_match_returns_none(db):
    _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    result = _find_event(db, match_title="quantum physics", match_date="2026-05-01")
    assert result is None


# ---------------------------------------------------------------------------
# Empty title — pure date/time lookup
# ---------------------------------------------------------------------------

def test_empty_title_with_date_is_the_one_event_that_day(db):
    _add_event(db, "First", "2026-04-14", "09:00")
    assert _find_event(db, match_title="", match_date="2026-04-14")["title"] == "First"
    # two different ones are not an answer: the first was changed or deleted (2026-12-26)
    _add_event(db, "Second", "2026-04-14", "15:00")
    assert _find_event(db, match_title="", match_date="2026-04-14") is None


def test_a_kind_of_event_is_not_any_event(db):
    """"Push tomorrow's standup back an hour" moved the packing hour that was on tomorrow."""
    _add_event(db, "Pack for the cabin", "2026-04-14", "20:30")
    assert _find_event(db, match_title="standup", match_date="2026-04-14") is None
    assert _find_event(db, match_title="appointment", match_date="2026-04-14")["title"] == "Pack for the cabin"
    _add_event(db, "Team standup", "2026-04-14", "09:00")
    assert _find_event(db, match_title="standup", match_date="2026-04-14")["title"] == "Team standup"
    assert _find_event(db, match_title="the standup", match_date="2026-04-14", match_start_time="09:30")["title"] == "Team standup"
    assert _find_event(db, match_title="meeting", match_date="2026-04-14", match_start_time="20:30")["title"] == "Pack for the cabin"


def test_empty_title_and_no_date_returns_none(db):
    _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    result = _find_event(db, match_title="", match_date=None)
    assert result is None


# ---------------------------------------------------------------------------
# Anaphora resolution ("delete it", "cancel that")
# ---------------------------------------------------------------------------

def test_anaphor_resolves_via_context_memory(db):
    context_memory.reset()
    event_id = _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    context_memory.update_event(event_id, "Dentist appointment", "2026-04-14")

    result = _find_event(db, match_title="it", match_date=None)
    assert result["id"] == event_id
    context_memory.reset()


def test_anaphor_with_no_memory_returns_none(db):
    context_memory.reset()
    _add_event(db, "Dentist appointment", "2026-04-14", "09:00")
    result = _find_event(db, match_title="it", match_date=None)
    assert result is None


def test_anaphor_with_explicit_date_prefers_filter_over_memory(db):
    """'the event on Thursday at 6' — even with memory pointing elsewhere,
    an explicit date/time filter takes priority.
    """
    context_memory.reset()
    other_id = _add_event(db, "Old event", "2026-04-01", "10:00")
    context_memory.update_event(other_id, "Old event", "2026-04-01")

    thursday_event_id = _add_event(db, "Thursday thing", "2026-04-16", "18:00")
    result = _find_event(db, match_title="it", match_date="2026-04-16", match_start_time="18:00")
    assert result["id"] == thursday_event_id
    context_memory.reset()


# ---------------------------------------------------------------------------
# Start-time boost — a time match should outweigh a weak title overlap
# ---------------------------------------------------------------------------

def test_start_time_match_boosts_over_title_only_overlap(db):
    _add_event(db, "Team meeting notes", "2026-04-14", "10:00")
    _add_event(db, "Quick sync", "2026-04-14", "13:00")
    # "meeting at 1pm" — weak title overlap with the first event, but the second
    # event's start_time (13:00) should win via the time-match boost.
    result = _find_event(
        db, match_title="meeting", match_date="2026-04-14", match_start_time="13:00"
    )
    assert result["title"] == "Quick sync"


def test_with_is_no_part_of_the_name():
    """"Lunch with dana got cancelled" took off the lunch with Priya (2026-12-26)."""
    from assistant.common.naming import mostly_named
    assert not mostly_named({"lunch", "with", "dana"}, "Lunch with Priya Raman")
    assert mostly_named({"lunch", "with", "priya"}, "Lunch with Priya Raman")


@pytest.mark.parametrize("said, title, same", [
    ("buy a gift for dana", "Buy a birthday gift for Maya", False), ("buy a gift for maya", "Buy a birthday gift for Maya", True),
    ("flight to paris", "Flight to Lisbon", False), ("lunch with prya", "Lunch with Priya Raman", True),
    ("lunch with priya", "Lunch", True), ("second yoga", "yoga", False), ("second eye test", "Second eye test", True)])
def test_whom_it_is_for_decides(said, title, same):
    from assistant.common.naming import for_another
    assert for_another(said, title) is not same


def test_the_call_is_not_the_coffee(db):
    _add_event(db, "Coffee with Maya", "2030-04-14", "17:00")
    assert _find_event(db, "call with maya", None) is None
    assert _find_event(db, "coffee with maya", None)["title"] == "Coffee with Maya"


@pytest.mark.parametrize("text, title, action, whole", [
    ("cancel the flight to paris", "flight", "delete_event", "flight to paris"),       # took off the one to Lisbon
    ("delete the gift for dana", "gift", "delete_event", "gift for dana"),
    ("move the call with maya to 5", "with maya", "update_event", "call with maya"),
    ("mark call maya as done", "maya", "complete_todo", "call maya"),
    ("move the flight to friday", "flight", "update_event", "flight"),
    ("cancel gym for this week", "gym", "delete_event", "gym"),
    ("delete milk from my shopping list", "milk", "delete_todo", "milk"),
    ("delete moving day from my calender", "moving day", "delete_event", "moving day"),
    ("cancel yoga for good", "yoga", "delete_event", "yoga"),
    ("push the flight by an hour", "flight", "update_event", "flight")])
def test_the_name_is_looked_for_in_full(text, title, action, whole):
    from assistant.engine.decompose_validate.object_rules import _name_in_full
    assert _name_in_full(text, title, action) == whole


def test_the_lunch_thing_is_the_lunch():
    from assistant.common.naming import mostly_named
    assert mostly_named({"lunch", "thing"}, "Lunch with Priya Raman")
