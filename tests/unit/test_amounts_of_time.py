"""An amount of time is not a clock: "in 20 minutes", "for half an hour",
"an hour later" (the 2026-12-25 device test; `intent/amounts.py`)."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant import clock
from assistant.intent import amounts

DAY = dt.date.today() + dt.timedelta(days=(2 - dt.date.today().weekday()) % 7 + 7)       # a wednesday ahead


@pytest.mark.parametrize("said, n", [
    ("an hour and a half", 90), ("two and a half hours", 150), ("1.5 hours", 90), ("2h", 120), ("90 min", 90),
    ("an hour and 20 minutes", 80), ("forty-five minutes", 45), ("three quarters of an hour", 45), ("half an hour", 30),
    ("half hour", 30), ("a while", None)])
def test_an_amount_in_minutes(said, n):
    assert amounts.minutes(said) == n


@pytest.mark.parametrize("said, what", [
    ("push the dentist back by one hour", ("the dentist", "shift_minutes", 60)),
    ("move swimming two hours earlier", ("swimming", "shift_minutes", -120)),
    ("bring the review forward 30 minutes", ("the review", "shift_minutes", -30)),
    ("delay the call 10 minutes", ("the call", "shift_minutes", 10)),
    ("make physio half an hour longer", ("physio", "stretch_minutes", 30)),
    ("shorten the review by 20 minutes", ("the review", "stretch_minutes", -20)),
    ("shorten the review to 45 minutes", ("the review", "length_minutes", 45)),
    ("make the recital two hours long", ("the recital", "length_minutes", 120)),
    # which way "forward" is depends on who says it; and these change nothing by an amount
    ("move the review forward an hour", None), ("make a meeting 30 minutes long tomorrow", None),
    ("move dinner to 8", None), ("push the gym to thursday", None)])
def test_a_change_by_an_amount(said, what):
    got = amounts.change(said)
    assert (got and got[:3]) == what


@pytest.mark.parametrize("said, name, at", [
    ("push the parent evening back an hour", "parent evening", None), ("move the 2pm standup 15 minutes later", "standup", "14:00"),
    ("make tomorrow's yoga half an hour longer", "yoga", None), ("push it back an hour", "it", None)])
def test_what_is_changed_is_named_whole(registry_with_real_actions, said, name, at):
    from assistant.actions import registry
    from assistant.intent.rule_parser import RuleBasedParser
    got = RuleBasedParser(registry).analyze(said, current_view="month").raw_slots["update_event"]
    assert (got["match_title"].lower(), got.get("match_start_time")) == (name, at)


def test_the_persons_own_word_for_a_new_length():
    assert amounts.change("squeeze the event at 2pm to be 15 minutes", {"squeeze"})[1:3] == ("length_minutes", 15)
    assert amounts.change("squeeze the event at 2pm to be 15 minutes") is None


@pytest.fixture
def say(fresh_calendar, registry_with_real_actions):
    from assistant.api.server import create_app
    client = create_app().test_client()

    def run(text: str) -> str:
        r = client.post("/voice/text", json={"transcript": text, "source": "test"})
        assert r.status_code == 200
        return str(r.get_json())
    run.db = fresh_calendar
    return run


def _when(db, title: str):
    rows = [e for e in db.events_nearest(dt.date.today().isoformat()) if title in e["title"].lower()]
    return [(e["date"], e["start_time"], e["end_time"]) for e in rows]


@pytest.mark.parametrize("said, title, at", [
    ("physio in 3 hours", "physio", ("15:10", "16:10")), ("call the bank in 20 minutes", "bank", ("12:30", None)),
    ("remind me in 45 minutes to check the oven", "oven", ("12:55", None)),
    ("standup in an hour and a half", "standup", ("13:40", None))])
def test_so_far_from_now_is_counted_from_now(say, monkeypatch, said, title, at):
    monkeypatch.setattr(clock, "now", lambda: dt.datetime.combine(DAY, dt.time(12, 10)))
    say(said)
    (day, start, end), = _when(say.db, title)
    assert (day, start) == (DAY.isoformat(), at[0]) and at[1] in (None, end)


def test_a_reminder_to_check_something_is_not_a_question(say):
    say("remind me tomorrow at 5pm to check the oven")
    assert _when(say.db, "oven")[0][1] == "17:00"


def test_from_now_goes_over_midnight(say, monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: dt.datetime.combine(DAY, dt.time(22, 40)))
    say("remind me to check the oven in two hours")
    assert _when(say.db, "oven")[0][:2] == ((DAY + dt.timedelta(days=1)).isoformat(), "00:40")


@pytest.mark.parametrize("said, title, at", [
    ("vet appointment wednesday at 10 for 90 minutes", "vet", ("10:00", "11:30")),
    ("schedule pilates wednesday at 9am for half an hour", "pilates", ("09:00", "09:30")),
    ("meeting with Dana wednesday at 3pm for an hour and a half", "dana", ("15:00", "16:30")),
    ("vet wednesday from 2 to 4", "vet", ("14:00", "16:00"))])
def test_it_lasts_as_long_as_was_said(say, said, title, at):
    say(said)
    assert _when(say.db, title)[0][1:] == at


@pytest.mark.parametrize("said, at", [
    ("push the recital back by one hour", ("19:00", "20:00")), ("move the recital two hours earlier", ("16:00", "17:00")),
    ("make the recital 30 minutes longer", ("18:00", "19:30")), ("make the recital two hours long", ("18:00", "20:00")),
    ("extend the recital to 8pm", ("18:00", "20:00")), ("shorten the recital by 15 minutes", ("18:00", "18:45")),
    ("shorten the recital by two hours", ("18:00", "19:00"))])            # nothing would be left: left as it is
def test_a_change_by_an_amount_is_made_to_the_events_own_time(say, said, at):
    say.db.create_event_from_dict({"title": "Recital", "date": DAY.isoformat(), "start_time": "18:00", "end_time": "19:00"})
    say.db.create_event_from_dict({"title": "Dentist", "date": DAY.isoformat(), "start_time": "20:00", "end_time": "21:00"})
    say(said)
    assert _when(say.db, "recital") == [(DAY.isoformat(), *at)]
    assert _when(say.db, "dentist") == [(DAY.isoformat(), "20:00", "21:00")]
    assert not say.db.get_todos()
