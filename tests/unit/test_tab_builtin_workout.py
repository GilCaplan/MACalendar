"""The Workout tab as a shipped description (T9 end state), first slice: the
week's planned sessions, the latest logged workouts and the saved routines,
as cards over what the Workout routes already read. Read only for now.
Invented routines and workouts only, the Flask test client, never the live API.

The PARITY list is what the hand-built Workout screen does (Mac
`workout_view.py`, phone `Features/Workout/`), each line either covered by the
description (and checked here) or still missing, so the old screen retires
only when nothing is missing on either platform."""
from __future__ import annotations

import datetime

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _spec():
    s = catalog.builtin("workout")
    assert s is not None, "workout.json ships and validates"
    return s


def _cards(source):
    return next((b for b in _spec().blocks if b.type == "cards" and b.source == source), None)


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "the week's planned sessions: day, time, what, done": lambda: {"date", "start_time", "detail", "done"}
    <= set(_cards("workout_week").show),
    "the logged workouts: day, length, sets done": lambda: {"day", "minutes", "sets"}
    <= set(_cards("workout_sessions").show),
    "how many workouts were logged": lambda: any(b.type == "stat" and b.source == "workout_sessions"
                                                 for b in _spec().blocks),
    "the saved routines and their size": lambda: {"exercises", "sets"} <= set(_cards("workout_templates").show),
    "start a workout (empty or from a routine) and log it live, set by set, with rest timers": None,
    "delete a routine (after a Yes)": lambda: "workout_template.delete" in _cards("workout_templates").actions,
    "build or edit a routine: exercises, sets, supersets, reorder": None,
    "drafts made by the assistant: approve or discard": None,
    "delete a logged workout (after a Yes)": lambda: "workout_session.delete" in _cards("workout_sessions").actions,
    "a logged workout: view and edit its sets, notes and times": None,
    "the exercise catalogue: pick one, add a new one": None,
    "stats over time (volume, frequency, records)": None,
    "generate a plan by voice or text, and delete a plan with or without its events": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    # The PR lists these; the old screen stays until this list is empty.
    assert len(MISSING) == 7


def test_the_view_reads_the_week_the_sessions_and_the_routines(api, tabs, fresh_calendar):
    sets = [{"id": f"s{n}", "type": "reps", "target_reps": 8} for n in range(3)]
    api.post("/workout/exercises", json={"id": "ex1", "name": "Squat"})
    api.post("/workout/templates", json={"id": "t1", "name": "Legs", "created_at": "2030-01-01T00:00:00",
                                         "blocks": [{"id": "b1", "kind": "single", "exercise_id": "ex1",
                                                     "sets": sets}]})
    logs = [{"id": f"l{n}", "exercise_id": "ex1", "type": "reps", "actual_reps": 8, "skipped": n == 2}
            for n in range(3)]
    api.post("/workout/sessions", json={"id": "w1", "template_id": "t1", "started_at": "2030-01-02T10:00:00",
                                        "ended_at": "2030-01-02T10:45:00", "set_logs": logs})
    api.post("/workout/sessions", json={"id": "w2", "started_at": "2030-01-03T08:00:00"})
    today = datetime.date.today()
    from assistant.db import get_db
    get_db().create_workout_plan({"name": "Base", "start_date": today.isoformat(), "end_date": today.isoformat(),
                                  "items": [{"date": today.isoformat(), "start_time": "07:00", "kind": "easy",
                                             "title": "Easy run", "detail": "5 km"},
                                            {"date": (today + datetime.timedelta(days=9)).isoformat(),
                                             "kind": "long", "title": "Later"}]})
    data = tabs.view("workout")["data"]
    assert [(i["title"], i["start_time"], i["detail"], i["done"]) for i in data["week"]["items"]] == [
        ("Easy run", "07:00", "5 km", "")]                                       # only this week's
    assert [(i["title"], i["day"], i["minutes"], i["sets"]) for i in data["recent"]["items"]] == [
        ("Workout", "2030-01-03", 0, 0), ("Legs", "2030-01-02", 45, 2)]          # newest first
    assert data["logged"]["value"] == 2
    assert [(i["title"], i["exercises"], i["sets"]) for i in data["routines"]["items"]] == [("Legs", 1, 3)]
