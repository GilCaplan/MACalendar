"""One plain-English line per HTTP request, in place of werkzeug's (TASKS 76).

werkzeug's access line — `127.0.0.1 - - [28/Nov/2026 22:00:28] "GET /devices
HTTP/1.1" 200 -` — read as a foreign language in the log (Gil, 2026-11-28),
and it logged the menu-bar app's five-second `GET /devices` poll at INFO, so
the log was mostly that one line. This logger says what happened in words,
with the request's key values as fields, at a level that matches it:

    GET /devices answered 200 in 3 ms (from 127.0.0.1)

* 5xx is ERROR, 4xx is WARNING, everything else INFO;
* a read that worked is DEBUG, so it is out of the log at the default level
  and back with `--log-level debug`: an open window refreshes its tabs all day,
  and on 2026-12-21 that was 95 of every 100 lines. A read slower than SLOW_MS
  stays at INFO, as does everything that changes something;
* the path is the route only — never the query string — with any character
  that could start a new log line escaped (log injection, TASKS 64).

The method is from a fixed set, so the log viewer can filter on it
(`host/logs.filter_lines`).
"""
from __future__ import annotations

import logging
import re
import time

from flask import g, request

logger = logging.getLogger("assistant.http")

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
#: GETs the apps repeat on a timer: the menu bar's device count, the log
#: viewer, the Servers panel, connected calendars, the tab switches, health,
#: and the two "anything changed?" checks: a replica's pull every few seconds
#: and the phone's /changes every two (2026-12-01: 1,161 pull lines in one idle
#: hour were 35% of the PC's log), plus the phone's backup-readiness check.
POLLED = frozenset({"/devices", "/health", "/servers", "/servers/logs", "/servers/found",
                    "/calendar_sync/status", "/features", "/sync/pull", "/changes",
                    "/sync/status"})
_UNSAFE = re.compile(r"[\x00-\x1f\x7f]")
MAX_PATH = 200
#: a read slower than this is worth a line
SLOW_MS = 1000
#: asks with a POST, but only reads: an open tab filling one of its blocks
_READS = re.compile(r"/tabs/[^/]+/blocks/[^/]+/query")


def safe_path(path: str) -> str:
    """The path as it may appear in a log line: control characters shown as
    \\xNN (so a newline in a URL cannot forge a second line), at most MAX_PATH."""
    shown = _UNSAFE.sub(lambda m: f"\\x{ord(m.group()):02x}", path or "/")
    return shown if len(shown) <= MAX_PATH else shown[:MAX_PATH] + "…"


def level_for(method: str, path: str, status: int, ms: float = 0) -> int:
    if status >= 500:
        return logging.ERROR
    if status >= 400:
        return logging.WARNING
    if method == "GET" and path in POLLED:             # may be held open on purpose (/changes?wait=)
        return logging.DEBUG
    if (method == "GET" or _READS.fullmatch(path)) and ms < SLOW_MS:
        return logging.DEBUG
    return logging.INFO


def line(method: str, path: str, status: int, ms: float, client: str) -> str:
    verb = method if method in METHODS else "OTHER"
    return f"{verb} {safe_path(path)} answered {status} in {ms:.0f} ms (from {safe_path(client)})"


def register(app) -> None:
    # werkzeug still logs its own errors (a bad request line, a crash in the
    # server itself); only its per-request INFO line is replaced.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    @app.before_request
    def _stamp_start():
        g._access_t0 = time.perf_counter()

    @app.after_request
    def _log_request(response):
        t0 = getattr(g, "_access_t0", None)
        ms = (time.perf_counter() - t0) * 1000 if t0 is not None else 0.0
        method = request.method.upper()
        logger.log(level_for(method, request.path, response.status_code, ms),
                   line(method, request.path, response.status_code, ms,
                        request.remote_addr or "?"))
        return response
