"""Detail rows that act (spec.DETAIL_ROWS): a timer's sessions added by hand,
edited, split and deleted; a counter's presses edited and deleted; and each
card carrying its item's colour. Invented timers, the Flask test client,
never the live API."""
from __future__ import annotations

import pytest

from assistant.playground.client import TabClient, TabError, instant, request_for
from assistant.playground.spec import ACTIONS, CONFIRM_ACTIONS, DETAIL_ACTIONS, DETAIL_ROWS, DETAILS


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


def _detail(tabs, block, item, name):
    return tabs.act("timer", "block.query", {"item": item, "detail": name}, block)


def test_every_row_action_is_named_routed_and_a_delete_asks_first():
    for source, per in DETAIL_ROWS.items():
        for name, can in per.items():
            assert name in DETAILS[source]
            if "delete" in can:
                assert can["delete"] in CONFIRM_ACTIONS
    for a in DETAIL_ACTIONS:
        assert a in ACTIONS
    assert request_for("timer", "timer_session.split", None, 4) == ("POST", "/timer_sessions/4/split", {})
    assert request_for("timer", "counter_press.delete", None, 4) == ("DELETE", "/counter_presses/4", None)


def test_typed_times_are_checked_and_never_sent_as_typed():
    assert instant("2030-05-01 09:30", "Started").startswith("2030-05-01T09:30:00")
    for bad in ("tomorrow", "2030-13-01 09:30", "2030-05-01", "'; drop table--"):
        with pytest.raises(ValueError, match="Started is a date and a time"):
            request_for("timer", "timer_session.update", {"start_time": bad}, 1)
    with pytest.raises(ValueError, match="ends before"):
        request_for("timer", "timer_session.create", {"start_time": "2030-05-01 10:00",
                                                      "end_time": "2030-05-01 09:00"}, 1)
    with pytest.raises(ValueError, match="whole number"):
        request_for("timer", "counter_press.update", {"delta": "lots"}, 1)


def test_the_routes_refuse_what_is_not_a_time_or_a_count(api):
    t = api.post("/timers", json={"title": "Reading"}).get_json()["id"]
    sid = api.post(f"/timers/{t}/sessions", json={"start_time": "2030-05-01T09:00:00+00:00",
                                                  "end_time": "2030-05-01T10:00:00+00:00"}).get_json()["id"]
    r = api.patch(f"/timer_sessions/{sid}", json={"end_time": "<script>"})
    assert r.status_code == 400 and "<script>" not in r.get_data(as_text=True)
    assert api.patch(f"/timer_sessions/{sid}", json={"id": 99, "timer_id": 5}).status_code == 200
    c = api.post("/counters", json={"title": "Cups"}).get_json()["id"]
    api.post(f"/counters/{c}/press", json={"delta": 1})
    pid = api.get(f"/counters/{c}/presses").get_json()["presses"][0]["id"]
    assert api.patch(f"/counter_presses/{pid}", json={"delta": "9"}).status_code == 400
    assert api.patch(f"/counter_presses/{pid}", json={"delta": True}).status_code == 400
    assert api.post("/timer_sessions/987654/split").status_code == 404


