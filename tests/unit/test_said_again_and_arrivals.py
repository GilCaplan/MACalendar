"""A day said again, an arrival, and what cannot be done, each found by the visual test (2026-12-26)."""
from __future__ import annotations

import pytest

from assistant.engine.ingest.repair import repair_command_frames
from assistant.intent.cleanup import strip_spoken_noise
from assistant.intent.lead_time import COUNTS_BACK


@pytest.mark.parametrize("said, read", [
    ("meeting with priya on wednesday no wait thursday at 4", "meeting with priya on thursday at 4"),
    ("gym on tuesday, no wait, wednesday at 7", "gym on wednesday at 7"),
    ("dinner on sunday actually monday at 8", "dinner on monday at 8"),
    ("meeting at 3 no wait 4 tomorrow", "meeting at 4 tomorrow"),
    ("buy milk no wait bread", "buy bread"),
    ("wait for the plumber on tuesday", "wait for the plumber on tuesday"),
    ("tell noa i'm sorry on tuesday", "tell noa i'm sorry on tuesday")])
def test_the_last_word_counts(said, read):
    assert strip_spoken_noise(said, drop_courtesy=False) == read


@pytest.mark.parametrize("said, read", [
    ("flight home january 2 at 6:40am landing 11:05", "flight home january 2 from 6:40am to 11:05"),
    ("train to haifa on sunday at 8:10 arriving 9:35", "add train to haifa on sunday from 8:10 am to 09:35 am"),
    ("noa arrives at 5", "noa arrives at 5"),
    ("i'm away january 24 until the 28th", "add away january 24 until the 28th"),
    ("reading on sunday evening for an hour", "add reading on sunday evening for an hour"),
    ("walk in 2 hours", "add walk in 2 hours"), ("cancel in 2 hours", "cancel in 2 hours")])
def test_a_frame_the_readers_know(said, read):
    assert repair_command_frames(said) == read


@pytest.mark.parametrize("said, back", [
    ("remind me an hour before the eye test", True), ("add a reminder 30 minutes before the eye test", True),
    ("remind me the day before the car service", True), ("remind me 10 minutes before the call tomorrow at 3", False),
    ("remind me an hour before dinner tonight", False), ("remind me to pack the day before", False)])
def test_a_reminder_counted_from_an_event(said, back):
    assert bool(COUNTS_BACK.match(said)) is back


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions, monkeypatch):
    from assistant.api.server import create_app
    from assistant.engine import llm
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


@pytest.mark.parametrize("words, told", [
    ("remind me the day before the car service", "can't count back"), ("what is the weather tomorrow", "can't look up the weather"),
    ("will it rain on sunday", "can't look up the weather"), ("what can you do?", "I add, move and cancel events")])
def test_it_says_what_it_cannot_do_and_saves_nothing(say, fresh_calendar, words, told):
    assert told in say(words)
    assert not fresh_calendar.get_todos()


def test_a_walk_has_a_name(say):
    assert "Created event 'walk'" in say("walk on sunday at 5")
