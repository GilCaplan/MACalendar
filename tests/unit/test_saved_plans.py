"""Saved plans: a named set of events dropped onto a week or a month (local plan T17).

Gil, 2026-12-01: "Sunday is a run of this type, Tuesday … Thursday … at this
time … a pre-planned thing … give them names … use the JSON to define it."
Flask test client and a calendar of the test's own; the plans are invented.
"""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.plans import apply as plan_apply
from assistant.plans.model import SavedPlan

SUNDAY = dt.date(2026, 12, 6)
WEEK = {"name": "Base week", "kind": "workout", "span": "week", "items": [
    {"day": "sunday", "start": "06:00", "minutes": 90, "title": "Long run", "category": "Fitness"},
    {"day": "tue", "start": "18:00", "end": "19:00", "title": "Intervals"},
    {"day": "Thu", "start": "6:30", "minutes": 50, "title": "Tempo run", "also_todo": True},
]}


@pytest.fixture
def client(fresh_calendar):
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _save(client, body=WEEK):
    got = client.post("/plans", json=body)
    assert got.status_code == 201, got.get_json()
    return got.get_json()


def test_a_week_plan_lands_on_its_weekdays_from_the_start(client):
    plan = _save(client)
    prev = client.post(f"/plans/{plan['id']}/preview", json={"start": SUNDAY.isoformat()}).get_json()
    assert [(i["date"], i["start"], i["end"], i["title"]) for i in prev["items"]] == [
        ("2026-12-06", "06:00", "07:30", "Long run"),
        ("2026-12-08", "18:00", "19:00", "Intervals"),
        ("2026-12-10", "06:30", "07:20", "Tempo run")]


def test_applying_creates_ordinary_events_a_todo_and_one_application(client, fresh_calendar):
    plan = _save(client)
    got = client.post(f"/plans/{plan['id']}/apply", json={"start": SUNDAY.isoformat()}).get_json()
    assert got["events"] == 3 and got["skipped"] == []
    titles = sorted(e["title"] for e in fresh_calendar.get_events_between(SUNDAY, SUNDAY + dt.timedelta(6)))
    assert titles == ["Intervals", "Long run", "Tempo run"]
    tempo = next(e for e in fresh_calendar.get_events_for_day(dt.date(2026, 12, 10)))
    assert fresh_calendar.linked_todo(tempo["id"]) is not None, "also_todo made its linked to-do"
    apps = client.get("/plans/applications").get_json()["applications"]
    assert [(a["plan_name"], a["events"]) for a in apps] == [("Base week", 3)]


def test_repeat_makes_separate_weeks_and_removing_takes_them_all_back(client, fresh_calendar):
    plan = _save(client)
    got = client.post(f"/plans/{plan['id']}/apply", json={"start": SUNDAY.isoformat(), "repeat": 2}).get_json()
    assert got["events"] == 6
    second_sunday = fresh_calendar.get_events_for_day(SUNDAY + dt.timedelta(7))
    assert [e["title"] for e in second_sunday] == ["Long run"]
    gone = client.delete(f"/plans/applications/{got['application_id']}").get_json()
    assert gone["removed_events"] == 6
    assert fresh_calendar.get_events_between(SUNDAY, SUNDAY + dt.timedelta(14)) == []


def test_a_clash_is_shown_before_anything_is_made(client, fresh_calendar):
    fresh_calendar.create_event_from_dict({"title": "Dentist", "date": "2026-12-08", "start_time": "18:30",
                                           "end_time": "19:30", "attendees": "", "location": "",
                                           "description": "", "recurrence": "", "recurrence_end": ""})
    plan = _save(client)
    prev = client.post(f"/plans/{plan['id']}/preview", json={"start": SUNDAY.isoformat()}).get_json()
    assert next(i for i in prev["items"] if i["title"] == "Intervals")["clashes"] == ["Dentist"]
    assert len(fresh_calendar.get_events_for_day(dt.date(2026, 12, 8))) == 1   # preview made nothing


