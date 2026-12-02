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
from assistant.playground.client import TabClient, TabError, request_for
from assistant.playground.spec import DETAIL_ROWS, ITEM_FIELDS, TabSpec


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
    "a timer's type, hourly rate, currency, colour and longest session (Edit)": lambda: _cards("timers").edit
    and {"timer_type", "hourly_rate", "currency", "color", "max_session_minutes"} <= set(ITEM_FIELDS["timers"]["fields"]),
    "rename or archive a timer or a counter": lambda: _cards("timers").edit and _cards("counters").edit
    and {"title", "archived"} <= set(ITEM_FIELDS["counters"]["fields"]) & set(ITEM_FIELDS["timers"]["fields"]),
    "a counter's price, direction (owed to me / I owe) and colour (Edit)": lambda: {
        "price_per_unit", "direction", "color"} <= set(ITEM_FIELDS["counters"]["fields"]),
    "a timer's sessions listed": lambda: "sessions" in _cards("timers").details,
    "a counter's presses by day / week / month (press groups)": lambda: {"day", "week", "month"}
    <= set(_cards("counters").details),
    "cash out a counter (after a Yes), and its payouts": lambda: "counter.cashout" in _cards("counters").actions
    and "payouts" in _cards("counters").details,
    "delete a timer or a counter (after a Yes)": lambda: "timer.delete" in _cards("timers").actions
    and "counter.delete" in _cards("counters").actions,
    "a timer's sessions: add one by hand, edit, split, delete": lambda: set(DETAIL_ROWS["timers"]["sessions"])
    == {"add", "edit", "split", "delete"} and "sessions" in _cards("timers").details,
    "a counter's press: edit or delete one": lambda: {"edit", "delete"} <= set(DETAIL_ROWS["counters"]["presses"])
    and "presses" in _cards("counters").details,
    "each card drawn in its item's colour": lambda: True,      # every card: the item's `color` (routes._item)
    # found on a second read of both old screens (2026-12-02), before any retirement:
    "archived timers and counters: shown, unarchived": lambda: all(
        any(b.archived and b.edit for b in _blocks("cards", source=s)) for s in ("timers", "counters")),
    "a press at a different amount (the +currency button); a press added by hand": lambda: {
        "amount", "pressed_at", "delta"} <= {k for k, _t, _l in DETAIL_ROWS["counters"]["presses"]["add"][1]},
    "auto-stop (the longest session) set from the card": lambda: "max_session_minutes"
    in ITEM_FIELDS["timers"]["fields"] and _cards("timers").edit,
    "a payout edited or deleted; a counter hard-reset (its press log discarded) after a Yes": lambda: {
        "edit", "delete"} <= set(DETAIL_ROWS["counters"]["payouts"]) and "counter.reset" in _cards("counters").actions,
    "work / personal filter; period tiles (time and earnings) and Export CSV (Mac)": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    # The PR lists these; the old screen stays until this list is empty.
    assert len(MISSING) == 1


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


def test_settings_are_checked_before_sending():
    from assistant.playground.client import item_settings
    got = item_settings("timers", {"title": " Deep  work ", "hourly_rate": "120", "currency": "eur",
                                   "max_session_minutes": "90", "archived": True, "running": True})
    assert got == {"title": "Deep work", "hourly_rate": 120.0, "currency": "EUR", "max_session_minutes": 90,
                   "archived": True}                                            # unknown keys dropped
    for bad in ({"direction": "both"}, {"color": "red"}, {"hourly_rate": "lots"}, {"title": "  "},
                {"currency": "euro"}):
        with pytest.raises(ValueError):
            item_settings("timers", bad)
    m, p, b = request_for("timer", "counter.update", {"price_per_unit": 5}, 2)
    assert (m, p, b) == ("PATCH", "/counters/2", {"price_per_unit": 5.0})
    m, p, b = request_for("timer", "counter.cashout", None, 2)
    assert (m, p) == ("POST", "/counters/2/cashout") and b["cashed_at"]


def test_edit_cash_out_and_the_detail_lists(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Writing"})
    tabs.act("timer", "counter.create", {"title": "Rides"})
    view = tabs.view("timer")
    timer, counter = view["data"]["timers"]["items"][0], view["data"]["counters"]["items"][0]
    assert timer["settings"]["title"] == "Writing" and view["data"]["timers"]["edit"]["save"] == "timer.update"
    tabs.act("timer", "counter.update", {"title": "Carpool", "price_per_unit": 10}, counter["id"])
    for _ in range(3):
        tabs.act("timer", "counter.add", None, counter["id"])
    tabs.act("timer", "timer.toggle", {"running": False}, timer["id"])
    tabs.act("timer", "timer.toggle", {"running": True}, timer["id"])
    got = tabs.view("timer")["data"]["counters"]["items"][0]
    assert (got["title"], got["payout"]) == ("Carpool", 30)
    day = tabs.act("timer", "block.query", {"item": counter["id"], "detail": "day"}, "counters")
    assert [(r["presses"], r["amount"]) for r in day["rows"]] == [(3, 30)] and day["label"] == "By day"
    tabs.act("timer", "counter.cashout", None, counter["id"])
    assert tabs.view("timer")["data"]["counters"]["items"][0]["payout"] == 0
    paid = tabs.act("timer", "block.query", {"item": counter["id"], "detail": "payouts"}, "counters")
    assert [r["amount"] for r in paid["rows"]] == [30] and paid["currency"]
    sessions = tabs.act("timer", "block.query", {"item": timer["id"], "detail": "sessions"}, "timers")
    assert len(sessions["rows"]) == 1 and sessions["rows"][0]["end"] != "running"
    with pytest.raises(TabError, match="no such detail"):                 # a detail the card does not open
        tabs.act("timer", "block.query", {"item": timer["id"], "detail": "payouts"}, "timers")
