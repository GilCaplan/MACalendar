"""One door for dates and times (#9), and a create that is one write (#10)."""
from datetime import date

import pytest

from assistant.api import server
from assistant.db.when import NotAWhen, tidy
from assistant.features.idempotency import idempotent_create

EV = {"title": "Pottery", "date": "2031-03-03", "start_time": "9:00", "end_time": "10:30:00"}


@pytest.fixture
def client():
    return server.create_app().test_client()


def test_written_one_way_or_not_at_all():
    assert tidy({"start_time": "9:00", "end_time": "23:59:59", "due_date": "2031-03-03T00:00:00", "title": "9:00"}) == {
        "start_time": "09:00", "end_time": "23:59", "due_date": "2031-03-03", "title": "9:00"}
    assert tidy({"start_time": None, "due_date": ""}) == {"start_time": "", "due_date": ""}
    for bad in ({"start_time": "30:00"}, {"end_time": "9pm"}, {"date": "2031-02-30"}, {"due_date": "tomorrow"}):
        with pytest.raises(NotAWhen):
            tidy(bad)


def test_the_routes_tidy_and_refuse(client):
    made = client.post("/events", json=EV)
    i = made.get_json()["id"]
    try:
        got = server.get_db().get_event(i)
        assert (got["start_time"], got["end_time"]) == ("09:00", "10:30")
        r = client.patch(f"/events/{i}", json={"start_time": "30:00"})
        assert r.status_code == 400 and "30:00" in r.get_json()["error"]
        assert server.get_db().get_event(i)["start_time"] == "09:00"
        assert client.post("/events", json={**EV, "date": "2031-02-30"}).status_code == 400
        assert client.post("/todos", json={"title": "x", "due_date": "soon"}).status_code == 400
    finally:
        server.get_db().delete_event(i)


def test_a_create_that_dies_before_its_token_leaves_no_row(monkeypatch):
    db = server.get_db()
    before = len(db.get_events_between(date.fromisoformat("2031-03-01"), date.fromisoformat("2031-03-31")))
    body = {**EV, "client_token": "dies-once"}
    monkeypatch.setattr(db, "set_client_token", lambda *a: (_ for _ in ()).throw(RuntimeError("the computer went off")))
    with pytest.raises(RuntimeError):
        idempotent_create("events", body, lambda: db.create_event_from_dict(EV), db=db)
    assert len(db.get_events_between(date.fromisoformat("2031-03-01"), date.fromisoformat("2031-03-31"))) == before
    monkeypatch.undo()
    first, again = (idempotent_create("events", body, lambda: db.create_event_from_dict(EV), db=db) for _ in range(2))
    assert first[1] == 201 and again == ({"id": first[0]["id"], "duplicate": True}, 200)
    db.delete_event(first[0]["id"])


def test_the_pass_that_lost_the_race_leaves_no_second_row():
    db = server.get_db()
    body = {**EV, "client_token": "raced"}

    def slow():
        i = db.create_event_from_dict(EV)
        with db._conn() as c:                    # the other pass's row, as this one finds it at the end
            c.execute("INSERT INTO events (title, date, start_time, end_time, created_at, client_token) "
                      "VALUES ('Pottery', '2031-03-03', '09:00', '10:30', '', 'raced')")
        return i
    got = idempotent_create("events", body, slow, db=db)
    assert got[1] == 409 and not [e for e in db.get_events_between(date.fromisoformat("2031-03-03"), date.fromisoformat("2031-03-03")) if e["title"] == "Pottery"]
