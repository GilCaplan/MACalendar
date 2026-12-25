"""Questions about one event or one hour: each was answered with the whole day (2026-12-26)."""
from __future__ import annotations

import datetime as dt

import pytest

NOW = dt.datetime(2026, 12, 25, 19, 0)              # a friday evening


@pytest.fixture
def ask(fresh_calendar, registry_with_real_actions, monkeypatch):
    from assistant import clock
    from assistant.api.server import create_app
    from assistant.engine import llm
    monkeypatch.setattr(clock, "now", lambda: NOW)
    monkeypatch.setattr(clock, "today", lambda: NOW.date())
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    for title, day, start, end, place in [
            ("Piano lesson", "2026-12-20", "16:00", "16:45", "Room 4"), ("Piano lesson", "2026-12-27", "16:00", "16:45", "Room 4"),
            ("Piano lesson", "2027-01-03", "16:00", "16:45", "Room 4"), ("Haircut", "2026-12-25", "12:00", "12:30", None),
            ("Packing", "2026-12-26", "20:30", "21:30", None)]:
        fresh_calendar.create_event_from_dict({"title": title, "date": day, "start_time": start, "end_time": end, "location": place or ""})
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


@pytest.mark.parametrize("words, answer", [
    ("when is my next piano", "Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("what time does piano start", "Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("when does piano end", "Piano lesson ends at 4:45 PM, on Sunday, Dec 27, 2026."),
    ("where is piano", "Piano lesson is at Room 4, on Sunday, Dec 27, 2026 at 4 PM."),
    ("how long is the piano lesson", "Piano lesson is 45 minutes, 4 PM to 4:45 PM, on Sunday, Dec 27, 2026."),
    ("when was my last piano lesson", "Piano lesson was on Sunday, Dec 20, 2026, at 4 PM."),
    ("do I have piano on sunday", "Yes, Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("do I have piano tomorrow", "No piano tomorrow. The next Piano lesson is on Sunday, Dec 27, 2026, at 4 PM."),
    ("do I have a dentist appointment", "No, there's no dentist appointment on your calendar."),
    ("how many times do I have piano this month", "Piano lesson: 2 times this month."),
    ("am I free tomorrow at 3", "Yes, you're free tomorrow at 3 PM."),
    ("am I free tomorrow at 7pm", "Yes, you're free tomorrow at 7 PM, until Packing at 8:30 PM."),
    ("am I free on sunday from 3 to 5", "No, Sunday, 27 December from 3 PM to 5 PM you have Piano lesson, 4 PM to 4:45 PM."),
    ("am I busy tomorrow at 9pm", "Yes, tomorrow at 9 PM you have Packing, 8:30 PM to 9:30 PM."),
    ("when am I free tomorrow", "You're free tomorrow from 8 AM to 8:30 PM and 9:30 PM to 10 PM."),
    ("what's left today", "Your schedule is clear for the rest of today. Nothing planned."),
    ("do I have anything on sunday", "You have one event Sunday, 27 December: Piano lesson at 4 PM.")])
def test_what_was_asked_is_answered(ask, words, answer):
    assert ask(words) == answer


@pytest.mark.parametrize("words", [
    "do i have anything booked for tomorrow", "do I have time for a coffee", "how long does it take to boil an egg",
    "do i have anything this week and if not book gym on friday", "do i have any upcoming events", "do I have to call dana"])
def test_no_thing_is_named(words):
    from assistant.intent.one_thing import asked
    assert "title" not in asked(words, {"event", "events", "meeting"})
