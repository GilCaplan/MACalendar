"""An item's versions, and two computers changing the same one (data review #4)."""
import pytest

from assistant.db import versions
from assistant.sync import changelog as cl
from tests.unit.test_sync_steady import Pair, _event, _sql


@pytest.fixture
def pair(tmp_path):
    p = Pair(tmp_path)
    p.id = _event(p.hub, "Pottery")
    p.rep.pull()
    return p


def _said(db, i, table="events"):
    return [(v["by"], v["clash"], v["said"]) for v in db.versions(table, i)]


def test_each_change_keeps_the_one_before_and_going_back_is_a_change_too(pair):
    db, i = pair.hub, pair.id
    db.update_event(i, start_time="12:00", end_time="13:00")
    db.update_event(i, location="Room 2")
    db.update_event(i, location="Room 2")                                   # nothing changed: no version
    assert _said(db, i) == [("", 0, ["Location: nothing → Room 2"]),
                            ("", 0, ["Start: 10:00 → 12:00", "End: 11:00 → 13:00"])]
    assert db.go_back("events", i, db.versions("events", i)[-1]["id"])
    got = db.get_event(i)
    assert (got["start_time"], got["end_time"], got["location"]) == ("10:00", "11:00", "")
    assert len(db.versions("events", i)) == 3
    assert not db.go_back("events", i, 999) and not db.go_back("todos", i, 1)


def test_a_deleted_one_comes_back_and_a_to_do_keeps_its_tags(pair):
    db = pair.hub
    db.delete_event(pair.id)
    (gone,) = db.versions("events", pair.id)
    assert gone["gone"] and db.go_back("events", pair.id, gone["id"]) and db.get_event(pair.id)["title"] == "Pottery"
    t = db.create_todo("Buy clay", tags=["errands"])
    db.update_todo(t, tags=["home"], notes="red")
    assert "Tags: errands → home" in db.versions("todos", t)[0]["said"]
    db.go_back("todos", t, db.versions("todos", t)[0]["id"])
    assert (db.get_todo(t)["tags"], db.get_todo(t)["notes"]) == (["errands"], "")


def test_two_computers_changing_different_things_both_count(pair):
    pair.hub.update_event(pair.id, location="Room 2")
    pair.mac.update_event(pair.id, description="bring clay")
    pair.mac.update_event(pair.id, description="bring red clay")
    pair.rep.sync()
    for db in (pair.hub, pair.mac):
        got = db.get_event(pair.id)
        assert (got["location"], got["description"]) == ("Room 2", "bring red clay")
        assert _said(db, pair.id)[0] == ("mac", 0, ["Description: nothing → bring red clay"])
        assert db.clashes() == []
    assert pair.rep.pending() == 0


def test_the_same_thing_changed_on_both_is_a_clash_until_somebody_settles_it(pair):
    pair.hub.update_event(pair.id, location="Room 2")
    pair.mac.update_event(pair.id, location="Room 3")
    pair.rep.sync()
    for db in (pair.hub, pair.mac):
        assert db.get_event(pair.id)["location"] == "Room 3"
        (c,) = db.clashes()
        assert (c["tbl"], c["rid"], c["title"], c["by"]) == ("events", pair.id, "Pottery", "mac")
    pair.mac.go_back("events", pair.id, c["id"])                                               # the other one was right; said on the Mac
    pair.rep.sync()
    for db in (pair.hub, pair.mac):
        assert db.get_event(pair.id)["location"] == "Room 2" and db.clashes() == []
    pair.hub.update_event(pair.id, location="Room 4")
    pair.mac.update_event(pair.id, location="Room 5")
    pair.rep.sync()
    pair.hub.keep_version("events", pair.id)
    pair.rep.sync()
    assert pair.hub.clashes() == pair.mac.clashes() == [] and pair.mac.get_event(pair.id)["location"] == "Room 5"


def test_a_computer_on_the_older_code_still_gets_its_whole_row_in(pair):
    conn = cl.connect(pair.hub.path)
    from assistant.sync import hub
    row = dict(cl.row(conn, "events", "id", pair.id), location="Room 9")
    hub.apply_push(conn, "old", [{"t": "events", "id": pair.id, "row": row, "new": False}])
    conn.close()
    assert pair.hub.get_event(pair.id)["location"] == "Room 9"


def test_what_a_computer_has_not_sent_is_never_tidied_away(pair):
    from assistant.sync import hub
    pair.mac.update_event(pair.id, location="Room 3")
    _sql(pair.mac, f"UPDATE {cl.LOG} SET at = '2020-01-01T00:00:00.000Z'")
    conn = cl.connect(pair.mac.path)
    assert hub.trim(conn) == 0 and pair.rep.pending() == 1
    conn.close()


def test_only_the_last_ones_are_kept(pair):
    for n in range(versions.KEEP_EACH + 5):
        pair.hub.update_event(pair.id, location=f"Room {n}")
    conn = cl.connect(pair.hub.path)
    versions.trim(conn)
    conn.close()
    assert len(pair.hub.versions("events", pair.id)) == versions.KEEP_EACH


def test_the_phone_and_the_window_ask_the_same_way():
    from assistant.api import server
    client, db = server.create_app().test_client(), server.get_db()
    i = _event(db, "Pottery")
    db.update_event(i, location="Room 2")
    (v,) = client.get(f"/versions/events/{i}").get_json()["versions"]
    assert v["said"] == ["Location: nothing → Room 2"]
    assert client.post(f"/versions/events/{i}/back", json={"version": v["id"]}).status_code == 200
    assert db.get_event(i)["location"] == ""
    assert client.post(f"/versions/events/{i}/back", json={"version": 0}).status_code == 404
    assert client.post(f"/versions/events/{i}/keep").status_code == 200
    assert client.get("/versions/clashes").get_json() == {"clashes": []}
    assert client.get("/versions/users/1").status_code == 404
    db.delete_event(i)
