"""Update everything: every MACalendar app on every device, to the newest main.

    python -m assistant.host.update_all            # PC, then the Mac, then the iPhone
    python -m assistant.host.update_all --only mac  # one device (pc | mac | iphone)
    python -m assistant.host.update_all --dry-run   # say what would run
    python -m assistant.host.update_all --skip-ci   # install even if main's checks are not green
    python -m assistant.host.update_all --install-shortcut   # the "Update MACalendar" icon

Run on the hub (the PC) for every device. On the Mac it updates that Mac and
the iPhone (no SSH, no runner: it is already the logged-in session), and
`--install-shortcut` puts "Update MACalendar.app" on its Desktop. Each
step prints what it does and ends OK, SKIPPED or NEEDS YOU, with the exact thing to do; a checklist at the end says what to
look at on each device. Where a device is is per machine, in the gitignored
config.yaml (`update:`), never in the repo (TASKS 77).

- **PC**: fetch and fast-forward this checkout to origin/main, refresh the
  packages only when pyproject.toml changed, restart the user services that
  run from it, and run the installer's own `--verify`. Packages come from
  uv.lock with `uv sync` when uv is installed, from pip when it is not.
- **Mac** (over SSH): the installer's update (`install.py --existing update`):
  it stops the Mac's server, updates the code, rebuilds its apps in place in
  /Applications/MACalendar APPs (the no-touch rule) and starts the server.
  It runs through the Mac's runner (the logged-in session), because signing
  needs the login keychain. Then it waits for that server to ANSWER: an app
  whose Desktop approval was reset sits on macOS's prompt, and "restarted"
  was being reported for a server that never came back (2026-11-30).
- **iPhone** (through the Mac): build from the Mac's updated checkout and
  install with devicectl. That also renews the free profile, which expires
  about weekly (TASKS 66).

Each device waits for ITS checks on main to be green first (ci_gate.py:
the iPhone needs checks + core + phone, the Mac adds the desktop UI and the
macOS tests, the PC the desktop UI). Red or still running: that device is
SKIPPED with the failing check named. Unreadable (no `gh`): it says so and
goes on, as before the gate existed.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shlex
import subprocess
import sys

from assistant.host import backup

REPO = pathlib.Path(__file__).resolve().parents[2]
SERVICES = ("macalendar-brain", "jude")        # user services that run this checkout
RUNNER = "com.macalendar.devrun"
OK, SKIPPED, NEEDS_YOU, FAILED = "OK", "SKIPPED", "NEEDS YOU", "FAILED"


class Run:
    def __init__(self, dry: bool):
        self.dry = dry
        self.results: list[tuple[str, str, str]] = []

    def sh(self, cmd: list[str], *, cwd=None, timeout=900) -> subprocess.CompletedProcess:
        shown = " ".join(shlex.quote(str(c)) for c in cmd)
        print(f"   $ {shown}", flush=True)
        if self.dry:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True,
                              timeout=timeout)

    def done(self, device: str, status: str, note: str) -> None:
        print(f"   → {status}: {note}\n", flush=True)
        self.results.append((device, status, note))


#: what xcodebuild says when the phone, not the code, is the problem
XCODE_PHONE_AWAY = ("Timed out waiting for all destinations",
                    "developer disk image could not be mounted",
                    "is not connected", "is locked")


def say(title: str) -> None:
    print(f"\n▸ {title}", flush=True)


# -- the PC ------------------------------------------------------------------

def find_uv() -> str | None:
    """uv on PATH, or where its own installer puts it (~/.local/bin)."""
    import shutil
    found = shutil.which("uv")
    if found:
        return found
    local = pathlib.Path.home() / ".local" / "bin" / "uv"
    return str(local) if local.is_file() else None


def branch_of(cfg=None) -> str:
    """The branch every device runs: config.yaml's `update.branch`, main unless set."""
    if cfg is None:
        from assistant.config import load_config
        cfg = load_config().update
    return str(getattr(cfg, "branch", "") or "main")


