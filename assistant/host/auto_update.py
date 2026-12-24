"""Each device updates itself when ITS checks pass — run from the PC, which
controls them all (Gil, 2026-12-19).

    python -m assistant.host.auto_update status          # what each device runs, and why
    python -m assistant.host.auto_update tick            # one round (what the timer runs)
    python -m assistant.host.auto_update pause iphone    # pc | mac | iphone | all
    python -m assistant.host.auto_update resume all
    python -m assistant.host.auto_update adopt mac       # it is already on main: record that
    python -m assistant.host.auto_update install         # the timer: every 15 minutes
    python -m assistant.host.auto_update uninstall

One codebase; what differs is WHEN each device moves to it. Every round reads
main's newest commit and, per device, its own CI checks on that commit
(ci_gate.py: the iPhone needs checks + core + phone, the Mac adds the desktop
UI and the macOS tests, the PC the desktop UI). Green and newer than what the
device runs: that device is updated by update_all's own step — the PC here,
the Mac over SSH, the iPhone built by the Mac — and the others are left alone.
A red Mac check does not hold the phone back.

Fails CLOSED: checks that cannot be read, still running or red mean wait.
A device that cannot be reached (the Mac asleep, the phone away) is tried
again next round without counting as a failure; a commit that FAILED three
times is not tried again until main moves. The PC waits while it is being
used (a command in the last IDLE_MINUTES), because its update restarts the
brain. Each outcome is a notification once, not every round.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import pathlib
import subprocess
import sys
import time

from assistant.host import backup, ci_gate
from assistant.host import update_all as ua

DEVICES = ("pc", "mac", "iphone")
LABEL = {"pc": "PC", "mac": "Mac", "iphone": "iPhone"}
MAX_TRIES = 3
IDLE_MINUTES = 10
INTERVAL_MINUTES = 15
UNIT = "macalendar-auto-update"


def state_path() -> pathlib.Path:
    env = os.environ.get("MACALENDAR_AUTO_UPDATE")
    return pathlib.Path(env) if env else ua.log_path().parent / "auto_update.json"


def load() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    state = {d: {"paused": False, "installed": "", "tried": "", "tries": 0, "said": "",
                 "result": "", "at": "", **(data.get(d) or {})} for d in DEVICES}
    if not state["pc"]["installed"]:
        state["pc"]["installed"] = _this_checkout()   # the PC IS this checkout
    return state


def _this_checkout() -> str:
    """HEAD of the checkout the PC runs, when it is on the devices' branch; else ""."""
    try:
        git = ["git", "-C", str(ua.REPO)]
        branch = subprocess.run(git + ["rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
        if branch != ua.branch_of():
            return ""
        return subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def save(state: dict) -> None:
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    tmp.replace(p)


#: Settings ▸ Server asks for the newest commit each time it is opened, and
#: GitHub takes 1-2 s to say: an answer this fresh is good enough to show.
HEAD_FRESH_S = 60.0
_heads: dict[str, tuple[float, str]] = {}


def main_head(branch: str | None = None, *, fresh: float = 0.0) -> str:
    """The devices' branch's newest commit on GitHub (main, or dev while
    testing: `update.branch`), or "" when it cannot be read. `fresh`: an
    answer read in the last that-many seconds is used again (the page;
    a round deciding what to install always asks)."""
    branch = branch or ua.branch_of()
    at, sha = _heads.get(branch, (0.0, ""))
    if fresh and sha and time.monotonic() - at < fresh:
        return sha
    sha = _read_head(branch)
    if sha:
        _heads[branch] = (time.monotonic(), sha)
    return sha


def _read_head(branch: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(ua.REPO), "ls-remote", "origin", f"refs/heads/{branch}"],
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.split()[0] if out.returncode == 0 and out.stdout.strip() else ""


def pc_busy(minutes: int = IDLE_MINUTES) -> bool:
    """A command reached the brain recently: updating now would restart it
    under someone. The trace bus is appended to on every command."""
    bus = os.environ.get("MACALENDAR_TRACE_BUS") or os.path.expanduser("~/.assistant_tools/trace_bus.jsonl")
    try:
        return time.time() - os.path.getmtime(bus) < minutes * 60
    except OSError:
        return False


def _run_step(device: str, head: str, cfg) -> tuple[str, str]:
    """(status, note) of update_all's own step for one device."""
    r = ua.Run(dry=False)
    if device == "pc":
        ua.update_pc(r, target=head, branch=ua.branch_of(cfg))
    elif device == "mac":
        ua.update_mac(cfg, r)
    else:
        ua.update_iphone(cfg, r)
    if not r.results:
        return ua.FAILED, "the step said nothing"
    _, status, note = r.results[-1]
    return status, note


def _say_once(s: dict, head: str, now: str, result: str, notify, title: str, body: str) -> None:
    """Record the result; notify only the first time this commit gets it."""
    s["result"], s["at"] = result, now
    if s["said"] != f"{head}:{result}":
        s["said"] = f"{head}:{result}"
        notify(title, body)


def tick(state: dict, head: str, *, gate=ci_gate.gate, step=None, busy=pc_busy,
         notify=ua.notify, cfg=None, saved=lambda state: None,
         paused_now=None) -> dict:
    """One round over every device. Returns the new state (also what
    `status` prints). `paused_now(device)` is read before each device, so a
    pause made in Settings during a long round counts at once. `saved` is called after each device, so a long phone
    build that dies does not lose the PC's result. `gate`, `step`, `busy` and
    `notify` are seams for tests."""
    if not head:
        return state
    if step is None:
        if cfg is None:
            from assistant.config import load_config
            cfg = load_config().update
        step = lambda device, sha: _run_step(device, sha, cfg)  # noqa: E731
    now = time.strftime("%Y-%m-%d %H:%M")
    for device in DEVICES:
        s = state[device]
        short = head[:8]

        def say_once(result: str, title: str, body: str, s=s) -> None:
            _say_once(s, head, now, result, notify, title, body)

        if paused_now is not None:
            s["paused"] = paused_now(device)
        if s["paused"] or s["installed"] == head:
            continue
        if s["tried"] == head and s["tries"] >= MAX_TRIES:
            continue
        verdict, why = gate(device, head)
        if verdict != ci_gate.GREEN:
            # red, running or unreadable: wait. Only red is worth a word.
            s["result"], s["at"] = f"waiting: checks {verdict}", now
            if verdict == ci_gate.RED:
                say_once("checks red", f"MACalendar: {LABEL[device]} stays put",
                         f"{short}'s checks for the {LABEL[device]} are red: {'; '.join(why[:2])}")
            continue
        if device == "pc" and busy():
            s["result"], s["at"] = "waiting: in use", now
            continue
        status, note = step(device, head)
        if status == ua.OK:
            s.update(installed=head, tried="", tries=0, result=f"updated to {short}", at=now)
            notify(f"MACalendar: {LABEL[device]} updated", f"now on {ua.branch_of(cfg)} {short}")
        elif status == ua.FAILED:
            s["tries"] = s["tries"] + 1 if s["tried"] == head else 1
            s["tried"] = head
            gave_up = s["tries"] >= MAX_TRIES
            say_once("gave up" if gave_up else f"failed {s['tries']}",
                     f"MACalendar: {LABEL[device]} update failed",
                     ("tried 3 times, waiting for a newer main. " if gave_up else "") + note[:200])
        else:   # NEEDS YOU / SKIPPED: not reachable, or a person is needed
            say_once("needs you", f"MACalendar: {LABEL[device]} needs you", note[:240])
        saved(state)
    return state


def _keep_pauses(state: dict) -> dict:
    """The pause switches as they are on disk now: Settings may have flipped
    one while this round ran, and the round must not write it back."""
    disk = load()
    for d in DEVICES:
        state[d]["paused"] = disk[d]["paused"]
    return state


def set_paused(device: str, paused: bool) -> dict:
    state = load()
    for d in (DEVICES if device == "all" else (device,)):
        state[d]["paused"] = bool(paused)
    save(state)
    return state


def timer_state(run=subprocess.run) -> dict:
    """{on, next}: whether the timer is enabled here, and its next round."""
    try:
        on = run(["systemctl", "--user", "is-enabled", f"{UNIT}.timer"], capture_output=True,
                 text=True, timeout=10).stdout.strip() == "enabled"
        nxt = run(["systemctl", "--user", "show", f"{UNIT}.timer", "-p", "NextElapseUSecRealtime",
                   "--value"], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return {"on": False, "next": ""}
    return {"on": on, "next": nxt if on else ""}


def run_now(run=subprocess.run) -> str:
    """Start a round now, in the background (the timer's own service)."""
    try:
        r = run(["systemctl", "--user", "start", "--no-block", f"{UNIT}.service"],
                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as e:
        return f"could not start a round ({type(e).__name__})"
    return "Checking now: each device that is behind and green is updated." if r.returncode == 0 \
        else (r.stderr.strip() or "could not start a round")


def snapshot(head: str | None = None, timer=None) -> dict:
    """What Settings ▸ Server ▸ Automatic updates draws."""
    head = main_head(fresh=HEAD_FRESH_S) if head is None else head
    state = load()
    return {"available": sys.platform != "darwin", "main": head, "branch": ua.branch_of(),
            "timer": (timer or timer_state)(),
            "devices": [{"device": d, "label": LABEL[d], **{k: state[d][k] for k in
                         ("installed", "result", "at", "paused", "tries")},
                         "current": bool(head) and state[d]["installed"] == head} for d in DEVICES]}


def status_lines(state: dict, head: str) -> list[str]:
    out = [f"{ua.branch_of()} is {head[:8] or '(unreadable)'}"]
    for d in DEVICES:
        s = state[d]
        on = (s["installed"] or "?")[:8]
        flag = "  PAUSED" if s["paused"] else ""
        out.append(f"  {LABEL[d]:<7} on {on:<8} {s['result'] or '-'} {s['at']}{flag}")
    return out


# -- the timer (systemd, the PC) -------------------------------------------------

def unit_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("MACALENDAR_SYSTEMD_USER_DIR")
                        or pathlib.Path.home() / ".config/systemd/user")


def unit_files(python: str, repo: pathlib.Path, minutes: int = INTERVAL_MINUTES) -> dict[str, str]:
    return {
        f"{UNIT}.service": (
            "[Unit]\nDescription=MACalendar: update each device when its checks pass\n\n"
            f"[Service]\nType=oneshot\nWorkingDirectory={repo}\n"
            f"ExecStart={python} -m assistant.host.auto_update tick\n"),
        f"{UNIT}.timer": (
            "[Unit]\nDescription=MACalendar: automatic updates, every "
            f"{minutes} minutes\n\n[Timer]\nOnBootSec=5min\nOnUnitActiveSec={minutes}min\n"
            "Persistent=true\n\n[Install]\nWantedBy=timers.target\n"),
    }


def install(systemctl=subprocess.run) -> pathlib.Path:
    d = unit_dir()
    d.mkdir(parents=True, exist_ok=True)
    for name, text in unit_files(str(ua.REPO / ".venv/bin/python"), ua.REPO).items():
        (d / name).write_text(text, encoding="utf-8")
    systemctl(["systemctl", "--user", "daemon-reload"], check=False)
    systemctl(["systemctl", "--user", "enable", "--now", f"{UNIT}.timer"], check=False)
    return d


def uninstall(systemctl=subprocess.run) -> None:
    systemctl(["systemctl", "--user", "disable", "--now", f"{UNIT}.timer"], check=False)
    for name in unit_files("", ua.REPO):
        (unit_dir() / name).unlink(missing_ok=True)
    systemctl(["systemctl", "--user", "daemon-reload"], check=False)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Each device updates itself when its checks pass.")
    p.add_argument("cmd", choices=("status", "tick", "pause", "resume", "adopt", "install",
                                   "uninstall"))
    p.add_argument("device", nargs="?", default="all", choices=(*DEVICES, "all"))
    a = p.parse_args(argv)
    if a.cmd == "install":
        if sys.platform == "darwin":
            p.error("the PC runs the timer: it updates the Mac and the iPhone from there")
        print(f"Timer installed in {install()}: every {INTERVAL_MINUTES} minutes.")
        return 0
    if a.cmd == "uninstall":
        uninstall()
        print("Timer removed. Devices update only when Update is run by hand.")
        return 0
    lock_path = state_path().with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("Another round is running.")
            return 0
        state = load()
        if a.cmd == "adopt":
            # Updated by hand (or just installed): record main as what it runs,
            # so the first round does not rebuild what is already there.
            head = main_head()
            for d in (DEVICES if a.device == "all" else (a.device,)):
                state[d].update(installed=head, tried="", tries=0, result=f"adopted {head[:8]}")
            save(state)
        elif a.cmd in ("pause", "resume"):
            state = set_paused(a.device, a.cmd == "pause")
        elif a.cmd == "tick":
            try:
                from assistant.config import load_config
                print(backup.daily(load_config().update, notify=ua.notify))
            except Exception as e:  # noqa: BLE001 - an update may still go ahead: it makes its own copy
                ua.notify("MACalendar: today's backup failed", str(e)[:200])
            save(_keep_pauses(tick(state, main_head(), saved=lambda st: save(_keep_pauses(st)),
                                   paused_now=lambda d: load()[d]["paused"])))
        print("\n".join(status_lines(state, main_head())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
