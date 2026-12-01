"""The server's log: where it is, the last lines of it, and a terminal on it.

The API writes ``api.log`` itself (``assistant.api.main``), so the log exists
whoever started it — the menu-bar app, the calendar's launcher or a Terminal.
``MACALENDAR_LOGS`` redirects the folder; ``tests/conftest.py`` does.
"""

from __future__ import annotations

import datetime
import logging
import os
import pathlib
import platform
import re
import shlex
import subprocess
from collections import deque

LOG_DIR = pathlib.Path(os.environ.get("MACALENDAR_LOGS")
                       or (pathlib.Path.home() / ".assistant_tools" / "logs"))
API_LOG = "api.log"
HOST_LOG = "host.log"          # the menu-bar app itself (and a helper's gate)


def path(name: str = API_LOG) -> pathlib.Path:
    return LOG_DIR / name


#: How long any server log is kept (Gil, 2026-12-01: "never more than a
#: week's worth of logs"). The API's log rolls over at midnight and keeps this
#: many days; `prune` enforces it daily on every other log file.
KEEP_DAYS = 7


def _files_oldest_first(name: str) -> list[pathlib.Path]:
    """The day files a log rolled into (`api.log.2026-11-30`, oldest first),
    then the live file."""
    live = path(name)
    rolled = sorted((p for p in LOG_DIR.glob(name + ".*") if p.is_file()),
                    key=lambda p: p.stat().st_mtime)
    return rolled + ([live] if live.exists() else [])


def tail(name: str = API_LOG, lines: int = 200, since: datetime.datetime | None = None) -> list[str]:
    """The last ``lines`` lines, or [] when there is no log yet. With `since`,
    the last lines at or after it, read across the day files as far back as
    needed (the live file alone holds only today since the midnight roll)."""
    lines = max(1, min(int(lines), 2000))
    files = _files_oldest_first(name) if since is not None else [path(name)]
    got: deque = deque(maxlen=lines)
    for p in files:
        if since is not None and p != path(name):
            try:
                if datetime.datetime.fromtimestamp(p.stat().st_mtime) < since:
                    continue                    # that whole day is older than asked
            except OSError:
                continue
        try:
            with open(p, errors="replace") as f:
                for ln in f:
                    got.append(ln.rstrip("\n"))
        except OSError:
            continue
    return list(got)


#: The level filter's choices, lowest first; a line passes at or above it.
LEVELS = ("debug", "info", "warning", "error")
#: The request filter: one method, "none" (hide requests), or "all".
REQUEST_FILTERS = ("all", "none", "GET", "POST", "PUT", "PATCH", "DELETE")
#: The time filter (Gil, 2026-12-01: "capture the time axis in addition to
#: info/warning/error"): how far back, as a fixed list. "all" is everything
#: kept, which is at most KEEP_DAYS.
SINCE = {"15m": datetime.timedelta(minutes=15), "1h": datetime.timedelta(hours=1),
         "6h": datetime.timedelta(hours=6), "24h": datetime.timedelta(days=1),
         "7d": datetime.timedelta(days=7), "all": None}


def since_time(choice: str, now: datetime.datetime | None = None) -> datetime.datetime | None:
    """The moment a `since` choice starts at; None for "all". ValueError for
    anything not on the list."""
    if choice not in SINCE:
        raise ValueError("unknown time filter")
    span = SINCE[choice]
    return None if span is None else (now or datetime.datetime.now()) - span
_HEAD = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+\s+(DEBUG|INFO|WARNING|ERROR|CRITICAL)\s+(\S+) — (.*)$")
_RANK = {"DEBUG": 0, "INFO": 1, "WARNING": 2, "ERROR": 3, "CRITICAL": 3}


def _stamp(line: str) -> datetime.datetime | None:
    try:
        return datetime.datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def filter_lines(lines: list[str], level: str = "debug", requests: str = "all",
                 since: datetime.datetime | None = None) -> list[str]:
    """The lines a viewer asked for. `level` keeps that level and above;
    `requests` keeps one HTTP method's lines, hides every request line
    ("none") or keeps them all. A line with no header — a traceback's
    continuation — goes with the line above it. Both choices come from the
    fixed lists above; anything else raises ValueError."""
    if level not in LEVELS or requests not in REQUEST_FILTERS:
        raise ValueError("unknown filter")
    floor = LEVELS.index(level)
    out, keep = [], True
    for ln in lines:
        m = _HEAD.match(ln)
        if m:
            lvl, name, msg = m.groups()
            keep = _RANK[lvl] >= floor
            if keep and since is not None:
                at = _stamp(ln)
                keep = at is None or at >= since
            if keep and name == "assistant.http" and requests != "all":
                keep = requests != "none" and msg.startswith(requests + " ")
        if keep:
            out.append(ln)
    return out


