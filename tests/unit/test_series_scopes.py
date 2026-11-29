"""A series edit or delete picks its own range (DEVQA Q98): the whole series,
just this occurrence, this one back to a date X, or forward to a date Y."""
from __future__ import annotations

import pytest

from assistant.api import server


@pytest.fixture
def client():
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture
def series(client):
    """A weekly series, five Mondays: 2026-01-05 .. 2026-02-02."""
    db = server.get_db()
    first = db.create_event_from_dict({
        "title": "Standup", "date": "2026-01-05", "start_time": "09:00", "end_time": "09:30",
        "recurrence": "weekly", "recurrence_end": "2026-02-02"})
    rows = db.get_series_events(first)
    assert [r["date"] for r in rows] == ["2026-01-05", "2026-01-12", "2026-01-19",
                                         "2026-01-26", "2026-02-02"]
    return db, {r["date"]: r["id"] for r in rows}


def _titles(db, any_id):
    ev = db.get_event(any_id)
    sid = ev.get("series_id") or any_id
    return {r["date"]: r["title"] for r in db.get_series_events(sid)}


def test_rename_just_this_occurrence(client, series):
    db, ids = series
    r = client.patch(f"/events/{ids['2026-01-19']}/series", json={"scope": "this", "title": "Retro"})
    assert r.status_code == 200
    t = _titles(db, ids["2026-01-05"])
    assert t["2026-01-19"] == "Retro" and list(t.values()).count("Standup") == 4


def test_rename_this_and_back_to_a_date(client, series):
    db, ids = series
    r = client.patch(f"/events/{ids['2026-01-26']}/series",
                     json={"scope": "range", "from": "2026-01-12", "to": "2026-01-26", "title": "Sync"})
    assert r.status_code == 200
    t = _titles(db, ids["2026-01-05"])
    assert [t[d] for d in sorted(t)] == ["Standup", "Sync", "Sync", "Sync", "Standup"]


def test_rename_this_and_forward_to_a_date(client, series):
    db, ids = series
    client.patch(f"/events/{ids['2026-01-12']}/series",
                 json={"scope": "range", "from": "2026-01-12", "to": "2026-01-19",
                       "start_time": "10:00", "end_time": "10:30"})
    rows = {r["date"]: r["start_time"] for r in db.get_series_events(ids["2026-01-05"])}
    assert [rows[d] for d in sorted(rows)] == ["09:00", "10:00", "10:00", "09:00", "09:00"]


def test_the_whole_series_still_works_as_before(client, series):
    db, ids = series
    client.patch(f"/events/{ids['2026-01-19']}/series", json={"title": "Daily"})
    assert set(_titles(db, ids["2026-01-05"]).values()) == {"Daily"}


def test_part_of_a_series_cannot_change_its_shape(client, series):
    db, ids = series
    r = client.patch(f"/events/{ids['2026-01-19']}/series",
                     json={"scope": "this", "recurrence": "daily"})
    assert r.status_code == 400
    assert len(db.get_series_events(ids["2026-01-05"])) == 5


@pytest.mark.parametrize("body", [
    {"scope": "sometimes", "title": "x"},
    {"scope": "range", "from": "<script>", "title": "x"},
    {"scope": "range", "from": "2026-02-01", "to": "2026-01-01", "title": "x"},
])
def test_bad_scopes_are_refused_without_echo(client, series, body):
    _db, ids = series
    r = client.patch(f"/events/{ids['2026-01-19']}/series", json=body)
    assert r.status_code == 400 and "<script>" not in r.get_data(as_text=True)


def test_delete_just_this_occurrence(client, series):
    db, ids = series
    r = client.delete(f"/events/{ids['2026-01-19']}/series?scope=this")
    assert r.get_json()["deleted"] == 1
    assert sorted(_titles(db, ids["2026-01-05"])) == ["2026-01-05", "2026-01-12",
                                                      "2026-01-26", "2026-02-02"]


def test_delete_this_and_previous_keeps_the_rest_one_series(client, series):
    """The old bug (TASKS 71): there was no "this and previous". Deleting the
    root occurrence must leave the survivors linked as one series."""
    db, ids = series
    r = client.delete(f"/events/{ids['2026-01-19']}/series?scope=range&to=2026-01-19")
    assert r.get_json()["deleted"] == 3
    rest = db.get_series_events(db.get_event(ids["2026-01-26"]).get("series_id") or ids["2026-01-26"])
    assert [x["date"] for x in rest] == ["2026-01-26", "2026-02-02"]


def test_delete_a_middle_range(client, series):
    db, ids = series
    r = client.delete(f"/events/{ids['2026-01-12']}/series?scope=range&from=2026-01-12&to=2026-01-26")
    assert r.get_json()["deleted"] == 3
    assert sorted(_titles(db, ids["2026-01-05"])) == ["2026-01-05", "2026-02-02"]


def test_future_and_all_still_work(client, series):
    db, ids = series
    assert client.delete(f"/events/{ids['2026-01-26']}/series?scope=future").get_json()["deleted"] == 2
    assert client.delete(f"/events/{ids['2026-01-05']}/series").get_json()["deleted"] == 3


def test_an_unknown_delete_scope_is_refused(client, series):
    _db, ids = series
    assert client.delete(f"/events/{ids['2026-01-05']}/series?scope=everything").status_code == 400