def test_a_month_plan_skips_a_day_the_month_lacks_and_says_so(client):
    plan = _save(client, {"name": "Month end", "span": "month", "items": [
        {"day": 31, "title": "Review the month"}, {"day": 1, "title": "Plan the month"}]})
    prev = client.post(f"/plans/{plan['id']}/preview", json={"start": "2026-11-01", "repeat": 2}).get_json()
    assert [i["date"] for i in prev["items"]] == ["2026-11-01", "2026-12-01", "2026-12-31"]
    assert prev["skipped"] == ["Review the month: no day 31 between 2026-11-01 and 2026-11-30"]


def test_export_is_the_json_that_imports_it_again(client):
    plan = _save(client)
    exported = client.get(f"/plans/{plan['id']}").get_json()
    again = _save(client, {k: v for k, v in exported.items() if k not in ("id", "created_at", "updated_at")})
    assert again["items"] == plan["items"] and again["id"] != plan["id"]


@pytest.mark.parametrize("bad,why", [
    ({"name": "", "items": []}, "name"),
    ({"name": "x", "items": [{"day": "funday", "title": "a"}]}, "weekday"),
    ({"name": "x", "items": [{"day": "mon", "start": "25:00", "title": "a"}]}, "HH:MM"),
    ({"name": "x", "items": [{"day": "mon", "start": "10:00", "end": "09:00", "title": "a"}]}, "after"),
    ({"name": "x", "span": "month", "items": [{"day": "mon", "title": "a"}]}, "day of the month"),
    ({"name": "x", "span": "days", "items": []}, "how many days"),
])
def test_a_bad_plan_is_refused_with_the_reason_and_never_stored(client, bad, why):
    got = client.post("/plans", json=bad)
    assert got.status_code == 400 and why in got.get_json()["error"]
    assert client.get("/plans").get_json()["plans"] == []


def test_the_reason_never_repeats_what_was_sent(client):
    got = client.post("/plans", json={"name": "x", "items": [{"day": "<script>zqx", "title": "a"}]})
    assert got.status_code == 400 and "zqx" not in got.get_data(as_text=True)


def test_bad_start_and_repeat_are_refused(client):
    plan = _save(client)
    assert client.post(f"/plans/{plan['id']}/apply", json={"start": "soon"}).status_code == 400
    assert client.post(f"/plans/{plan['id']}/apply", json={"start": "2026-12-06", "repeat": 99}).status_code == 400


def test_the_plans_replicate_and_their_links_follow_a_renumbered_row(fresh_calendar):
    from assistant.sync import changelog
    got = changelog.tables(changelog.connect(fresh_calendar.path))
    assert {"saved_plans", "plan_applications", "plan_application_items"} <= set(got)
    assert ("plan_application_items", "event_id") in changelog.FKS["events"]
    assert ("plan_application_items", "todo_id") in changelog.FKS["todos"]


