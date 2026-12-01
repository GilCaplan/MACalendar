"""Logs keep at most a week, cleaned daily, and every viewer filters by time
as well as by level (Gil, 2026-12-01). Invented log lines only."""
from __future__ import annotations

import datetime as dt
import logging
import os

import pytest

from assistant.host import logs

NOW = dt.datetime(2026, 12, 1, 12, 0, 0)


def _line(at: dt.datetime, level="INFO", msg="something happened"):
    return f"{at:%Y-%m-%d %H:%M:%S},000  {level:<8}  assistant.api — {msg}"


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(logs, "CONSOLE_DIR", tmp_path)
    (tmp_path / "logs").mkdir()
    return tmp_path


def _age(p, days):
    t = (NOW - dt.timedelta(days=days)).timestamp()
    os.utime(p, (t, t))


def test_the_api_log_rolls_at_midnight_and_keeps_a_week(dirs):
    from logging.handlers import TimedRotatingFileHandler
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        logs.install_file_handler("t.log")
        h = [x for x in root.handlers if x not in before][0]
        assert isinstance(h, TimedRotatingFileHandler)
        assert (h.when, h.backupCount) == ("MIDNIGHT", logs.KEEP_DAYS)
    finally:
        for x in [x for x in root.handlers if x not in before]:
            root.removeHandler(x)
            x.close()


def test_the_daily_clean_up_deletes_old_days_and_trims_unrolled_logs(dirs):
    old_day = dirs / "logs" / "api.log.2026-11-20"
    old_day.write_text(_line(NOW - dt.timedelta(days=11)) + "\n")
    _age(old_day, 11)
    recent_day = dirs / "logs" / "api.log.2026-11-29"
    recent_day.write_text(_line(NOW - dt.timedelta(days=2)) + "\n")
    _age(recent_day, 2)
    console = dirs / "server-api.log"                 # a child's output, never rolled
    console.write_text("\n".join([
        _line(NOW - dt.timedelta(days=20), msg="ancient"),
        "Traceback (most recent call last):",          # goes with the line above
        _line(NOW - dt.timedelta(days=8), msg="last week"),
        _line(NOW - dt.timedelta(days=6), msg="this week"),
        "  a continuation line",
        _line(NOW - dt.timedelta(hours=1), msg="just now")]) + "\n")
    got = logs.prune(now=NOW)
    assert got == {"deleted": ["api.log.2026-11-20"], "trimmed": ["server-api.log"]}
    assert not old_day.exists() and recent_day.exists()
    kept = console.read_text()
    assert "ancient" not in kept and "last week" not in kept and "Traceback" not in kept
    assert "this week" in kept and "a continuation line" in kept and "just now" in kept


def test_a_clean_up_with_nothing_old_changes_nothing(dirs):
    console = dirs / "server-api.log"
    console.write_text(_line(NOW - dt.timedelta(hours=2)) + "\n")
    assert logs.prune(now=NOW) == {"deleted": [], "trimmed": []}


def test_the_time_filter_keeps_lines_since_the_choice_with_their_continuations():
    lines = [_line(NOW - dt.timedelta(hours=3), msg="three hours ago"),
             _line(NOW - dt.timedelta(minutes=30), level="ERROR", msg="half an hour ago"),
             "Traceback (most recent call last):",
             _line(NOW - dt.timedelta(minutes=5), msg="five minutes ago")]
    since = logs.since_time("1h", now=NOW)
    got = logs.filter_lines(lines, "debug", "all", since)
    assert got == lines[1:]
    assert logs.filter_lines(lines, "error", "all", since) == lines[1:3]   # time AND level
    assert logs.filter_lines(lines, "debug", "all", logs.since_time("all")) == lines


def test_an_unknown_time_choice_is_refused():
    with pytest.raises(ValueError):
        logs.since_time("forever")


def test_seven_days_reads_across_the_day_files(dirs):
    a = dirs / "logs" / "api.log.2026-11-28"
    a.write_text(_line(NOW - dt.timedelta(days=3), msg="three days ago") + "\n")
    _age(a, 3)
    b = dirs / "logs" / "api.log.2026-11-20"
    b.write_text(_line(NOW - dt.timedelta(days=11), msg="eleven days ago") + "\n")
    _age(b, 11)
    (dirs / "logs" / "api.log").write_text(_line(NOW - dt.timedelta(hours=1), msg="today") + "\n")
    since = NOW - dt.timedelta(days=7)
    got = logs.filter_lines(logs.tail(since=since), "debug", "all", since)
    assert [ln.split("— ")[1] for ln in got] == ["three days ago", "today"]


def test_the_route_takes_since_and_refuses_anything_else(monkeypatch, dirs):
    from assistant.api.server import create_app
    (dirs / "logs" / "api.log").write_text(
        _line(dt.datetime.now() - dt.timedelta(hours=3), msg="earlier") + "\n"
        + _line(dt.datetime.now() - dt.timedelta(minutes=1), msg="a minute ago") + "\n")
    c = create_app().test_client()
    got = c.get("/servers/logs?level=debug&since=1h").get_json()["lines"]
    assert [ln.split("— ")[1] for ln in got] == ["a minute ago"]
    r = c.get("/servers/logs?since=<x>")
    assert r.status_code == 400 and "<x>" not in r.get_data(as_text=True)