def install_file_handler(name: str = API_LOG) -> None:
    """Also write this process's log to ``LOG_DIR/name``: one file a day,
    rolled at midnight into ``name.YYYY-MM-DD``, KEEP_DAYS of them kept
    (it was 2 MB × 3 by size, which held anything from hours to weeks)."""
    from logging.handlers import TimedRotatingFileHandler
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    h = TimedRotatingFileHandler(path(name), when="midnight", backupCount=KEEP_DAYS,
                                 encoding="utf-8")
    h.setFormatter(logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(name)s — %(message)s"))
    logging.getLogger().addHandler(h)


#: Where the menu-bar app writes its children's console output, and the
#: launcher's own (`host/supervisor.py`, `Launch Calendar.command`).
CONSOLE_DIR = pathlib.Path(os.environ.get("MACALENDAR_CONSOLE_LOGS")
                           or (pathlib.Path.home() / ".assistant_tools"))
_CONSOLE_GLOBS = ("server-*.log", "server-*.log.1", "macalendar-*.log")
_logger = logging.getLogger(__name__)


def _trim_to(p: pathlib.Path, cutoff: datetime.datetime) -> bool:
    """Keep only the lines of `p` at or after `cutoff` (a line with no stamp
    goes with the one above it). In place, so a child appending to it keeps
    writing to the same file. Whether anything was cut."""
    try:
        with open(p, errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return False
    first = None
    for i, ln in enumerate(lines):
        at = _stamp(ln)
        if at is not None and at >= cutoff:
            first = i
            break
    if first is None:
        first = len(lines) if any(_stamp(ln) for ln in lines) else 0
    if first == 0:
        return False
    try:
        with open(p, "r+", encoding="utf-8", errors="replace") as f:
            f.seek(0)
            f.write("".join(lines[first:]))
            f.truncate()
    except OSError:
        return False
    return True


def prune(days: int = KEEP_DAYS, now: datetime.datetime | None = None) -> dict:
    """The daily clean-up: no server log holds more than `days` days. Rolled
    files older than that are deleted; files that are never rolled (a child's
    console output, the launcher's) lose their older lines. Returns what it did."""
    cutoff = (now or datetime.datetime.now()) - datetime.timedelta(days=days)
    deleted, trimmed = [], []
    for folder, globs in ((LOG_DIR, ("*.log.*",)), (CONSOLE_DIR, _CONSOLE_GLOBS)):
        for g in globs:
            for p in folder.glob(g):
                if not p.is_file():
                    continue
                try:
                    old = datetime.datetime.fromtimestamp(p.stat().st_mtime) < cutoff
                except OSError:
                    continue
                if old:
                    try:
                        p.unlink()
                        deleted.append(p.name)
                    except OSError:
                        pass
                elif not g.startswith("*.log.") and _trim_to(p, cutoff):
                    trimmed.append(p.name)
    if deleted or trimmed:
        _logger.info("Logs: kept the last %d days (deleted %d, trimmed %d)", days,
                     len(deleted), len(trimmed))
    return {"deleted": sorted(deleted), "trimmed": sorted(trimmed)}


def start_daily_prune() -> None:
    """Prune now and then once a day, on a daemon thread. Not under the test
    suite's MACALENDAR_NO_WARMUP: a test that wants it calls `prune`."""
    if os.environ.get("MACALENDAR_NO_WARMUP"):
        return
    import threading

    def loop():
        import time
        while True:
            try:
                prune()
            except Exception:                  # a clean-up never takes the server down
                _logger.warning("Log clean-up failed", exc_info=True)
            time.sleep(24 * 3600)
    threading.Thread(target=loop, name="log-prune", daemon=True).start()


def terminal_command(log: pathlib.Path, system: str | None = None) -> list[str]:
    """The command that opens a terminal following ``log`` on this OS."""
    system = system or platform.system()
    if system == "Darwin":
        script = f"tail -n 200 -f {shlex.quote(str(log))}"
        return ["osascript", "-e", 'tell application "Terminal" to activate',
                "-e", f'tell application "Terminal" to do script "{script}"']
    if system == "Windows":
        return ["cmd", "/c", "start", "powershell", "-NoExit", "-Command",
                f"Get-Content -Path '{log}' -Tail 200 -Wait"]
    for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
        if subprocess.run(["which", term], capture_output=True).returncode == 0:
            sep = ["--"] if term == "gnome-terminal" else ["-e"]
            return [term, *sep, "tail", "-n", "200", "-f", str(log)]
    return ["xterm", "-e", "tail", "-n", "200", "-f", str(log)]


def open_terminal(name: str = API_LOG) -> None:
    """Open a real terminal following the log (on the server's own screen)."""
    log = path(name)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.touch(exist_ok=True)
    subprocess.Popen(terminal_command(log))
