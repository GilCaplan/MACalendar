"""The Timer tab as a shipped description (T9 end state): timers and counters
as cards over the routes the Timer tab already has, through named actions.
Invented timers and counters only, the Flask test client, never the live API.

The PARITY list is what the hand-built Timer screen does (Mac `timer_view.py`,
phone `TimerView.swift`), each line either covered by the description (and
checked here) or listed as still missing, so the old screen retires only when
nothing is missing on either platform."""
from __future__ import annotations

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, request_for
from assistant.playground.spec import TabSpec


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


def _spec() -> TabSpec:
    s = catalog.builtin("timer")
    assert s is not None, "timer.json ships and validates"
    return s


def _blocks(kind, **want):
    return [b for b in _spec().blocks
            if b.type == kind and all(getattr(b, k) == v for k, v in want.items())]


def _cards(source):
    return next(iter(_blocks("cards", source=source)), None)


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "list the timers": lambda: _cards("timers") is not None,
    "a timer's time today, all time and earnings": lambda: {"today_seconds", "total_seconds", "earnings"}
    <= set(_cards("timers").show),
    "start and stop a timer, the clock ticking while it runs": lambda: "timer.toggle" in _cards("timers").actions,
    "make a timer": lambda: bool(_blocks("form", action="timer.create")),
    "list the counters": lambda: _cards("counters") is not None,
    "a counter's count, today and payout": lambda: {"count", "today_count", "payout"} <= set(_cards("counters").show),
    "press a counter up and down": lambda: {"counter.add", "counter.subtract"} <= set(_cards("counters").actions),
    "make a counter": lambda: bool(_blocks("form", action="counter.create")),
    "a timer's type, hourly rate, currency, colour and longest session": None,
    "rename, archive or delete a timer or a counter": None,
    "a timer's sessions: list, add one by hand, edit, split, delete": None,
    "a counter's price, direction (owed to me / I owe) and colour": None,
    "a counter's presses by day / week / month, edit or delete a press": None,
    "cash out a counter, and its payouts": None,
    "press groups": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    # The PR lists these; the old screen stays until this list is empty.
    assert len(MISSING) == 7


def test_the_actions_are_fixed_routes_carrying_their_instant():
    m, p, b = request_for("timer", "timer.toggle", {"running": False}, 3)
    assert (m, p) == ("POST", "/timers/3/start") and b["start_time"]
    m, p, b = request_for("timer", "timer.toggle", {"running": True}, 3)
    assert (m, p) == ("POST", "/timers/3/stop") and b["end_time"]
    m, p, b = request_for("timer", "counter.subtract", None, 4)
    assert (m, p, b["delta"]) == ("POST", "/counters/4/press", -1) and b["pressed_at"]
    assert request_for("timer", "timer.create", {"title": "Writing"})[:2] == ("POST", "/timers")
    with pytest.raises(ValueError):
        request_for("timer", "counter.create", {"title": "  "})
    with pytest.raises(ValueError):
        request_for("timer", "timer.toggle", {}, None)


def test_the_view_reads_timers_and_counters_and_the_actions_work(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Writing"})
    tabs.act("timer", "counter.create", {"title": "Glasses of water"})
    view = tabs.view("timer")
    timer = view["data"]["timers"]["items"][0]
    assert timer["title"] == "Writing" and timer["running"] is False and timer["today_seconds"] == 0
    assert [k["key"] for k in view["data"]["timers"]["keys"]] == ["today_seconds", "total_seconds", "earnings"]
    assert {k["kind"] for k in view["data"]["timers"]["keys"]} == {"duration", "money"}
    tabs.act("timer", "timer.toggle", {"running": False}, timer["id"])
    assert tabs.view("timer")["data"]["timers"]["items"][0]["running"] is True
    tabs.act("timer", "timer.toggle", {"running": True}, timer["id"])
    assert tabs.view("timer")["data"]["timers"]["items"][0]["running"] is False

    counter = view["data"]["counters"]["items"][0]
    for action in ("counter.add", "counter.add", "counter.subtract"):
        tabs.act("timer", action, None, counter["id"])
    got = tabs.view("timer")["data"]["counters"]["items"][0]
    assert (got["count"], got["today_count"]) == (1, 1)


def test_cards_take_only_what_their_source_has():
    base = {"name": "work", "label": "Work"}
    with pytest.raises(ValueError, match="only"):
        TabSpec.model_validate({**base, "blocks": [{"type": "cards", "source": "timers", "show": ["count"]}]})
    with pytest.raises(ValueError, match="only offer"):
        TabSpec.model_validate({**base, "blocks": [{"type": "cards", "source": "todos",
                                                   "actions": ["timer.toggle"]}]})
    with pytest.raises(ValueError):
        TabSpec.model_validate({**base, "blocks": [{"type": "cards", "source": "rows"}]})
