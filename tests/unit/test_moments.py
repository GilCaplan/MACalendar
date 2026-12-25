"""Stored moments say their zone (data review #14), and the app's clock can be another one."""
import os
import sqlite3
import time

import pytest

from assistant import config
from assistant.db import CalendarDB
from assistant.sync import changelog


@pytest.fixture
def israel(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Jerusalem")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_old_moments_get_their_zone_once_and_nothing_is_sent(tmp_path, israel):
    path = str(tmp_path / "calendar.db")
    db = CalendarDB(path)
    t = db.create_todo("Buy clay")
    timer = db.create_timer("Pottery", 0, "")
    s = db.create_timer_session(timer, start_time="2031-07-02T00:30:00")
    conn = changelog.connect(path)
    changelog.install(conn)
    conn.execute(f"UPDATE {changelog.STATE} SET mute = 1")
    conn.execute("UPDATE todos SET created_at = '2031-07-02T00:30:00.5' WHERE id = ?", (t,))
    conn.execute(f"UPDATE {changelog.STATE} SET mute = 0")
    conn.execute("PRAGMA user_version = 5")
    for _ in range(2):
        CalendarDB(path)
        assert conn.execute("SELECT created_at FROM todos WHERE id = ?", (t,)).fetchone()[0] == "2031-07-01T21:30:00.500000+00:00"
        assert conn.execute("SELECT start_time FROM timer_sessions WHERE id = ?", (s,)).fetchone()[0] == "2031-07-02T00:30:00+03:00"
        assert conn.execute(f"SELECT COUNT(*) FROM {changelog.LOG}").fetchone()[0] == 0
        assert conn.execute(f"SELECT mute FROM {changelog.STATE}").fetchone()[0] == 0
    conn.close()


def test_a_new_row_says_utc(tmp_path):
    db = CalendarDB(str(tmp_path / "calendar.db"))
    i = db.create_event_from_dict({"title": "Pottery", "date": "2031-03-03", "start_time": "09:00", "end_time": "10:00"})
    assert db.get_event(i)["created_at"].endswith("+00:00")
    db.create_todo("Buy clay")
    assert db.find_recent_open_todo("buy  clay", "today", 60)
    with sqlite3.connect(db.path) as c:
        assert not c.execute("SELECT 1 FROM todos WHERE created_at NOT LIKE '%+00:00'").fetchall()


def test_the_chosen_zone_is_the_clock(tmp_path, israel):
    p = tmp_path / "config.yaml"
    p.write_text(open("config.example.yaml").read().replace('timezone: ""', 'timezone: "Pacific/Auckland"'))
    config.load_config(str(p))
    assert os.environ["TZ"] == "Pacific/Auckland" and time.localtime().tm_zone in ("NZDT", "NZST")
