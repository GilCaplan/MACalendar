"""Backups (data review #3, #6, #15): a copy that opens, kept for a while, and put
back so that every other device follows."""
import datetime
import hashlib
import json
import sqlite3
import types

import pytest

from assistant.db import SCHEMA_VERSION, CalendarDB
from assistant.host import backup
from assistant.sync import changelog, hub
from assistant.sync.replica import Replica
from assistant.users import paths


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    home = tmp_path / "users" / "u_test"
    home.mkdir(parents=True)
    (home / "settings.json").write_text('{"a": 1}')
    (home / "photos.db").write_text("rebuilt, not copied")
    return home


def _event(db, title):
    return db.create_event_from_dict({"title": title, "date": "2031-03-03", "start_time": "10:00", "end_time": "11:00"})


def test_a_copy_opens_and_puts_things_back(home):
    db = CalendarDB(str(home / "calendar.db"))
    _event(db, "Pottery")
    made = backup.make()
    assert sorted(p.name for p in (made / "u_test").iterdir()) == ["calendar.db", "settings.json"]
    late = _event(db, "Made after the copy")
    kept = backup.restore(made.name, "u_test")
    assert db.get_event(late) is None                      # through a handle opened before
    assert kept in backup.names() and kept.startswith("before-restore-")
    with sqlite3.connect(backup.folder() / kept / "u_test" / "calendar.db") as c:
        assert c.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2


def test_a_file_that_is_damaged_never_replaces_a_good_copy(home):
    CalendarDB(str(home / "calendar.db"))
    good = backup.make()
    (home / "calendar.db").write_bytes(b"not a database at all" * 200)
    with pytest.raises(sqlite3.DatabaseError):
        backup.make()
    assert (good / "u_test" / "calendar.db").exists()


def test_a_week_of_days_four_sundays_and_the_last_few_others_are_kept(home):
    day = datetime.date(2026, 12, 24)
    for i in range(60):
        (backup.folder() / (day - datetime.timedelta(days=i)).isoformat()).mkdir(parents=True)
    for i in range(5):
        (backup.folder() / f"before-{i}").mkdir()
    backup.prune()
    dated = sorted(n for n in backup.names() if n[:2] == "20")
    assert dated == ["2026-11-29", "2026-12-06", "2026-12-13", *[f"2026-12-{d}" for d in range(18, 25)]]
    assert len(backup.names()) == len(dated) + backup.EXTRA


def test_once_a_day_and_the_mac_gets_it(home):
    CalendarDB(str(home / "calendar.db"))
    sent = []
    cfg = types.SimpleNamespace(mac_host="m@mac", mac_key="~/k")
    run = lambda cmd, **k: sent.append(cmd) or types.SimpleNamespace(returncode=0)  # noqa: E731
    assert "sent to the Mac" in backup.daily(cfg, run) and backup.daily(cfg, run) == "" and len(sent) == 1


def test_after_a_restore_the_other_device_takes_the_calendar_whole(home, tmp_path):
    """Its cursor is ahead of the restored file, so it would have missed whatever came next."""
    db = CalendarDB(str(home / "calendar.db"))
    other = CalendarDB(str(tmp_path / "other.db"))

    def transport(method, path, body):
        from urllib.parse import parse_qs, urlsplit
        q = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
        conn = changelog.connect(db.path)
        since = int(q["since"]) if "since" in q else None
        out = json.loads(json.dumps(hub.pull(conn, since, "other", int(q.get("mark", 0)))))
        conn.close()
        return out
    rep = Replica(other.path, "other", transport)
    first = _event(db, "Pottery")
    rep.pull()
    made = backup.make()
    late = [_event(db, f"Late {i}") for i in range(5)]
    rep.pull()
    assert other.get_event(late[0])
    backup.restore(made.name, "u_test")
    after = _event(db, "Made after the restore")
    rep.pull()
    assert other.get_event(first) and other.get_event(after)["title"] == "Made after the restore"
    assert other.get_event(late[4]) is None


def test_a_changed_layout_raises_the_schema_number(tmp_path):
    """The number says 'this file was written by newer code'; it stood still for a month of new columns.
    Red: raise SCHEMA_VERSION, say what changed beside it, then write the new pair here."""
    db = CalendarDB(str(tmp_path / "calendar.db"))
    with db._conn() as c:
        shape = sorted((t, r[1]) for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                       if not t.startswith("sqlite_") for r in c.execute(f"PRAGMA table_info({t})"))
    assert (SCHEMA_VERSION, hashlib.sha1(repr([tuple(x) for x in shape]).encode()).hexdigest()[:10]) == (7, "b67fde65f3")


def test_a_column_that_could_not_be_added_is_an_error_in_the_log(caplog):
    from assistant.db.base import _column_failed
    _column_failed(sqlite3.OperationalError("duplicate column name: x"), "x")
    assert not caplog.records
    _column_failed(sqlite3.OperationalError("disk is full"), "x")
    assert caplog.records[0].levelname == "ERROR"


def test_the_real_folder_is_only_reached_through_the_users_root(home):
    assert str(backup.folder()).startswith(paths.root())
