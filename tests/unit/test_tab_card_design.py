"""One card design for every described tab (critique #7, #6, #16; Gil,
2026-12-24): which key is a card's figure, its facts and its primary option
are decided once, on the hub, and sent with the data; the totals say how
many sessions still run so a screen can keep them up with the card; a tab
may cap how wide its content grows. Invented items only."""
from __future__ import annotations

import datetime as dt

import pytest

from assistant.playground import spec
from assistant.playground.client import TabClient


def keys(*pairs):
    return [{"key": k, "kind": kind, "label": k} for k, kind in pairs]


def test_the_figure_is_the_first_shown_key_of_a_figure_kind():
    got = spec.card_shape(keys(("course", "text"), ("due_date", "due"), ("on_calendar", "text")),
                          ["assignment.toggle", "assignment.to_event", "assignment.delete"], [])
    assert got == {"figure": "due_date", "facts": ["course", "on_calendar"], "more_facts": [],
                   "primary": ["assignment.toggle"]}
    # no figure kind among them (a device): no figure, every key a fact
    assert spec.card_shape(keys(("kind", "text"), ("state", "text")), [], [])["figure"] == ""


def test_at_most_three_facts_the_rest_behind_the_more():
    got = spec.card_shape(keys(("when", "text"), ("how", "text"), ("device", "text"), ("did", "text"),
                               ("fixed", "text")), [], [])
    assert got["facts"] == ["when", "how", "device"] and got["more_facts"] == ["did", "fixed"]


def test_a_delete_a_move_or_anything_asked_first_is_never_primary():
    shape = spec.card_shape(keys(("open", "count")), ["course.up", "course.down", "course.clear_completed",
                                                      "course.delete"], ["assignments"])
    assert shape["primary"] == ["detail:assignments"]            # nothing it changes: its first list
    assert spec.card_shape([], ["device.revoke"], [])["primary"] == []
    assert spec.card_shape([], ["counter.add", "counter.subtract", "counter.cashout"], [])["primary"] == \
        ["counter.add", "counter.subtract"]                      # the + and - are a pair


def test_a_tab_width_is_clamped_and_zero_means_the_whole_window():
    base = {"name": "plain_one", "label": "Plain"}
    assert spec.TabSpec(**base).width == 0
    assert spec.TabSpec(**base, width=100).width == 480
    assert spec.TabSpec(**base, width=99999).width == 1600
    assert spec.TabSpec(**base, width=960).width == 960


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


def test_cards_carry_their_shape_and_tasks_say_their_width(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Shed"})
    timers = tabs.view("timer")["data"]["timers"]
    assert timers["shape"] == {"figure": "today_seconds", "facts": ["total_seconds", "earnings"],
                               "more_facts": [], "primary": ["timer.toggle"]}
    assert tabs.view("tasks")["tab"]["width"] == 960


def test_the_totals_say_how_many_sessions_still_run_and_when_they_were_read(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Shed"})
    tabs.act("timer", "timer.create", {"title": "Desk"})
    ids = {t["title"]: t["id"] for t in api.get("/timers").get_json()["timers"]}
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    api.post(f"/timers/{ids['Desk']}/sessions", json={
        "start_time": (now - dt.timedelta(hours=2)).isoformat(),
        "end_time": (now - dt.timedelta(hours=1)).isoformat()})
    tabs.act("timer", "timer.toggle", {"running": False}, ids["Shed"])
    got = tabs.view("timer")["data"]["totals"]
    assert got["ticking"] == 1 and got["today"]["ticking"] == 1 and got["as_of"] > 0
    tabs.act("timer", "timer.toggle", {"running": True}, ids["Shed"])
    got = tabs.view("timer")["data"]["totals"]
    assert got["ticking"] == 0 and got["today"]["ticking"] == 0