def test_sessions_are_added_edited_split_and_deleted(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Reading"})
    item = tabs.view("timer")["data"]["timers"]["items"][0]["id"]
    got = _detail(tabs, "timers", item, "sessions")
    assert got["add"]["action"] == "timer_session.create" and got["row_actions"] == [
        "timer_session.split", "timer_session.delete"] and got["rows"] == []

    tabs.act("timer", "timer_session.create", {"start_time": "2030-05-01 09:00", "end_time": "2030-05-01 11:00",
                                              "notes": "chapter one"}, item)
    rows = _detail(tabs, "timers", item, "sessions")["rows"]
    assert [(r["start"], r["end"], r["minutes"], r["notes"]) for r in rows] == [
        ("Wed 1 May 2030, 09:00", "11:00", 120, "chapter one")]     # in words; the end, same day, its time
    assert rows[0]["settings"]["start_time"] == "2030-05-01 09:00"

    tabs.act("timer", "timer_session.update", {"end_time": "2030-05-01 10:00", "notes": "short"}, rows[0]["id"])
    rows = _detail(tabs, "timers", item, "sessions")["rows"]
    assert (rows[0]["minutes"], rows[0]["notes"]) == (60, "short")

    tabs.act("timer", "timer_session.split", None, rows[0]["id"])
    rows = _detail(tabs, "timers", item, "sessions")["rows"]
    assert sorted(r["minutes"] for r in rows) == [30, 30]

    tabs.act("timer", "timer_session.delete", None, rows[0]["id"])
    assert len(_detail(tabs, "timers", item, "sessions")["rows"]) == 1


def test_a_press_is_edited_and_deleted(api, tabs):
    tabs.act("timer", "counter.create", {"title": "Cups"})
    item = tabs.view("timer")["data"]["counters"]["items"][0]["id"]
    tabs.act("timer", "counter.add", None, item)
    got = _detail(tabs, "counters", item, "presses")
    assert got["edit"]["save"] == "counter_press.update" and got["add"]["action"] == "counter_press.create"
    press = got["rows"][0]
    tabs.act("timer", "counter_press.update", {"delta": "3", "label": "big one",
                                               "pressed_at": "2030-05-01 08:15"}, press["id"])
    row = _detail(tabs, "counters", item, "presses")["rows"][0]
    assert (row["delta"], row["label"], row["when"]) == (3, "big one", "Wed 1 May 2030, 08:15")
    assert row["settings"]["pressed_at"] == "2030-05-01 08:15"      # the Edit form keeps what it types
    tabs.act("timer", "counter_press.delete", None, press["id"])
    assert _detail(tabs, "counters", item, "presses")["rows"] == []
    with pytest.raises(TabError):
        tabs.act("timer", "counter_press.update", {"pressed_at": "soon"}, press["id"])


def test_a_card_carries_its_items_colour_and_only_a_colour(api, tabs):
    tabs.act("timer", "timer.create", {"title": "Reading"})
    item = tabs.view("timer")["data"]["timers"]["items"][0]["id"]
    tabs.act("timer", "timer.update", {"color": "#1a6fc4"}, item)
    assert tabs.view("timer")["data"]["timers"]["items"][0]["color"] == "#1a6fc4"
    api.patch(f"/timers/{item}", json={"color": "red; background: url(x)"})
    assert tabs.view("timer")["data"]["timers"]["items"][0]["color"] == ""


def test_a_press_added_at_another_amount_a_payout_changed_and_a_hard_reset(api, tabs):
    tabs.act("timer", "counter.create", {"title": "Rides"})
    item = tabs.view("timer")["data"]["counters"]["items"][0]["id"]
    tabs.act("timer", "counter.update", {"price_per_unit": "10"}, item)
    tabs.act("timer", "counter_press.create", {"pressed_at": "2020-05-01 08:00", "amount": "25", "label": "long"},
             item)
    rows = _detail(tabs, "counters", item, "presses")["rows"]
    assert [(r["delta"], r["amount"], r["label"]) for r in rows] == [(1, 25, "long")]
    with pytest.raises(ValueError, match="Worth is a number"):
        request_for("timer", "counter_press.create", {"amount": "-3"}, item)

    tabs.act("timer", "counter.cashout", None, item)
    pay = _detail(tabs, "counters", item, "payouts")
    assert pay["edit"]["save"] == "counter_payout.update" and pay["row_actions"] == ["counter_payout.delete"]
    tabs.act("timer", "counter_payout.update", {"amount": "20", "note": "less"}, pay["rows"][0]["id"])
    row = _detail(tabs, "counters", item, "payouts")["rows"][0]
    assert (row["amount"], row["note"]) == (20, "less")
    tabs.act("timer", "counter_payout.delete", None, row["id"])
    assert _detail(tabs, "counters", item, "payouts")["rows"] == []

    tabs.act("timer", "counter.add", None, item)
    card = tabs.view("timer")["data"]["counters"]["items"][0]
    assert card["presses"] == 2
    assert tabs.act("timer", "counter.reset", None, item) == {"discarded": 2}
    assert _detail(tabs, "counters", item, "presses")["rows"] == []
    assert api.post("/counters/987654/reset").status_code == 404
    assert api.patch(f"/counter_payouts/{row['id']}", json={"amount": "x"}).status_code == 400
    assert api.post(f"/counters/{item}/press", json={"amount": "x"}).status_code == 400


def test_archived_items_have_their_own_cards_and_come_back(api, tabs):
    from assistant.playground.spec import TabSpec
    tabs.act("timer", "timer.create", {"title": "Old project"})
    item = tabs.view("timer")["data"]["timers"]["items"][0]["id"]
    tabs.act("timer", "timer.update", {"archived": True}, item)
    data = tabs.view("timer")["data"]
    assert data["timers"]["items"] == [] and [i["title"] for i in data["archived_timers"]["items"]] == ["Old project"]
    tabs.act("timer", "timer.update", {"archived": False}, item)
    assert tabs.view("timer")["data"]["archived_timers"]["items"] == []
    with pytest.raises(ValueError, match="keep archived items"):
        TabSpec.model_validate({"version": 1, "name": "mine", "label": "Mine", "blocks": [
            {"type": "cards", "source": "todos", "archived": True}]})


def test_dates_in_detail_rows_read_as_words():
    """Rows read "2026-12-17 14:05" (Gil, 2026-12-17: "looks ugly"): now a day
    in words and the time, and a history row's span as one phrase."""
    import datetime as dt

    from assistant.playground.routes import _period, _when
    today = dt.date(2026, 12, 17)                     # a Thursday
    assert _when("2026-12-17T14:05:00", today) == "Today, 14:05"
    assert _when("2026-12-16T09:12:00", today) == "Yesterday, 09:12"
    assert _when("2026-12-14T08:00:00", today) == "Monday, 08:00"
    assert _when("2026-11-30T08:00:00", today) == "Mon 30 Nov, 08:00"
    assert _when("2025-11-30T08:00:00", today) == "Sun 30 Nov 2025, 08:00"
    assert _when("", today) == "" and _when("soon", today) == "soon"
    assert _period("2026-12-17", "2026-12-17", "day", today) == "Today"
    assert _period("2026-12-13", "2026-12-19", "week", today) == "This week"
    assert _period("2026-12-06", "2026-12-12", "week", today) == "6 – 12 Dec"
    assert _period("2025-12-28", "2026-01-03", "week", today) == "28 Dec – 3 Jan"
    assert _period("2025-12-21", "2025-12-27", "week", today) == "21 – 27 Dec 2025"
    assert _period("2026-12-01", "2026-12-31", "month", today) == "December"
    assert _period("2025-11-01", "2025-11-30", "month", today) == "November 2025"
