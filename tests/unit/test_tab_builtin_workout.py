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


#: what the old screens do (second read, 2026-12-20: Mac workout_view.py and the
#: phone's WorkoutView, LiveSessionView, SessionHistoryView, TemplateBuilderView
#: and WorkoutStatsView, read whole) -> a check that the description covers it,
#: or None (still missing)
PARITY = {
    "the week's planned sessions: day, time, what, done": lambda: {"date", "start_time", "detail", "done"}
    <= set(_cards("workout_week").show),
    "the logged workouts: day, length, sets done": lambda: {"day", "minutes", "sets"}
    <= set(_cards("workout_sessions").show),
    "how many workouts were logged": lambda: any(b.type == "stat" and b.source == "workout_sessions"
                                                 for b in _spec().blocks),
    "the saved routines and their size": lambda: {"exercises", "sets"} <= set(_cards("workout_templates").show),
    "delete a routine (after a Yes)": lambda: "workout_template.delete" in _cards("workout_templates").actions,
    "delete a logged workout (after a Yes)": lambda: "workout_session.delete" in _cards("workout_sessions").actions,
    "a logged workout's sets, in order, skipped ones said": lambda: "sets" in _cards("workout_sessions").details,
    "a logged workout's notes, edited": lambda: _cards("workout_sessions").edit
    and "notes" in _cards("workout_sessions").show,
    "routines the assistant drafted: approve or discard": lambda: {
        "workout_template.approve", "workout_template.delete"} <= set(_cards("workout_drafts").actions),
    "stats per period (week / month / all time): workouts, sets, volume, training time": lambda: {
        "workouts", "sets", "volume", "time"} <= set(_cards("workout_totals").show),
    "per exercise: best set and most recent set": lambda: {"best", "recent"} <= set(_cards("workout_records").show),
    "start a workout (empty or from a routine) and log it live, set by set, with rest timers (phone)": None,
    "build or edit a routine: exercises, sets (reps / time / distance), supersets, reorder": None,
    "a logged workout's sets and times edited: log a skipped set, skip one, change reps and weight": None,
    "the exercise catalogue: pick one, add a new one": None,
    "weekly volume as a chart (phone)": None,
    "generate a routine from a sentence (phone)": None,
    # the phone keeps Workout in its own files and works with no Mac (WorkoutStore); a described
    # tab draws the hub's answers, so a live session could not run on a train
    "everything above on the phone with no Mac (its own store)": None,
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


def test_drafts_stats_records_and_a_workouts_sets_through_the_description(api, tabs):
    from assistant.playground.client import request_for
    assert request_for("workout", "workout_template.approve", None, "t2")[:2] == (
        "PATCH", "/workout/templates/t2/approve")
    assert request_for("workout", "workout_session.update", {"notes": "felt strong\nlegs", "x": 1}, "w1") == (
        "PATCH", "/workout/sessions/w1", {"notes": "felt strong\nlegs"})        # its own lines kept; nothing else
    api.post("/workout/exercises", json={"id": "ex1", "name": "Squat"})
    api.post("/workout/exercises", json={"id": "ex2", "name": "Plank"})
    api.post("/workout/templates", json={"id": "t2", "name": "Drafted legs", "status": "draft",
                                         "created_at": "2030-01-01T00:00:00", "blocks": []})
    today = datetime.date.today().isoformat()
    logs = [{"id": "l1", "exercise_id": "ex1", "type": "reps", "actual_reps": 5, "actual_weight_kg": 100,
             "set_index": 0},
            {"id": "l2", "exercise_id": "ex1", "type": "reps", "actual_reps": 8, "actual_weight_kg": 80,
             "set_index": 1},
            {"id": "l3", "exercise_id": "ex1", "type": "reps", "actual_reps": 8, "skipped": True, "set_index": 2},
            {"id": "l4", "exercise_id": "ex2", "type": "time", "actual_seconds": 60, "set_index": 0}]
    api.post("/workout/sessions", json={"id": "w1", "started_at": f"{today}T10:00:00",
                                        "ended_at": f"{today}T10:30:00", "set_logs": logs})
    api.post("/workout/sessions", json={"id": "w0", "started_at": "2001-01-01T10:00:00",
                                        "ended_at": "2001-01-01T11:00:00", "set_logs": []})
    data = tabs.view("workout")["data"]
    assert [i["title"] for i in data["drafts"]["items"]] == ["Drafted legs"]
    assert [i["title"] for i in data["routines"]["items"]] == []                 # a draft is not a routine yet
    totals = {i["id"]: i for i in data["totals"]["items"]}
    assert (totals["week"]["workouts"], totals["week"]["sets"], totals["week"]["volume"], totals["week"]["time"]) \
        == (1, 3, "1,140 kg", "30m 00s")                                       # the skipped set counts nowhere
    assert totals["all"]["workouts"] == 2 and totals["all"]["time"] == "1h 30m"
    recs = {i["title"]: i for i in data["records"]["items"]}
    assert recs["Squat"]["best"] == "5 reps @ 100kg" and recs["Plank"]["best"] == "60s"

    sets = api.post("/tabs/workout/blocks/recent/query", json={"item": "w1", "detail": "sets"}).get_json()
    assert [(r["exercise"], r["set"], r["did"]) for r in sets["rows"]] == [
        ("Squat", 1, "5 reps @ 100kg"), ("Squat", 2, "8 reps @ 80kg"), ("Squat", 3, "Skipped"), ("Plank", 1, "60s")]

    tabs.act("workout", "workout_session.update", {"notes": "felt strong"}, "w1")
    tabs.act("workout", "workout_template.approve", None, "t2")
    data = tabs.view("workout")["data"]
    assert {i["id"]: i["notes"] for i in data["recent"]["items"]}["w1"] == "felt strong"
    assert data["drafts"]["items"] == [] and [i["title"] for i in data["routines"]["items"]] == ["Drafted legs"]


def test_the_phone_routes_the_new_workout_actions():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS" / "Features" / "Playground"
    models = (root / "PlaygroundModels.swift").read_text()
    assert '("PATCH", "/workout/templates/\\(r)/approve", [:])' in models
    assert '("PATCH", "/workout/sessions/\\(r)", body)' in models
    assert 'case "workout_template.approve": return "Approve"' in (root / "PlaygroundBlocks.swift").read_text()