def test_nothing_in_the_code_knows_a_kind():
    """'workout' and 'meals' are words in the data, never branches in code:
    no string literal in the plans code (docstrings aside) names a kind."""
    import ast
    import pathlib
    for p in pathlib.Path(plan_apply.__file__).parent.glob("*.py"):
        tree = ast.parse(p.read_text())
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
                and n.body and isinstance(n.body[0], ast.Expr)
                and isinstance(n.body[0].value, ast.Constant)}
        literals = [n.value.lower() for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
        for word in ("workout", "meal", "holiday", "sport"):
            assert not any(word in s for s in literals), f"{p.name} names the kind {word!r}"
    assert SavedPlan(name="Festival meals", kind="Meals", items=[]).kind == "meals"


# -- Gil's answers, 2026-12-01 ---------------------------------------------------------

TODAY = dt.date.today()
DAILY = {"name": "Every day", "span": "days", "span_days": 7, "repeat": 2, "items": [
    {"day": d, "start": "07:00", "minutes": 30, "title": f"Walk {d}"} for d in range(7)]}


def test_the_repeat_is_the_plans_own_and_a_use_may_override_it(client):
    plan = _save(client, DAILY)
    assert plan["repeat"] == 2
    got = client.post(f"/plans/{plan['id']}/apply", json={"start": "2027-01-03"}).get_json()
    assert got["events"] == 14                                     # the plan's 2 periods
    got = client.post(f"/plans/{plan['id']}/apply", json={"start": "2027-03-07", "repeat": 1}).get_json()
    assert got["events"] == 7


def test_the_current_use_is_offered_only_when_the_plan_covers_today(client):
    plan = _save(client, {**DAILY, "repeat": 1})
    assert client.get(f"/plans/{plan['id']}").get_json()["current_use"] is None
    client.post(f"/plans/{plan['id']}/apply", json={"start": (TODAY + dt.timedelta(30)).isoformat()})
    assert client.get(f"/plans/{plan['id']}").get_json()["current_use"] is None, "a future use is not current"
    client.post(f"/plans/{plan['id']}/apply", json={"start": TODAY.isoformat()})
    cur = client.get(f"/plans/{plan['id']}").get_json()["current_use"]
    assert cur and cur["period_start"] == TODAY.isoformat()


def test_an_edit_changes_only_future_uses_unless_the_current_is_asked_for(client, fresh_calendar):
    plan = _save(client, {**DAILY, "repeat": 1})
    client.post(f"/plans/{plan['id']}/apply", json={"start": TODAY.isoformat()})
    future = (TODAY + dt.timedelta(30))
    client.post(f"/plans/{plan['id']}/apply", json={"start": future.isoformat()})
    edited = {**DAILY, "repeat": 1, "items": [{**i, "title": i["title"].replace("Walk", "Run")}
                                              for i in DAILY["items"]]}
    got = client.put(f"/plans/{plan['id']}", json=edited).get_json()
    assert got["current_redone"] == 0
    this_week = [e["title"] for e in fresh_calendar.get_events_between(TODAY, TODAY + dt.timedelta(6))]
    assert this_week and all(t.startswith("Walk") for t in this_week), "applied weeks are left alone"
    got = client.put(f"/plans/{plan['id']}", json={**edited, "also_current": True}).get_json()
    assert got["current_redone"] == 7
    this_week = [e["title"] for e in fresh_calendar.get_events_between(TODAY, TODAY + dt.timedelta(6))]
    assert len(this_week) == 7 and all(t.startswith("Run") for t in this_week)
    later = [e["title"] for e in fresh_calendar.get_events_between(future, future + dt.timedelta(6))]
    assert all(t.startswith("Walk") for t in later), "only the current period was redone"
    apps = client.get("/plans/applications").get_json()["applications"]
    assert sorted(a["events"] for a in apps) == [7, 7], "the redone week stays one application"



# -- where a cycle starts (Gil, 2026-12-01) --------------------------------------------

def test_a_tuesday_to_tuesday_week_starts_on_the_next_tuesday(client):
    plan = _save(client, {**WEEK, "anchor": "tuesday"})
    prev = client.post(f"/plans/{plan['id']}/preview", json={"start": "2026-12-06"}).get_json()
    assert prev["starts"] == "2026-12-08"                       # Sunday picked -> the Tuesday after
    assert [i["date"] for i in prev["items"]] == ["2026-12-08", "2026-12-10", "2026-12-13"]


def test_a_15th_to_15th_month_places_each_day_inside_its_cycle(client):
    plan = _save(client, {"name": "Mid-month", "span": "month", "anchor": 15, "items": [
        {"day": 20, "title": "Pay rent"}, {"day": 3, "title": "Budget review"}]})
    prev = client.post(f"/plans/{plan['id']}/preview", json={"start": "2026-12-01"}).get_json()
    assert prev["starts"] == "2026-12-15"
    assert [(i["date"], i["title"]) for i in prev["items"]] == [
        ("2026-12-20", "Pay rent"), ("2027-01-03", "Budget review")]


def test_a_start_day_a_short_month_lacks_falls_on_its_last_day(client):
    plan = _save(client, {"name": "Month end", "span": "month", "anchor": 31, "items": [
        {"day": 31, "title": "Close the books"}]})
    prev = client.post(f"/plans/{plan['id']}/preview", json={"start": "2027-02-01", "repeat": 2}).get_json()
    assert prev["starts"] == "2027-02-28"
    assert [i["date"] for i in prev["items"]] == ["2027-03-31"]
    assert prev["skipped"] == ["Close the books: no day 31 between 2027-02-28 and 2027-03-30"]


@pytest.mark.parametrize("bad", [{"span": "week", "anchor": "someday"},
                                 {"span": "month", "anchor": 40}])
def test_an_anchor_outside_its_span_is_refused(client, bad):
    assert client.post("/plans", json={"name": "x", "items": [], **bad}).status_code == 400
