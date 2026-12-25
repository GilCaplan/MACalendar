"""The iPhone auto-reinstall, seen and set from the apps (TASKS 66; Gil,
2026-12-01: "controls on both Mac and PC, running at the default you decide").

The agent itself is `scripts/macalendar-autoreload.sh`, a launchd job on the
Mac (only a Mac can build the phone app). This module reads its state folder
and drives it through the script's own commands, so the script stays the one
place that decides anything. On a machine that cannot build (the PC) it is
not available; the routes then ask the Mac (`autoreload_routes.py`).

Defaults: on; reinstall when the last good install is 6 days old (the free
profile lasts about 7); check every 60 minutes. A Mac that can build and has
no agent gets one installed at those defaults when its server starts.
"""
from __future__ import annotations

import logging
import os
import pathlib
import platform
import shutil
import subprocess
import time

logger = logging.getLogger(__name__)

ROOT = pathlib.Path(__file__).resolve().parents[2]
REPO_SCRIPT = ROOT / "scripts" / "macalendar-autoreload.sh"
LABEL = "com.macalendar.autoreload"
DEFAULT_DAYS = 6
DEFAULT_INTERVAL = 60
#: What a person may set, and the bounds the routes hold them to.
DAYS_RANGE = (1, 6)            # the profile lasts ~7 days: later is too late
INTERVAL_RANGE = (5, 1440)


def state_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("MACALENDAR_AUTORELOAD_HOME")
                        or (pathlib.Path.home() / ".macalendar-autoreload"))


def _plist() -> pathlib.Path:
    agents = os.environ.get("MACALENDAR_AUTORELOAD_AGENTS") or str(pathlib.Path.home() / "Library" / "LaunchAgents")
    return pathlib.Path(agents) / f"{LABEL}.plist"


def available() -> bool:
    """This machine can build and install the phone app: a Mac with Xcode."""
    return platform.system() == "Darwin" and shutil.which("xcodebuild") is not None and REPO_SCRIPT.exists()


def _script() -> str:
    copy = state_dir() / "macalendar-autoreload.sh"
    return str(copy if copy.exists() else REPO_SCRIPT)


def _run(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    env = {**os.environ, "MACALENDAR_AUTORELOAD_HOME": str(state_dir())}
    return subprocess.run(["/bin/bash", _script(), *args], env=env, capture_output=True,
                          text=True, timeout=timeout)


def _read(name: str) -> str:
    try:
        return (state_dir() / name).read_text().strip()
    except OSError:
        return ""


def _config() -> dict[str, str]:
    """The script's settings file, read as KEY=VALUE lines; never executed here."""
    out = {}
    for line in _read("config").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def _int(v: str, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def status() -> dict:
    cfg = _config()
    days = _int(cfg.get("DAYS", ""), DEFAULT_DAYS)
    last_ok = _int(_read("last_success"), 0) or None
    last_try = _int(_read("last_attempt"), 0) or None
    return {
        "available": available(),
        "installed": _plist().exists(),
        "enabled": not (state_dir() / "paused").exists(),
        "days": days,
        "interval_minutes": _int(cfg.get("INTERVAL_MINUTES", ""), DEFAULT_INTERVAL),
        "phone_chosen": bool(cfg.get("DEVICE_ID")),
        "last_good": last_ok,
        "last_try": last_try,
        "last_result": _read("last_result") or None,
        "next_due": (last_ok + days * 86400) if last_ok else None,
        "running": (state_dir() / "lock").exists(),
    }


def _own_home() -> bool:
    """HOME is this login's own. launchd knows the job by its label alone, so a server
    started with a scratch HOME replaced the real job with a copy (2026-12-26)."""
    import pwd
    return pathlib.Path.home().resolve() == pathlib.Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def _loaded() -> bool:
    """launchd already holds the job, wherever its plist is."""
    return subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], capture_output=True, timeout=20).returncode == 0


def ensure_installed() -> bool:
    """Install the agent at the defaults on a Mac that can build and has none.
    True when it did."""
    if not available() or _plist().exists() or not _own_home() or _loaded():
        return False
    r = _run("install", timeout=120)
    if r.returncode != 0:
        logger.warning("Could not set up the iPhone auto-reinstall: %s", (r.stdout + r.stderr)[-300:])
        return False
    logger.info("Set up the iPhone auto-reinstall (every %d days, checked every %d minutes)",
                DEFAULT_DAYS, DEFAULT_INTERVAL)
    return True


def update(*, enabled: bool | None = None, days: int | None = None,
           interval_minutes: int | None = None) -> dict:
    """Change what a person may change, through the script. ValueError for a
    value outside its range."""
    if days is not None and not DAYS_RANGE[0] <= int(days) <= DAYS_RANGE[1]:
        raise ValueError(f"days is {DAYS_RANGE[0]} to {DAYS_RANGE[1]} (the profile lasts about 7)")
    if interval_minutes is not None and not INTERVAL_RANGE[0] <= int(interval_minutes) <= INTERVAL_RANGE[1]:
        raise ValueError(f"the check interval is {INTERVAL_RANGE[0]} to {INTERVAL_RANGE[1]} minutes")
    if enabled is not None:
        _run("resume" if enabled else "pause")
    if days is not None:
        _run("config", "DAYS", str(int(days)))
    if interval_minutes is not None:
        _run("reschedule", str(int(interval_minutes)))
    return status()


def run_now() -> str:
    """Start a reinstall in the background; what the person is told."""
    st = status()
    if not st["enabled"]:
        return "Automatic reinstalls are switched off; switch them on first."
    if st["running"]:
        return "A reinstall is already running."
    env = {**os.environ, "MACALENDAR_AUTORELOAD_HOME": str(state_dir())}
    subprocess.Popen(["/bin/bash", _script(), "now"], env=env, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(0.2)
    return "Reinstalling the iPhone app now; it takes a few minutes. The phone must be unlocked nearby."
