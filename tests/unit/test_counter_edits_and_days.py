"""Counters and Timer's today line: the bugs a read of the logic found (2026-12-17).

- A press stores what it is worth (2026-12-06), so editing its count has to
  rescale that worth: +1 edited to +3 still paid one unit.
- The phone stamps in UTC (`…Z`), and the day was read off the text, so a
  press at 00:30 in Israel counted for yesterday.
- A press of `delta: 0` counted +1 (`0 or 1`); a cash-out stamped "soon"
  paid everything and stored "soon" as the payout time.
- A cash-out's cycle starts where the previous one ended (or when the counter
  was made), not at its first press (Gil: "can be when the last counter paid
  out not necessarily when next click afterward").
- Timer's today line counted a session that crossed midnight whole.
- Reset discarded every press, paid ones too, so "Paid out" kept a total
  whose presses were gone. It now clears the open cycle only.
"""
from __future__ import annotations

import datetime
import time

import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "cal.db"))
    import assistant.db as _db
    monkeypatch.setattr(_db, "_db_instance", None)
    from assistant.api.server import create_app
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture
def israel(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Jerusalem")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _counter(client, cid):
    return next(c for c in client.get("/counters").get_json()["counters"] if c["id"] == cid)


def _new(client, price=0):
    return client.post("/counters", json={"title": "Rides", "price_per_unit": price}).get_json()["id"]


def test_editing_a_press_count_rescales_its_worth(client):
    cid = _new(client, 10)
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    pid = client.get(f"/counters/{cid}/presses").get_json()["presses"][0]["id"]
    client.patch(f"/counter_presses/{pid}", json={"delta": 3})
    c = _counter(client, cid)
    assert (c["count"], c["payout"]) == (3, 30.0)
    client.post(f"/counters/{cid}/press", json={"delta": -1})      # takes back one unit at 10
    c = _counter(client, cid)
    assert (c["count"], c["payout"]) == (2, 20.0)
    client.patch(f"/counter_presses/{pid}", json={"delta": 0})
    c = _counter(client, cid)
    assert (c["count"], c["payout"]) == (-1, -10.0)


def test_a_press_at_its_own_amount_keeps_its_price_per_unit_when_edited(client):
    cid = _new(client, 10)
    client.post(f"/counters/{cid}/press", json={"delta": 2, "amount": 9})
    pid = client.get(f"/counters/{cid}/presses").get_json()["presses"][0]["id"]
    client.patch(f"/counter_presses/{pid}", json={"delta": 4})
    assert _counter(client, cid)["payout"] == 18.0


@pytest.mark.parametrize("body", [{"delta": 0}, {"delta": "x"}, {"delta": 1.5}, {"delta": True},
                                  {"pressed_at": "soon"}])
def test_a_press_that_is_not_one_is_refused(client, body):
    cid = _new(client)
    assert client.post(f"/counters/{cid}/press", json=body).status_code == 400
    assert _counter(client, cid)["total_count"] == 0


def test_a_press_with_no_delta_is_one_tap(client):
    cid = _new(client)
    client.post(f"/counters/{cid}/press", json={})
    assert _counter(client, cid)["count"] == 1


@pytest.mark.parametrize("body", [{"cashed_at": "soon"}, {"amount": "abc"}, {"amount": -5}])
def test_a_cash_out_that_is_not_one_is_refused_and_pays_nothing(client, body):
    cid = _new(client, 5)
    client.post(f"/counters/{cid}/press", json={"delta": 2})
    assert client.post(f"/counters/{cid}/cashout", json=body).status_code == 400
    assert _counter(client, cid)["count"] == 2
    assert client.get(f"/counters/{cid}/payouts").get_json()["payouts"] == []


def test_a_cycle_starts_at_the_previous_cash_out_or_the_counter(client):
    cid = _new(client, 5)
    created = _counter(client, cid)["created_at"]
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    client.post(f"/counters/{cid}/cashout", json={"cashed_at": "2030-01-01T10:00:00+02:00"})
    client.post(f"/counters/{cid}/press", json={"delta": 1, "pressed_at": "2030-01-03T09:00:00+02:00"})
    client.post(f"/counters/{cid}/cashout", json={"cashed_at": "2030-01-05T10:00:00+02:00"})
    second, first = client.get(f"/counters/{cid}/payouts").get_json()["payouts"]
    assert first["cycle_started_at"] == created
    assert second["cycle_started_at"] == "2030-01-01T10:00:00+02:00"


def test_a_phone_press_after_local_midnight_counts_today(client, israel):
    cid = _new(client)
    local = datetime.datetime.now().astimezone().replace(hour=0, minute=30, second=0, microsecond=0)
    utc = local.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert utc[:10] != local.date().isoformat()        # the case: UTC is still yesterday
    client.post(f"/counters/{cid}/press", json={"delta": 1, "pressed_at": utc})
    assert _counter(client, cid)["today_count"] == 1
    day = client.get(f"/counters/{cid}/presses?group=day").get_json()["groups"][0]
    assert day["start"] == local.date().isoformat()
    from assistant.db import get_db
    from assistant.features.timer import totals
    assert totals.today(get_db(), now=local + datetime.timedelta(hours=1))["counted"] == 1


def test_todays_time_is_only_the_part_of_a_session_inside_today(client, israel):
    from assistant.db import get_db
    from assistant.features.timer import totals
    db = get_db()
    now = datetime.datetime.now().astimezone().replace(hour=3, minute=0, second=0, microsecond=0)
    midnight = now.replace(hour=0)
    tid = db.create_timer("Work", hourly_rate=60)
    sid = db.create_timer_session(tid, start_time=(midnight - datetime.timedelta(hours=2)).isoformat())
    db.update_timer_session(sid, end_time=(midnight + datetime.timedelta(hours=1)).isoformat())
    db.create_timer_session(tid, start_time=(midnight - datetime.timedelta(hours=1)).isoformat())  # running
    got = totals.today(db, now=now)
    assert got["seconds"] == (1 + 3) * 3600
    assert got["earned"] == [{"currency": "ILS", "amount": 240.0}]
    assert got["running"] is True


def test_reset_clears_the_open_cycle_and_keeps_what_was_paid(client):
    cid = _new(client, 5)
    client.post(f"/counters/{cid}/press", json={"delta": 2})
    client.post(f"/counters/{cid}/cashout", json={})
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    assert client.post(f"/counters/{cid}/reset").get_json() == {"discarded": 2}
    c = _counter(client, cid)
    assert (c["count"], c["payout"], c["total_count"], c["paid_out"]) == (0, 0.0, 2, 10.0)
    assert len(client.get(f"/counters/{cid}/presses").get_json()["presses"]) == 1
    assert client.post(f"/counters/{cid}/reset").get_json() == {"discarded": 0}


def test_a_day_never_goes_below_zero_and_an_earlier_day_is_taken_off_in_every_press(client):
    """Gil, 2026-12-22: "shouldn't let me go to negative clicks on today. Should be
    an option if want to remove clicks from previous days" (Every press, which
    already removes any one press)."""
    cid = client.post("/counters", json={"title": "Reps"}).get_json()["id"]
    no = client.post(f"/counters/{cid}/press", json={"delta": -1})
    assert no.status_code == 409 and "Every press" in no.get_json()["error"]
    assert client.post(f"/counters/{cid}/press", json={}).status_code == 200
    assert client.post(f"/counters/{cid}/press", json={"delta": -1}).status_code == 200
    assert _counter(client, cid)["today_count"] == 0
    assert client.post(f"/counters/{cid}/press", json={"delta": -1}).status_code == 409
    # an earlier day: its own presses are what can come off it
    yesterday = (datetime.datetime.now() - datetime.timedelta(days=1)).replace(microsecond=0).isoformat()
    assert client.post(f"/counters/{cid}/press", json={"delta": -1, "pressed_at": yesterday}).status_code == 409
    assert client.post(f"/counters/{cid}/press", json={"pressed_at": yesterday}).status_code == 200
    press = client.get(f"/counters/{cid}/presses").get_json()["presses"]
    old = next(p for p in press if p["pressed_at"].startswith(yesterday[:10]))
    assert client.delete(f"/counter_presses/{old['id']}").status_code == 200       # Every press's remove
