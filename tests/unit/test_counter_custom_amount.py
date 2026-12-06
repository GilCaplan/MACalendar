"""A counter press can be worth something other than the counter's price.

A carpool counter costs 7.5 a ride, but one ride cost 5. Until 2026-10-22 the
payout was `count × price_per_unit`, so the only way to log that ride was to
log it wrong. A press now carries an optional `amount`; NULL keeps meaning
"the counter's price", read when the total is computed. Since 2026-12-06 a
new price is for presses from then on (Gil: "it should only affect the presses
at that price when clicked, not change current payout"): changing it first
writes the old price onto every earlier press that had none.
"""
from __future__ import annotations

import datetime

import pytest

from assistant.db import CalendarDB, counter_press_amount


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "cal.db"))
    import assistant.db as _db
    monkeypatch.setattr(_db, "_db_instance", None)
    from assistant.api.server import create_app
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_a_press_is_its_own_amount_or_the_price():
    assert counter_press_amount({"delta": 1, "amount": None}, 7.5) == 7.5
    assert counter_press_amount({"delta": 1, "amount": 5.0}, 7.5) == 5.0
    assert counter_press_amount({"delta": -1, "amount": 5.0}, 7.5) == -5.0
    assert counter_press_amount({"delta": -1}, 7.5) == -7.5


def test_the_api_payout_adds_up_each_press(client):
    cid = client.post("/counters", json={"title": "Carpool", "price_per_unit": 7.5}).get_json()["id"]
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    body = client.post(f"/counters/{cid}/press", json={"delta": 1, "amount": 5}).get_json()
    assert body["count"] == 3
    assert body["payout"] == 20.0
    # Cash out banks that figure, not 3 × 7.5.
    client.post(f"/counters/{cid}/cashout", json={})
    payouts = client.get(f"/counters/{cid}/payouts").get_json()["payouts"]
    assert payouts[0]["amount"] == 20.0


def test_an_old_database_gains_the_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE counter_presses (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                     "counter_id INTEGER NOT NULL, delta INTEGER NOT NULL DEFAULT 1, "
                     "label TEXT NOT NULL DEFAULT '', pressed_at TEXT NOT NULL, created_at TEXT NOT NULL)")
    db = CalendarDB(str(path))
    cid = db.create_counter(title="Carpool", price_per_unit=7.5)
    db.create_counter_press(cid, amount=5.0)
    assert db.get_counter_presses(cid)[0]["amount"] == 5.0


def test_a_new_price_leaves_the_payout_so_far_alone(client):
    cid = client.post("/counters", json={"title": "Carpool", "price_per_unit": 7.5}).get_json()["id"]
    client.post(f"/counters/{cid}/press", json={"delta": 1})
    client.post(f"/counters/{cid}/press", json={"delta": 1, "amount": 5})
    before = client.get("/counters").get_json()
    before = next(c for c in (before.get("counters", before) if isinstance(before, dict) else before)
                  if c["id"] == cid)["payout"]
    assert before == 12.5
    client.patch(f"/counters/{cid}", json={"price_per_unit": 10})
    body = client.post(f"/counters/{cid}/press", json={"delta": 1}).get_json()
    assert body["payout"] == 22.5                     # 7.5 + 5 kept, then 10 at the new price
    client.patch(f"/counters/{cid}", json={"price_per_unit": 10})   # the same price again: nothing moves
    client.patch(f"/counters/{cid}", json={"title": "Rides"})       # nor does a new name
    body = client.post(f"/counters/{cid}/press", json={"delta": 1}).get_json()
    assert body["payout"] == 32.5


def test_a_new_price_keeps_a_multi_press_at_its_old_worth(tmp_path):
    db = CalendarDB(str(tmp_path / "c.db"))
    cid = db.create_counter("Sets", price_per_unit=2.0)
    db.create_counter_press(cid, delta=3)
    db.create_counter_press(cid, delta=-1)
    db.update_counter(cid, price_per_unit=4.0)
    worth = [counter_press_amount(p, 4.0) for p in db.get_counter_presses(cid)]
    assert worth == [6.0, -2.0]


def test_each_click_saves_its_worth_and_a_minus_takes_back_the_last(tmp_path):
    """Gil, 2026-12-06: a minus is worth what the click it takes back was."""
    db = CalendarDB(str(tmp_path / "c.db"))
    cid = db.create_counter("Rides", price_per_unit=7.5)
    db.create_counter_press(cid, delta=1)                  # 7.5
    db.update_counter(cid, price_per_unit=10)
    db.create_counter_press(cid, delta=1)                  # 10
    db.create_counter_press(cid, delta=1, amount=5)        # 5, its own
    db.create_counter_press(cid, delta=-1)                 # takes back the 5
    db.create_counter_press(cid, delta=-1)                 # then the 10
    saved = [p["amount"] for p in db.get_counter_presses(cid)]
    assert saved == [7.5, 10.0, 5.0, 5.0, 10.0]           # every click carries its worth
    assert sum(counter_press_amount(p, 10) for p in db.get_counter_presses(cid)) == 7.5
    db.create_counter_press(cid, delta=-2)                 # past every plus: the 7.5, then the price
    assert db.get_counter_presses(cid)[-1]["amount"] == 17.5


def test_a_minus_after_a_cash_out_does_not_take_back_a_paid_click(tmp_path):
    db = CalendarDB(str(tmp_path / "c.db"))
    cid = db.create_counter("Rides", price_per_unit=7.5)
    db.create_counter_press(cid, delta=1, amount=3)
    db.cash_out_counter(cid, datetime.datetime.now().astimezone().isoformat())
    db.create_counter_press(cid, delta=-1)
    assert db.get_counter_presses(cid)[-1]["amount"] == 7.5


def test_a_cycle_of_thousands_of_clicks_adds_up_quickly(tmp_path):
    import time
    db = CalendarDB(str(tmp_path / "c.db"))
    cid = db.create_counter("Many", price_per_unit=1.0)
    with db._conn() as conn:
        conn.executemany("INSERT INTO counter_presses (counter_id, delta, label, pressed_at, created_at, amount) "
                         "VALUES (?, 1, '', ?, ?, 1.0)", [(cid, f"2026-01-01T00:00:{i % 60:02d}",
                                                           "2026-01-01T00:00:00") for i in range(5000)])
    t = time.perf_counter()
    total = sum(counter_press_amount(p, 1.0) for p in db.get_counter_presses(cid))
    assert total == 5000 and time.perf_counter() - t < 0.5
