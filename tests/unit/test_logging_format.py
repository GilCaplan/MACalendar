"""The server log is English, one line per request, filterable (TASKS 76).

werkzeug's access line (`127.0.0.1 - - [28/Nov/2026 22:00:28] "GET /devices
HTTP/1.1" 200 -`) read as a foreign language, and the five-second device poll
filled the log with it at INFO.
"""
from __future__ import annotations

import logging

import pytest

from assistant.api import access_log
from assistant.host import logs

_LOG = [
    "2026-11-28 22:00:28,731  DEBUG     assistant.http — GET /devices answered 200 in 3 ms (from 127.0.0.1)",
    "2026-11-28 22:00:29,001  INFO      assistant.http — POST /voice/text answered 200 in 812 ms (from 127.0.0.1)",
    "2026-11-28 22:00:30,002  INFO      assistant.api.server — Text command: add lunch",
    "2026-11-28 22:00:31,003  WARNING   assistant.http — GET /events answered 400 in 2 ms (from 100.64.0.2)",
    "2026-11-28 22:00:32,004  ERROR     assistant.engine — the commit failed",
    "Traceback (most recent call last):",
    '  File "x.py", line 1, in <module>',
    "2026-11-28 22:00:33,005  INFO      assistant.http — DELETE /events/4 answered 200 in 9 ms (from 127.0.0.1)",
]


@pytest.mark.parametrize("method, path, status, level", [
    ("GET", "/devices", 200, logging.DEBUG),        # a poll
    ("GET", "/events", 200, logging.DEBUG),         # a read that worked
    ("POST", "/tabs/ask/blocks/chat/query", 200, logging.DEBUG),
    ("POST", "/devices", 200, logging.INFO),        # only GET polls are quiet
    ("GET", "/devices", 401, logging.WARNING),
    ("POST", "/voice/text", 500, logging.ERROR),
])
def test_the_level_matches_what_happened(method, path, status, level):
    assert access_log.level_for(method, path, status) == level


def test_a_request_line_is_plain_english():
    assert access_log.line("GET", "/devices", 200, 3.2, "127.0.0.1") == \
        "GET /devices answered 200 in 3 ms (from 127.0.0.1)"
    assert access_log.line("PROPFIND", "/x", 405, 1, "h").startswith("OTHER /x answered 405")


def test_a_path_cannot_forge_a_second_log_line():
    shown = access_log.safe_path("/events\r\n2026-11-28 00:00:00,000  ERROR  x — forged")
    assert "\n" not in shown and "\r" not in shown and "\\x0d\\x0a" in shown
    assert len(access_log.safe_path("/" + "a" * 500)) == access_log.MAX_PATH + 1


def test_the_app_logs_requests_itself_and_silences_werkzeugs_line(caplog):
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=True)
    assert logging.getLogger("werkzeug").level == logging.WARNING
    with caplog.at_level(logging.DEBUG, logger="assistant.http"):
        app.test_client().get("/health?secret=do-not-log")
    got = [r for r in caplog.records if r.name == "assistant.http"]
    assert got and got[-1].getMessage().startswith("GET /health answered 200 in ")
    assert got[-1].levelno == logging.DEBUG
    assert "do-not-log" not in got[-1].getMessage()   # the route only, never the query


@pytest.mark.parametrize("level, requests, want", [
    ("debug", "all", 8),
    ("info", "all", 7),                      # the polled GET is gone
    ("warning", "all", 4),                   # the 400, the error and its traceback
    ("error", "all", 3),
    ("debug", "none", 4),                    # no request lines; the rest stays
    ("debug", "GET", 6),                     # its two GETs and the 4 other lines
    ("debug", "DELETE", 5),
])
def test_the_viewer_filters_by_level_and_method(level, requests, want):
    got = logs.filter_lines(_LOG, level, requests)
    assert len(got) == want
    if requests == "none":
        assert not any("assistant.http" in g for g in got)
    if level == "error":
        assert got[1].startswith("Traceback")          # the traceback stays with its line


def test_an_unknown_filter_is_refused():
    with pytest.raises(ValueError):
        logs.filter_lines(_LOG, "loud", "all")
    with pytest.raises(ValueError):
        logs.filter_lines(_LOG, "info", "GET; rm -rf /")


@pytest.fixture
def client():
    from assistant.api import server
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def test_the_log_route_filters_and_refuses_unknown_values(client):
    logs.LOG_DIR.mkdir(parents=True, exist_ok=True)
    logs.path().write_text("\n".join(_LOG) + "\n")
    got = client.get("/servers/logs?lines=300&level=warning&requests=all").get_json()["lines"]
    assert len(got) == 4
    got = client.get("/servers/logs?lines=300&level=debug&requests=POST").get_json()["lines"]
    assert [g for g in got if "assistant.http" in g] == [_LOG[1]]
    bad = client.get("/servers/logs?level=<script>")
    assert bad.status_code == 400 and "<script>" not in bad.get_data(as_text=True)
    assert client.get("/servers/logs?requests=TRACE").status_code == 400
