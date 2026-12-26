"""A follow-up says "it": the last thing touched (`ingest/follow_up`)."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.engine.ingest.follow_up import _reworded, name_it


@pytest.mark.parametrize("said, read", [
    ("make it 5", "move eye test to 5"),                                  # a to-do called "make it 5"
    ("no, make it 6:30pm", "move eye test to 6:30pm"),
    ("that's wrong, make that 4", "move eye test to 4"),
    ("sorry I meant 4", "move eye test to 4"),
    ("not tuesday, wednesday", "move eye test to wednesday"),
    ("make it an hour and a half", "make eye test an hour and a half"),
    ("move it to the week after", "postpone eye test by a week"),
    ("rename it to eye exam", "rename eye test to eye exam"),
    ("it's at the clinic", "set the location of eye test to the clinic"),
    ("it's at 6", "move eye test to 6"),
    ("delete the last thing I added", "delete eye test"),
    ("cancel that", "delete eye test"),
    ("reschedule that appointment to friday at 5 pm", "reschedule eye test to friday at 5 pm"),
    ("delete this", None),                                                # it may be the one on the screen
    ("delete that, the one from today", None),
    ("move that standup to 5", None),                                     # it has its own name
    ("make it to the gym by 7", None),
    ("make it blue", None), ("make it weekly", None),
    ("move it to 5 and make it an hour", None),
    ("it's due tuesday", None)])
def test_an_event_is_put_in_for_it(said, read):
    assert _reworded(said, "event", "eye test") == read


@pytest.mark.parametrize("said, read", [
    ("make it urgent", "make buy milk high priority"),                    # a to-do called "it urgent"
    ("make it high priority", "make buy milk high priority"),
    ("it's due sunday", "make buy milk due sunday"),
    ("I meant sunday", "make buy milk due sunday"),
    ("mark it as done", "mark buy milk as done"),
    ("tick it off", "mark buy milk as done"),
    ("make it 3", None)])                                                 # how many, not when
def test_a_to_do_is_put_in_for_it(said, read):
    assert _reworded(said, "todo", "buy milk") == read


@pytest.fixture
def last(monkeypatch):
    from assistant.intent.context import context_memory
    context_memory.reset()
    yield context_memory
    context_memory.reset()


def test_only_a_plain_name_said_lately(last, monkeypatch):
    assert name_it("make it 5") == "make it 5" and last.meant is None     # nothing before it
    last.update_event(7, "eye test", "2026-12-29")
    assert name_it("make it 5") == "move eye test to 5" and last.meant == ("event", 7)
    assert name_it("lunch at 5") == "lunch at 5" and last.meant is None   # the next command means nobody
    last.update_event(8, "lunch and coffee", "2026-12-29")
    assert name_it("make it 5") == "make it 5"
    last.update_event(9, "eye test", "2026-12-29")
    import time
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 601)
    assert name_it("delete it") == "delete it"


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions, monkeypatch, last):
    from assistant import clock
    from assistant.api.server import create_app
    from assistant.engine import llm
    now = dt.datetime(2026, 12, 25, 19, 0)
    monkeypatch.setattr(clock, "now", lambda: now)
    monkeypatch.setattr(clock, "today", lambda: now.date())
    monkeypatch.setattr(llm, "is_reachable", lambda cfg: False)
    client = create_app().test_client()
    return lambda text: client.post("/voice/text", json={"transcript": text, "source": "test"}).get_json()["message"]


def _at(db, title):
    return sorted((e["date"], e["start_time"]) for e in db.search_events(title))


def test_the_one_just_added_and_not_its_namesake(say, fresh_calendar):
    say("add eye test on sunday at 9")
    say("add eye test on tuesday at 3")
    assert "there is another" not in say("make it 5")
    assert _at(fresh_calendar, "eye test") == [("2026-12-27", "09:00"), ("2026-12-29", "17:00")]
    say("delete it")
    assert _at(fresh_calendar, "eye test") == [("2026-12-27", "09:00")]


def test_what_cannot_be_done_adds_nothing(say, fresh_calendar):
    say("add eye test on tuesday at 3")
    assert "a note by voice" in say("add a note to it bring the scans")
    assert "what to change" in say("make it blue")
    assert not fresh_calendar.get_todos()


def test_a_to_do_is_changed_and_done(say, fresh_calendar):
    say("add buy batteries to my list")
    say("make it urgent")
    say("mark it as done")
    (todo,) = fresh_calendar.get_todos(include_completed=True)
    assert todo["priority"] == "high" and todo["completed"]
