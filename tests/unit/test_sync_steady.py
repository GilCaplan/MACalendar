"""Sync that one bad row, a lost reply or a newer column does not spoil (data review #1 #5 #7 #8)."""
import json
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pytest

from assistant.db import CalendarDB
from assistant.sync import changelog as cl
from assistant.sync import hub
from assistant.sync.replica import Replica, in_words


class Pair:
    def __init__(self, tmp_path):
        self.hub, self.mac = CalendarDB(str(tmp_path / "hub.db")), CalendarDB(str(tmp_path / "mac.db"))
        self.lose_reply = False
        self.rep = Replica(self.mac.path, "mac", self.call)
        self.rep.pull()

    def call(self, method, path, body):
        conn = cl.connect(self.hub.path)
        try:
            if method == "POST":
                out = hub.apply_push(conn, body["replica"], json.loads(json.dumps(body["changes"])))
                if self.lose_reply:
                    raise ConnectionError("the reply was lost")
            else:
                q = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
                out = hub.pull(conn, int(q["since"]) if "since" in q else None, "mac", int(q.get("mark", 0)))
            return json.loads(json.dumps(out))
        finally:
            conn.close()


@pytest.fixture
def pair(tmp_path):
    return Pair(tmp_path)


def _event(db, title, day="2031-03-03"):
    return db.create_event_from_dict({"title": title, "date": day, "start_time": "10:00", "end_time": "11:00"})


def _sql(db, q, *a):
    with sqlite3.connect(db.path) as c:
        return c.execute(q, a).fetchall()


def test_one_row_that_cannot_come_in_does_not_stop_the_others(pair):
    bad, good = _event(pair.hub, "Bad"), _event(pair.hub, "Good")
    _sql(pair.mac, "CREATE TRIGGER no BEFORE INSERT ON events WHEN NEW.title = 'Bad' BEGIN SELECT RAISE(ABORT, 'not here'); END")
    pair.rep.pull()
    assert pair.mac.get_event(good) and not pair.mac.get_event(bad)
    assert [(a["t"], a["id"], a["way"], a["why"]) for a in pair.rep.aside()] == [("events", bad, "down", "not here")]
    _sql(pair.mac, "DROP TRIGGER no")
    pair.hub.update_event(bad, location="Room 2")
    pair.rep.pull()
    assert pair.mac.get_event(bad) and pair.rep.aside() == []


def test_the_same_event_made_a_to_do_on_both_sides_is_one_to_do(pair):
    ev = _event(pair.hub, "Dentist")
    pair.rep.pull()
    first = pair.hub.create_todo("Dentist", "today")
    second = pair.mac.create_todo("Dentist", "today")
    for db, t in ((pair.hub, first), (pair.mac, second)):
        _sql(db, "UPDATE todos SET linked_event_id = ? WHERE id = ?", ev, t)
    pair.hub.create_todo("Another", "today")
    pair.rep.push()
    pair.rep.pull()
    for db in (pair.hub, pair.mac):
        assert _sql(db, "SELECT COUNT(*) FROM todos WHERE linked_event_id = ?", ev) == [(1,)]
    assert _sql(pair.mac, "SELECT COUNT(*) FROM todos WHERE title = 'Another'") == [(1,)]


def test_a_push_sent_twice_makes_one_row_even_when_its_number_was_taken(pair):
    mine = _event(pair.mac, "Mine")
    assert _event(pair.hub, "Theirs") == mine                   # both took the same number
    pair.lose_reply = True
    with pytest.raises(ConnectionError):
        pair.rep.push()
    pair.lose_reply = False
    pair.rep.push()
    pair.rep.pull()
    for db in (pair.hub, pair.mac):
        assert sorted(t for (t,) in _sql(db, "SELECT title FROM events")) == ["Mine", "Theirs"]


@pytest.mark.parametrize("late", ["hub", "mac"])
def test_a_column_one_side_did_not_have_is_read_again_once_it_does(pair, late):
    """The Mac missed the PC's new switch on an event: it had taken the change while
    still on the older code, and was never told of it again (seen 2026-12-24)."""
    ev = _event(pair.hub, "Class")
    pair.rep.pull()
    early, slow = (pair.mac, pair.hub) if late == "hub" else (pair.hub, pair.mac)
    _sql(early, "ALTER TABLE events ADD COLUMN extra TEXT NOT NULL DEFAULT ''")
    if early is pair.hub:
        _sql(pair.hub, "UPDATE events SET extra = 'kept' WHERE id = ?", ev)
    pair.rep.pull()
    _sql(slow, "ALTER TABLE events ADD COLUMN extra TEXT NOT NULL DEFAULT ''")
    if slow is pair.hub:                                         # its upgrade fills the column, with no change logged
        _sql(pair.hub, "UPDATE _sync_state SET mute = 1")
        _sql(pair.hub, "UPDATE events SET extra = 'kept' WHERE id = ?", ev)
        _sql(pair.hub, "UPDATE _sync_state SET mute = 0")
    pair.rep.pull()
    assert _sql(pair.mac, "SELECT extra FROM events WHERE id = ?", ev) == [("kept",)]
    asked = []
    call = pair.rep.transport
    pair.rep.transport = lambda m, p, b: asked.append(p) or call(m, p, b)
    pair.rep.pull()
    assert len(asked) == 1 and "since=" in asked[0]              # and then back to changes only


def test_what_the_hub_refuses_is_kept_here_and_said(pair):
    _event(pair.mac, "Refused")
    _sql(pair.hub, "CREATE TRIGGER no BEFORE INSERT ON events WHEN NEW.title = 'Refused' BEGIN SELECT RAISE(ABORT, 'no room'); END")
    pair.rep.push()
    (a,) = pair.rep.aside()
    assert (a["way"], a["title"], a["why"]) == ("up", "Refused", "no room")
    _sql(pair.mac, "UPDATE _sync_state SET layout = ''")          # everything read again: still not thrown away
    pair.rep.pull()
    assert _sql(pair.mac, "SELECT COUNT(*) FROM events WHERE title = 'Refused'") == [(1,)]
    said = in_words({"ok": True, "pending": 0, "aside": pair.rep.aside()})
    assert said == "In step with the main computer. Couldn't sync 1: Refused (no room)."