def update_pc(r: Run, target: str = "", branch: str = "main") -> None:
    say("This computer (the hub)")
    git = ["git", "-C", str(REPO)]
    on = r.sh(git + ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or branch
    if on != branch and not r.dry:
        return r.done("PC", NEEDS_YOU, f"this checkout is on '{on}', not {branch}. "
                      f"Switch it to {branch}, then run Update again.")
    # The branch by name into its remote ref: a clone made single-branch
    # (main) never fetches dev with a bare `fetch origin`.
    r.sh(git + ["fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}"])
    before = r.sh(git + ["rev-parse", "HEAD"]).stdout.strip()
    # `target`: the exact commit whose checks were read (auto_update), not
    # whatever main became in between.
    try:
        if not r.dry:
            backup.make(f"before-{before[:8]}")         # the code can be put back; its changes to the data could not
    except Exception as e:  # noqa: BLE001 - said, and no update without it
        return r.done("PC", FAILED, f"no update: the copy of your data could not be made ({e})")
    pulled = r.sh(git + ["merge", "--ff-only", "-q", target or f"origin/{branch}"])
    if pulled.returncode != 0:
        return r.done("PC", NEEDS_YOU, f"{branch} could not fast-forward (local commits?). "
                      "Nothing was changed; tell Claude.")
    after = r.sh(git + ["rev-parse", "HEAD"]).stdout.strip()
    if before == after and not r.dry:
        print(f"   Already the newest {branch}.")
    else:
        changed = r.sh(git + ["diff", "--name-only", before, after]).stdout.split()
        if "pyproject.toml" in changed or "uv.lock" in changed:
            uv = find_uv()
            # uv.lock's exact versions, as CI tested them; pip without uv.
            r.sh([uv, "sync", "-q", "--frozen", "--inexact", "--extra", "nlp"] if uv
                 else [REPO / ".venv/bin/python", "-m", "pip", "install", "-q", "-e", ".[nlp]"],
                 cwd=REPO)
    # new data files come with new code; already there, this does nothing
    r.sh([REPO / ".venv/bin/python", "-m", "assistant.features.translate.ocr"], cwd=REPO)
    for svc in SERVICES:
        active = r.sh(["systemctl", "--user", "is-active", svc]).stdout.strip()
        if active == "active" or r.dry:
            r.sh(["systemctl", "--user", "restart", svc])
    check = r.sh([sys.executable, REPO / "install/install.py", "--root", REPO.parent, "--verify"],
                 timeout=300)
    if check.returncode != 0 and not r.dry:
        return r.done("PC", FAILED, "the installer's check found a problem:\n"
                      + (check.stdout or check.stderr)[-1200:])
    r.done("PC", OK, f"on {branch} {after[:8] or 'newest'}; services restarted; check passed")


# -- the Mac -------------------------------------------------------------------

def _ssh(cfg, r: Run, script: str, timeout=1800) -> subprocess.CompletedProcess:
    key = os.path.expanduser(cfg.mac_key)
    return r.sh(["ssh", "-i", key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                 "-o", "ServerAliveInterval=30", cfg.mac_host, script], timeout=timeout)


def _runner_job(cfg, r: Run, job: str, timeout=2400) -> subprocess.CompletedProcess:
    """Run `job` in the Mac's logged-in session through its runner, and wait."""
    script = (
        'D=$HOME/.mc-devrun; [ -x $D/run.sh ] || { echo NO_RUNNER; exit 9; }; '
        f'cat > $D/job.sh <<"EOS"\n{job}\nEOS\n'
        f'rm -f $D/done; launchctl kickstart -k gui/$(id -u)/{RUNNER} || exit 8; '
        'for i in $(seq 1 240); do [ -f $D/done ] && break; sleep 10; done; '
        'cat $D/job.log; exit $(cat $D/done 2>/dev/null || echo 7)')
    return _ssh(cfg, r, script, timeout=timeout)


#: How long the Mac's server gets to answer after the update starts it. It
#: answers in about ten seconds; a minute without one is a prompt or a fault.
SERVER_WAIT = 90

SERVER_DOWN_NOTE = (
    "MACalendar Server did not start again after the update. On the Mac: if it "
    "shows \"MACalendar Server would like to access files in your Desktop folder\", "
    "click Allow. If there is no such question, open MACalendar Server from "
    "/Applications/MACalendar APPs, and check System Settings > Privacy & Security > "
    "Files and Folders > MACalendar Server > Desktop is on.")


def sh_path(path: str) -> str:
    """A path from config.yaml as ONE shell word, with a leading "~/" left
    outside the quotes so the Mac's shell still expands it. These go into
    scripts run on the Mac over SSH, and config.yaml can be edited from
    another device: unquoted, "/x; anything" ran there (code review,
    2026-12-20)."""
    path = str(path or "")
    if path == "~":
        return "~"
    if path.startswith("~/"):
        return "~/" + shlex.quote(path[2:])
    return shlex.quote(path)


def server_check_job(checkout: str, python: str, wait: int = SERVER_WAIT, tick: int = 5) -> str:
    """Run on the Mac: does its server answer /health? SERVER_UP or SERVER_DOWN."""
    tries = max(1, int(wait) // max(1, int(tick)))
    checkout, python = sh_path(checkout), sh_path(python)
    return (f"cd {checkout} || exit 3\n"
            f"P=$({python} -c 'from assistant.host.supervisor import configured_port as p; "
            "print(p())' 2>/dev/null || echo 8080)\n"
            f"for i in $(seq 1 {tries}); do\n"
            "  curl -s -m 3 -o /dev/null http://127.0.0.1:$P/health && { echo SERVER_UP; exit 0; }\n"
            f"  sleep {int(tick)}\n"
            "done\n"
            "echo SERVER_DOWN; exit 1\n")


def server_up_here(wait: int = SERVER_WAIT, tick: float = 5, probe=None) -> bool:
    """On the Mac itself: does this machine's server answer /health?"""
    import time
    import urllib.request

    def _probe() -> bool:
        from assistant.host.supervisor import configured_port
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{configured_port()}/health",
                                        timeout=3) as got:
                return got.status == 200
        except OSError:
            return False

    probe = probe or _probe
    end = time.monotonic() + wait
    while True:
        if probe():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(tick)


def apps_note(out: str) -> str:
    """What the installer did to the apps, from build_apps.sh's own lines."""
    built = [l.split("(")[0].replace("built", "", 1).strip() for l in out.splitlines()
             if l.startswith("  built  ")]
    if built:
        return ("apps rebuilt: " + ", ".join(built)
                + " (each may ask once for Desktop access)")
    return "apps unchanged, so they keep their Desktop access"


def update_mac(cfg, r: Run) -> None:
    say("The Mac")
    if not cfg.mac_host or not cfg.mac_checkout:
        return r.done("Mac", SKIPPED, "no Mac set in config.yaml (update.mac_host / mac_checkout)")
    reach = _ssh(cfg, r, "echo ok", timeout=40)
    if reach.returncode != 0 and not r.dry:
        return r.done("Mac", NEEDS_YOU, "the Mac is not reachable. Wake it, check it is on "
                      "Tailscale, then run Update again (only the Mac and iPhone steps: "
                      "--only mac,iphone).")
    root = cfg.mac_checkout.rstrip("/").rsplit("/", 1)[0]
    job = (f"cd {sh_path(cfg.mac_checkout)} || exit 3\n"
           f"{sh_path(cfg.mac_python)} install/install.py --root {sh_path(root)} "
           f"--existing update --yes --no-model --branch {shlex.quote(branch_of(cfg))}\n")
    got = _runner_job(cfg, r, job)
    tail = (got.stdout or "")[-1500:]
    if "NO_RUNNER" in tail:
        return r.done("Mac", NEEDS_YOU, "the Mac's runner is not installed. Paste the runner "
                      "setup from INSTALL.md 'Updating every device' into the Mac's Terminal.")
    if got.returncode != 0 and not r.dry:
        return r.done("Mac", FAILED, "the Mac's update stopped:\n" + tail)
    up = _ssh(cfg, r, server_check_job(cfg.mac_checkout, cfg.mac_python), timeout=SERVER_WAIT + 60)
    note = apps_note(got.stdout or "")
    if "SERVER_UP" not in (up.stdout or "") and not r.dry:
        return r.done("Mac", NEEDS_YOU, f"code updated, {note}. " + SERVER_DOWN_NOTE)
    r.done("Mac", OK, f"code updated, {note}, server answering, check passed")


# -- the iPhone --------------------------------------------------------------------

#: A build that prints nothing for this long is stuck, not slow: a clean
#: build logs steadily. Seen 2026-11-30: xcodebuild sat 20 minutes in Xcode's
#: plug-in scan, blocked on a file's date, with an empty log; killed and run
#: again it built. So a stall is killed and retried once, then said.
BUILD_IDLE_LIMIT = 300


def iphone_job(checkout: str, build_id: str, device_id: str,
               idle_limit: int = BUILD_IDLE_LIMIT, tick: int = 10, branch: str = "main") -> str:
    """Build the phone app clean from `checkout` and install it: run on a Mac.

    A phone the Mac cannot see (locked and asleep, away from its Wi-Fi) is
    PHONE_AWAY, said before any build starts and again if Xcode cannot find
    it: the person has to bring the phone, so it is NEEDS YOU, not a failed
    build (seen 2026-11-30: "Unable to find a destination", reported FAILED)."""
    log = "/tmp/mc-update-build.log"
    dev = shlex.quote(device_id)
    checkout = sh_path(checkout)
    # Build what main is NOW, not whatever the checkout last held: --only iphone
    # skipped the Mac's own update and installed a build from before a fix
    # (2026-12-03: a launch crash that was already fixed on main, installed again).
    b = shlex.quote(branch)
    return (f"cd {checkout} || exit 3\n"
            f"git fetch -q origin +refs/heads/{b}:refs/remotes/origin/{b} "
            f"&& {{ git checkout -q {b} 2>/dev/null || git checkout -q -b {b} origin/{b}; }} "
            f"&& git merge --ff-only -q origin/{b} "
            "|| { echo CODE_BEHIND; exit 7; }\n"
            "echo BUILDING_AT $(git rev-parse --short HEAD)\n"
            f"cd {checkout}/MACalendar-iOS || exit 3\n"
            f"if xcrun devicectl list devices 2>/dev/null | grep -F -- {dev} | grep -q unavailable; then\n"
            "  echo PHONE_AWAY; exit 10\n"
            "fi\n"
            "build() {\n"
            "  xcodebuild -project MACalendar-iOS.xcodeproj -scheme MACalendar-iOS "
            f"-configuration Debug -destination id={shlex.quote(build_id)} "
            f"-derivedDataPath /tmp/mc-update-dd -allowProvisioningUpdates clean build > {log} 2>&1 &\n"
            "  P=$!; last=-1; idle=0\n"
            "  while kill -0 $P 2>/dev/null; do\n"
            f"    sleep {int(tick)}; n=$(wc -c < {log})\n"
            f"    if [ \"$n\" = \"$last\" ]; then idle=$((idle+{int(tick)})); else idle=0; last=$n; fi\n"
            f"    if [ $idle -ge {int(idle_limit)} ]; then kill $P; wait $P 2>/dev/null; return 99; fi\n"
            "  done\n"
            "  wait $P\n"
            "}\n"
            "build; rc=$?\n"
            "if [ $rc = 99 ]; then echo BUILD_STALLED_RETRYING; build; rc=$?; fi\n"
            "if [ $rc = 99 ]; then echo BUILD_STALLED; exit 6; fi\n"
            f"if [ $rc != 0 ] && grep -q 'Unable to find a destination' {log}; then "
            "echo PHONE_AWAY; exit 10; fi\n"
            f"if [ $rc != 0 ]; then grep -m5 'error:' {log}; echo BUILD_FAILED; exit 4; fi\n"
            "echo BUILD_OK\n"
            "xcrun devicectl device install app --device "
            f"{device_id} /tmp/mc-update-dd/Build/Products/Debug-iphoneos/"
            "MACalendar-iOS.app > /tmp/mc-update-install.log 2>&1 "
            "|| { grep -m2 -i 'error' /tmp/mc-update-install.log; echo INSTALL_FAILED; exit 5; }\n"
            "echo INSTALL_OK\n")


def update_iphone(cfg, r: Run, *, local: bool = False) -> None:
    """From the hub, through the Mac's runner; on the Mac itself (`local`),
    directly — a double-clicked shortcut already runs in the logged-in
    session that signing needs."""
    say("The iPhone (built and installed by " + ("this Mac)" if local else "the Mac)"))
    if not (cfg.iphone_build_id and cfg.iphone_device_id) or not (local or cfg.mac_host):
        return r.done("iPhone", SKIPPED, "no iPhone set in config.yaml (update.iphone_*)")
    if local:
        got = r.sh(["bash", "-c", iphone_job(str(REPO), cfg.iphone_build_id,
                                            cfg.iphone_device_id, branch=branch_of(cfg))], timeout=2400)
    else:
        got = _runner_job(cfg, r, iphone_job(cfg.mac_checkout, cfg.iphone_build_id,
                                             cfg.iphone_device_id, branch=branch_of(cfg)))
    out = got.stdout or ""
    at = next((ln.split()[-1] for ln in out.splitlines() if ln.startswith("BUILDING_AT ")), "")
    if "INSTALL_OK" in out or r.dry:
        return r.done("iPhone", OK, "built and installed" + (f" ({branch_of(cfg)} {at})" if at else ""))
    lines = set(out.splitlines())
    if "CODE_BEHIND" in lines:
        return r.done("iPhone", NEEDS_YOU, "the Mac's copy of the code could not be brought up "
                      "to main (a local change there?), so nothing was built. Run Update with "
                      "--only mac,iphone, or look at the Mac's checkout.")
    if "PHONE_AWAY" in lines:
        return r.done("iPhone", NEEDS_YOU, "the Mac cannot see the iPhone right now. Unlock it "
                      "and keep it near the Mac on the same Wi-Fi (or plug it into the Mac), "
                      "then run Update again with --only iphone.")
    if "BUILD_STALLED" in lines:
        return r.done("iPhone", NEEDS_YOU, "Xcode stalled twice on the Mac before building "
                      "anything. Open Xcode on the Mac once (it may be showing a question), "
                      "then run Update again with --only iphone.")
    # Xcode waiting on a phone it cannot reach ends in BUILD_FAILED too, but
    # nothing failed to build: the phone was locked or off the Mac's Wi-Fi.
    if "BUILD_FAILED" in out and any(m in out for m in XCODE_PHONE_AWAY):
        return r.done("iPhone", NEEDS_YOU, "the phone could not be reached. Unlock it, keep it "
                      "near the Mac on the same Wi-Fi, then run Update again with --only iphone.")
    if "BUILD_FAILED" in out:
        return r.done("iPhone", FAILED, "the app did not build:\n" + out[-1200:])
    if "INSTALL_FAILED" in out:
        return r.done("iPhone", NEEDS_YOU, "the phone could not be reached. Unlock it, keep it "
                      "near the Mac on the same Wi-Fi, then run Update again with --only iphone.")
    r.done("iPhone", FAILED, out[-800:] or "the Mac did not answer")


def update_this_mac(r: Run) -> None:
    """On the Mac itself: the installer's own update, right here."""
    say("This Mac")
    got = r.sh([sys.executable, REPO / "install/install.py", "--root", REPO.parent,
                "--existing", "update", "--yes", "--no-model", "--branch", branch_of()], cwd=REPO, timeout=2400)
    if got.returncode != 0 and not r.dry:
        return r.done("Mac", FAILED, "the update stopped:\n" + (got.stdout or got.stderr)[-1500:])
    note = apps_note(got.stdout or "")
    if not r.dry and not server_up_here():
        return r.done("Mac", NEEDS_YOU, f"code updated, {note}. " + SERVER_DOWN_NOTE)
    r.done("Mac", OK, f"code updated, {note}, server answering, check passed")


# -- the checklist and the shortcut ------------------------------------------------------

CHECKS = {
    "PC": "close and reopen the calendar and the thinking card (they do not restart "
          "themselves, so an open window still runs the old code); your latest events are there.",
    "Mac": "if the Mac shows 'codesign wants to use the key', click Always Allow (once). "
           "Open MACalendar from /Applications/MACalendar APPs.",
    "iPhone": "open MACalendar on the phone; this week shows every day's events, and "
              "Settings shows the new version. If iOS says 'Untrusted Developer', go to "
              "Settings > General > VPN & Device Management and trust your Apple ID.",
}


def summary(r: Run) -> int:
    print("\n" + "=" * 64 + "\nUpdate everything: summary\n")
    for device, status, note in r.results:
        print(f"  {device:7} {status:9} {note.splitlines()[0]}")
    print("\nWhat to check:")
    for device, status, _ in r.results:
        if status == OK:
            print(f"  - {device}: {CHECKS[device]}")
    bad = [d for d, s, _ in r.results if s in (FAILED, NEEDS_YOU)]
    if bad:
        print("\nNeeds you: " + ", ".join(bad) + " (see the step above).")
    if any(s == FAILED for _, s, _ in r.results):
        return 1
    return 2 if any(s == NEEDS_YOU for _, s, _ in r.results) else 0


# -- running in the background, and the shortcuts ------------------------------------
#
# Gil, 2026-11-29: "dont even show the terminal should be in the background".
# A shortcut runs `--background`: no window; a notification when it starts and
# one with the result; the full output in a log, which opens by itself only
# when a device needs you or failed (that is when there is something to read).

def log_path() -> pathlib.Path:
    home = pathlib.Path.home()
    if sys.platform == "darwin":
        return home / "Library/Logs/MACalendar/update.log"
    return home / ".local/share/macalendar/update.log"


def notify(title: str, body: str) -> None:
    """A desktop notification. Best effort: no notifier, no notification.
    The text goes as arguments, never spliced into a script."""
    try:
        if sys.platform == "darwin":
            subprocess.run(["osascript", "-e", "on run argv", "-e",
                            "display notification (item 2 of argv) with title (item 1 of argv)",
                            "-e", "end run", title, body], timeout=10, capture_output=True)
        else:
            subprocess.run(["notify-send", "-a", "MACalendar", title, body], timeout=10,
                           capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


def open_file(path: pathlib.Path) -> None:
    try:
        subprocess.Popen(["open", "-t", str(path)] if sys.platform == "darwin"
                         else ["xdg-open", str(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def result_line(r: Run) -> str:
    return " · ".join(f"{d} {s}" for d, s, _ in r.results) or "nothing ran"


def run_in_background(run) -> int:
    """`run()` with its output in the log and the result as notifications.
    One at a time: a second click while an update runs only says so."""
    import fcntl
    log = log_path()
    log.parent.mkdir(parents=True, exist_ok=True)
    lock = open(log.with_suffix(".lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        notify("MACalendar update", "An update is already running.")
        return 0
    if log.exists():
        log.replace(log.with_suffix(".log.1"))
    notify("Updating MACalendar", "In the background; you will get the result here.")
    out, sys.stdout = sys.stdout, open(log, "w", buffering=1)
    try:
        r, code = run()
    except Exception as e:                      # noqa: BLE001 — say it, never vanish silently
        print(f"\nThe update stopped: {type(e).__name__}: {e}")
        r, code = None, 1
    finally:
        sys.stdout.close()
        sys.stdout = out
    if code == 0:
        notify("MACalendar is up to date", result_line(r) + ". Reopen open MACalendar windows.")
    else:
        notify("MACalendar update needs you",
               (result_line(r) if r else "it stopped") + ". The details are open.")
        open_file(log)
    return code


DESKTOP = """[Desktop Entry]
Type=Application
Name=Update MACalendar
Comment=Update MACalendar on this computer, the Mac and the iPhone (in the background)
Exec={exec}
Icon={repo}/assistant/calendar_ui/icons/refresh.svg
Terminal=false
Categories=Utility;
"""

LAUNCHER = """#!/usr/bin/env bash
# Written by `python -m assistant.host.update_all --install-shortcut`.
cd {repo} || exit 1
exec ./.venv/bin/python -m assistant.host.update_all --background
"""

#: The Mac's shortcut is a small app (a .command file always opens Terminal).
#: It starts the update detached and returns at once.
MAC_APPLET = """do shell script "cd " & quoted form of "{repo}" & " && nohup ./.venv/bin/python -m assistant.host.update_all --background > /dev/null 2>&1 &"
"""


def install_mac_shortcut() -> pathlib.Path:
    """"Update MACalendar.app" on the Mac's Desktop, built with osacompile.
    A new bundle of its own on the Desktop — it never moves or replaces an
    app in /Applications/MACalendar APPs (the no-touch rule). Replaces the
    earlier Terminal-opening "Update MACalendar.command"."""
    if '"' in str(REPO) or "\\" in str(REPO):
        raise RuntimeError("the checkout's path has a quote or backslash in it")
    desk = pathlib.Path.home() / "Desktop"
    app = desk / "Update MACalendar.app"
    src = log_path().parent / "update-shortcut.applescript"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(MAC_APPLET.format(repo=REPO))
    subprocess.run(["osacompile", "-o", str(app), str(src)], check=True, capture_output=True)
    old = desk / "Update MACalendar.command"
    if old.exists() and "assistant.host.update_all" in old.read_text():
        old.unlink()                             # ours, superseded — nothing else is touched
    return app


def install_shortcut() -> pathlib.Path:
    """The "Update MACalendar" icon in the app menu and on the Desktop
    (Linux), and the small script it runs. Written outside the repo, so the
    machine's paths never enter it."""
    home = pathlib.Path.home()
    script = home / ".local/share/macalendar/update.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(LAUNCHER.format(repo=shlex.quote(str(REPO))))
    script.chmod(0o755)
    entry = DESKTOP.format(repo=REPO, exec=script)
    path = home / ".local/share/applications/macalendar-update.desktop"
    for where in (path, home / "Desktop" / "macalendar-update.desktop"):
        if where.parent.is_dir() or where == path:
            where.parent.mkdir(parents=True, exist_ok=True)
            where.write_text(entry)
            where.chmod(0o755)
    return path


def ci_allows(r: Run, key: str, label: str, gate=None, branch: str = "main") -> bool:
    """Is the branch green for this device? Red or running: the device is SKIPPED
    with the reason. A dry run does not ask (it reaches GitHub)."""
    if r.dry:
        print(f"   (would check {branch}'s CI for {label})", flush=True)
        return True
    from assistant.host import ci_gate
    state, lines = (gate or ci_gate.gate)(key, branch)
    if state == ci_gate.GREEN:
        return True
    why = "; ".join(lines[:3])
    if state == ci_gate.UNKNOWN:
        print(f"   ! {branch}'s CI unknown for {label} ({why}) — installing anyway", flush=True)
        return True
    word = "red" if state == ci_gate.RED else "still running"
    r.done(label, SKIPPED, f"{branch}'s checks for the {label} are {word}: {why} "
                           "(wait for them, or --skip-ci)")
    return False


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Update MACalendar on every device.")
    p.add_argument("--only", default="", help="pc,mac,iphone (any of them; default: all on "
                   "the PC, this Mac and the iPhone on a Mac)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--install-shortcut", action="store_true")
    p.add_argument("--skip-ci", action="store_true",
                   help="install even when main's checks for the device are not green")
    p.add_argument("--background", action="store_true",
                   help="no window: notifications and a log (what the shortcuts run)")
    a = p.parse_args(argv)
    if a.background:
        return run_in_background(lambda: _run(p, a))
    on_mac = sys.platform == "darwin"
    if a.install_shortcut:
        print(f"Installed {install_mac_shortcut() if on_mac else install_shortcut()}")
        return 0
    return _run(p, a)[1]


def _run(p, a) -> tuple[Run, int]:
    """Parse-free body of main: (the run, its exit code)."""
    on_mac = sys.platform == "darwin"
    from assistant.config import load_config
    cfg = load_config().update
    want = {x.strip() for x in (a.only or ("mac,iphone" if on_mac else "pc,mac,iphone")).split(",")}
    unknown = want - {"pc", "mac", "iphone"}
    if unknown:
        p.error("--only takes pc, mac and iphone")
    r = Run(a.dry_run)
    skip_ci = getattr(a, "skip_ci", False)

    def ok_to_install(key: str, label: str) -> bool:
        return skip_ci or ci_allows(r, key, label, branch=branch_of(cfg))

    if on_mac:
        # The Mac updates itself and the phone it builds; the hub updates itself.
        if "pc" in want:
            r.done("PC", SKIPPED, "run Update on the PC for the PC (the Mac does not reach it)")
        if "mac" in want and ok_to_install("mac", "Mac"):
            update_this_mac(r)
        if "iphone" in want:
            if any(d == "Mac" and s == FAILED for d, s, _ in r.results):
                r.done("iPhone", SKIPPED, "the Mac step did not finish")
            elif ok_to_install("iphone", "iPhone"):
                update_iphone(cfg, r, local=True)
        return r, summary(r)
    if "pc" in want and ok_to_install("pc", "PC"):
        update_pc(r, branch=branch_of(cfg))
    if "mac" in want and ok_to_install("mac", "Mac"):
        update_mac(cfg, r)
    if "iphone" in want:
        if any(d == "Mac" and s in (FAILED, NEEDS_YOU) for d, s, _ in r.results):
            r.done("iPhone", SKIPPED, "the Mac step did not finish; the phone is built by the Mac")
        elif ok_to_install("iphone", "iPhone"):
            update_iphone(cfg, r)
    return r, summary(r)


if __name__ == "__main__":
    sys.exit(main())
