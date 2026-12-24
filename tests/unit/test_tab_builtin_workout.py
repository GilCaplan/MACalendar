"""The Workout tab as a shipped description (T9 end state): the week's
planned sessions, the routines (built and changed in a list editor, a set a
row), drafts to approve, the logged workouts (their sets fixed in a second
editor) and the stats. On the computer it IS the tab (catalog.MAC_RETIRED,
2026-12-24); the phone keeps its own screens, which log a workout live with
no Mac.
Invented routines and workouts only, the Flask test client, never the live API.

The PARITY list is what the hand-built Workout screen does (Mac
`workout_view.py`, phone `Features/Workout/`), each line either covered by the
description (and checked here) or still missing, so the old screen retires
only when nothing is missing on either platform."""
from __future__ import annotations

import datetime

import pytest

from assistant.playground import catalog, spec
from assistant.playground.client import TabClient, TabError, request_for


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


def _editor(source):
    return next((b for b in _spec().blocks if b.type == "list_editor" and b.source == source), None)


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
    "build or edit a routine: exercises, sets (reps / time / distance), supersets, reorder": lambda: _editor(
        "workout_template") is not None and {"exercise", "type", "reps", "seconds", "distance", "superset"}
    <= set(spec.EDITABLE["workout_template"]["lists"]["sets"]["keys"])
    and spec.EDITABLE["workout_template"]["lists"]["sets"]["keys"]["type"][0] == "choice:reps|time|distance",
    "a new routine, named, then built": lambda: any(b.type == "create" and "workout_template.create" in b.options
                                                    for b in _spec().blocks),
    "a logged workout's sets and times edited: log a skipped set, skip one, change reps and weight": lambda: _editor(
        "workout_session") is not None and {"started_at", "ended_at", "notes"}
    <= set(spec.EDITABLE["workout_session"]["fields"])
    and {"reps", "weight", "skipped"} <= set(spec.EDITABLE["workout_session"]["lists"]["sets"]["keys"]),
    "the exercise catalogue: pick one, add a new one": lambda: all(
        spec.EDITABLE[s]["lists"]["sets"]["keys"]["exercise"][0] == "option_new"
        for s in ("workout_template", "workout_session")),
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
    # all of it the phone's on purpose: it logs live with no Mac, so its screens stay (MAC_RETIRED)
    assert len(MISSING) == 4 and all("phone" in m for m in MISSING)
    assert "workout" in catalog.MAC_RETIRED and "workout" not in catalog.RETIRED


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


def _db():
    from assistant.db import get_db
    return get_db()


def _seed_routine(api):
    for eid, nm in (("ex1", "Squat"), ("ex2", "Push-up"), ("ex3", "Plank")):
        api.post("/workout/exercises", json={"id": eid, "name": nm})
    api.post("/workout/templates", json={"id": "t1", "name": "Full body", "created_at": "2030-01-01T00:00:00",
             "default_rest_between_sets": 75, "blocks": [
                 {"id": "b1", "kind": "single", "exercise_id": "ex1", "rest_between_sets_override": 60,
                  "sets": [{"id": f"s{i}", "type": "reps", "target_reps": 8, "weight_kg": 60} for i in range(2)]},
                 {"id": "b2", "kind": "superset", "exercise_id_a": "ex2", "exercise_id_b": "ex3",
                  "sets_a": [{"id": f"a{i}", "type": "reps", "target_reps": 12} for i in range(2)],
                  "sets_b": [{"id": f"p{i}", "type": "time", "target_seconds": 45} for i in range(2)]}]})


def _shape(t):
    """What a routine IS, without the ids a save renews."""
    out = []
    for b in t["blocks"]:
        sets = [[(s["type"], s.get("target_reps"), s.get("target_seconds"), s.get("weight_kg"))
                 for s in b.get(k) or []] for k in ("sets", "sets_a", "sets_b")]
        out.append((b["kind"], b.get("exercise_id"), b.get("exercise_id_a"), b.get("exercise_id_b"),
                    b.get("rest_between_sets_override"), sets))
    return out


def test_a_routine_goes_through_the_editor_and_back_unchanged(api, tabs):
    """Export before replacing: the editor holds a routine as set rows; saved
    untouched, the routine is what it was, superset and rests included."""
    _seed_routine(api)
    before = _shape(_db().get_workout_template("t1"))
    item = tabs.view("workout")["data"]["routine"]["items"][0]
    rows = item["body"]["sets"]
    assert [(r["exercise"], r["superset"]) for r in rows] == [
        ("Squat", False), ("Squat", False), ("Push-up", True), ("Plank", True), ("Push-up", True), ("Plank", True)]
    assert item["options"]["exercise"] == ["Plank", "Push-up", "Squat"]
    tabs.act("workout", "workout_template.save", item["body"], "t1")
    after = _db().get_workout_template("t1")
    assert _shape(after) == before and after["default_rest_between_sets"] == 75


def test_a_new_exercise_named_in_the_editor_joins_the_catalogue(api, tabs):
    _seed_routine(api)
    body = tabs.view("workout")["data"]["routine"]["items"][0]["body"]
    body["sets"].append({"exercise": "Farmer carry", "type": "distance", "distance": 40})
    tabs.act("workout", "workout_template.save_as", {**body, "name": "Full body plus"}, None)
    names = [e["name"] for e in api.get("/workout/exercises").get_json()]
    assert "Farmer carry" in names
    made = next(t for t in api.get("/workout/templates").get_json() if t["name"] == "Full body plus")
    assert made["blocks"][-1]["sets"][0]["distance_m"] == 40
    assert len(api.get("/workout/templates").get_json()) == 2         # the first one kept


def test_a_superset_is_two_exercises_and_a_bad_row_adds_nothing(api, tabs):
    _seed_routine(api)
    body = tabs.view("workout")["data"]["routine"]["items"][0]["body"]
    body["sets"][0]["superset"] = True                                            # Squat now in the superset run
    body["sets"][1]["superset"] = True
    body["sets"].append({"exercise": "Never added", "type": "reps", "reps": "lots"})
    with pytest.raises(TabError, match="not a number"):
        tabs.act("workout", "workout_template.save", body, "t1")
    assert "Never added" not in [e["name"] for e in api.get("/workout/exercises").get_json()]
    body["sets"].pop()
    with pytest.raises(TabError, match="exactly two"):
        tabs.act("workout", "workout_template.save", body, "t1")


def test_a_new_routine_is_named_then_built(api, tabs):
    tabs.act("workout", "workout_template.create", {"title": "Mobility"}, None)
    items = tabs.view("workout")["data"]["routine"]["items"]
    assert [i["title"] for i in items] == ["Mobility"] and items[0]["body"]["sets"] == []
    with pytest.raises((TabError, ValueError)):
        request_for("workout", "workout_template.create", {"title": "  "}, None)


def test_a_logged_workouts_sets_and_times_are_fixed_in_its_editor(api, tabs):
    _seed_routine(api)
    logs = [{"id": "l1", "exercise_id": "ex1", "type": "reps", "actual_reps": 8, "actual_weight_kg": 60}]
    api.post("/workout/sessions", json={"id": "w1", "template_id": "t1", "started_at": "2030-01-02T10:00:00",
                                        "ended_at": "2030-01-02T10:40:00", "set_logs": logs})
    item = tabs.view("workout")["data"]["session"]["items"][0]
    assert item["title"] == "2030-01-02 10:00 · Full body"
    body = item["body"]
    assert body["sets"] == [{"exercise": "Squat", "type": "reps", "reps": 8, "weight": 60, "skipped": False}]
    body["sets"][0]["reps"] = 10
    body["sets"].append({"exercise": "Plank", "type": "time", "seconds": 30, "skipped": True})
    body["ended_at"] = "2030-01-02 10:50"
    tabs.act("workout", "workout_session.save", body, "w1")
    got = _db().get_workout_session("w1")
    assert [(log["actual_reps"], log["skipped"]) for log in got["set_logs"]] == [(10, False), (None, True)]
    assert got["ended_at"].startswith("2030-01-02T10:50")
    body["ended_at"] = "2030-01-02 09:00"
    with pytest.raises(TabError, match="ends after it starts"):
        tabs.act("workout", "workout_session.save", body, "w1")


def test_a_routine_counts_exercises_not_blocks(api, tabs):
    _seed_routine(api)
    routine = tabs.view("workout")["data"]["routines"]["items"][0]
    assert (routine["exercises"], routine["sets"]) == (3, 6)                      # a superset is two


def test_the_phone_saves_the_workout_editors_through_the_same_routes():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS" / "Features" / "Playground"
    models = (root / "PlaygroundModels.swift").read_text()
    assert '("PUT", "/workout/templates/\\(r)/rows", body)' in models
    assert '("PUT", "/workout/sessions/\\(r)/rows", body)' in models
    assert '("POST", "/workout/templates/rows", body)' in models
    blocks = (root / "PlaygroundBlocks.swift").read_text()
    assert '"workout_template": "workout_template.save"' in blocks and 'kind == "option_new"' in blocks
