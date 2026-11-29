"""Update everything: every MACalendar app on every device, to the newest main.

    python -m assistant.host.update_all            # PC, then the Mac, then the iPhone
    python -m assistant.host.update_all --only mac  # one device (pc | mac | iphone)
    python -m assistant.host.update_all --dry-run   # say what would run
    python -m assistant.host.update_all --install-shortcut   # the "Update MACalendar" icon

Run on the hub (the PC). Each step prints what it does and ends OK, SKIPPED
or NEEDS YOU, with the exact thing to do; a checklist at the end says what to
look at on each device. Where a device is is per machine, in the gitignored
config.yaml (`update:`), never in the repo (TASKS 77).

- **PC**: fetch and fast-forward this checkout to origin/main, refresh the
  packages only when pyproject.toml changed, restart the user services that
  run from it, and run the installer's own `--verify`.
- **Mac** (over SSH): the installer's update (`install.py --existing update`):
  it stops the Mac's server, updates the code, rebuilds its apps in place in
  /Applications/MACalendar APPs (the no-touch rule) and starts the server.
  It runs through the Mac's runner (the logged-in session), because signing
  needs the login keychain.
- **iPhone** (through the Mac): build from the Mac's updated checkout and
  install with devicectl. That also renews the free profile, which expires
  about weekly (TASKS 66).
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shlex
import subprocess
import sys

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


def say(title: str) -> None:
    print(f"\n▸ {title}", flush=True)


# -- the PC ------------------------------------------------------------------

def update_pc(r: Run) -> None:
    say("This computer (the hub)")
    git = ["git", "-C", str(REPO)]
    branch = r.sh(git + ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "main"
    if branch != "main" and not r.dry:
        return r.done("PC", NEEDS_YOU, f"this checkout is on '{branch}', not main. "
                      "Switch it back to main, then run Update again.")
    r.sh(git + ["fetch", "-q", "origin"])
    before = r.sh(git + ["rev-parse", "HEAD"]).stdout.strip()
    pulled = r.sh(git + ["merge", "--ff-only", "-q", "origin/main"])
    if pulled.returncode != 0:
        return r.done("PC", NEEDS_YOU, "main could not fast-forward (local commits?). "
                      "Nothing was changed; tell Claude.")
    after = r.sh(git + ["rev-parse", "HEAD"]).stdout.strip()
    if before == after and not r.dry:
        print("   Already the newest main.")
    else:
        changed = r.sh(git + ["diff", "--name-only", before, after]).stdout.split()
        if "pyproject.toml" in changed:
            r.sh([REPO / ".venv/bin/python", "-m", "pip", "install", "-q", "-e", ".[nlp]"],
                 cwd=REPO)
    for svc in SERVICES:
        active = r.sh(["systemctl", "--user", "is-active", svc]).stdout.strip()
        if active == "active" or r.dry:
            r.sh(["systemctl", "--user", "restart", svc])
    check = r.sh([sys.executable, REPO / "install/install.py", "--root", REPO.parent, "--verify"],
                 timeout=300)
    if check.returncode != 0 and not r.dry:
        return r.done("PC", FAILED, "the installer's check found a problem:\n"
                      + (check.stdout or check.stderr)[-1200:])
    r.done("PC", OK, f"on main {after[:8] or 'newest'}; services restarted; check passed")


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
    job = (f"cd {cfg.mac_checkout} || exit 3\n"
           f"{cfg.mac_python} install/install.py --root {root} --existing update --yes --no-model\n")
    got = _runner_job(cfg, r, job)
    tail = (got.stdout or "")[-1500:]
    if "NO_RUNNER" in tail:
        return r.done("Mac", NEEDS_YOU, "the Mac's runner is not installed. Paste the runner "
                      "setup from INSTALL.md 'Updating every device' into the Mac's Terminal.")
    if got.returncode != 0 and not r.dry:
        return r.done("Mac", FAILED, "the Mac's update stopped:\n" + tail)
    r.done("Mac", OK, "code updated, apps rebuilt in place, server restarted, check passed")


# -- the iPhone --------------------------------------------------------------------

def update_iphone(cfg, r: Run) -> None:
    say("The iPhone (built and installed by the Mac)")
    if not (cfg.mac_host and cfg.iphone_build_id and cfg.iphone_device_id):
        return r.done("iPhone", SKIPPED, "no iPhone set in config.yaml (update.iphone_*)")
    job = (f"cd {cfg.mac_checkout}/MACalendar-iOS || exit 3\n"
           "xcodebuild -project MACalendar-iOS.xcodeproj -scheme MACalendar-iOS "
           f"-configuration Debug -destination id={cfg.iphone_build_id} "
           "-derivedDataPath /tmp/mc-update-dd -allowProvisioningUpdates clean build "
           "> /tmp/mc-update-build.log 2>&1 || { grep -m5 'error:' /tmp/mc-update-build.log; "
           "echo BUILD_FAILED; exit 4; }\n"
           "echo BUILD_OK\n"
           "xcrun devicectl device install app --device "
           f"{cfg.iphone_device_id} /tmp/mc-update-dd/Build/Products/Debug-iphoneos/"
           "MACalendar-iOS.app > /tmp/mc-update-install.log 2>&1 "
           "|| { grep -m2 -i 'error' /tmp/mc-update-install.log; echo INSTALL_FAILED; exit 5; }\n"
           "echo INSTALL_OK\n")
    got = _runner_job(cfg, r, job)
    out = got.stdout or ""
    if "INSTALL_OK" in out or r.dry:
        return r.done("iPhone", OK, "built and installed")
    if "BUILD_FAILED" in out:
        return r.done("iPhone", FAILED, "the app did not build:\n" + out[-1200:])
    if "INSTALL_FAILED" in out:
        return r.done("iPhone", NEEDS_YOU, "the phone could not be reached. Unlock it, keep it "
                      "near the Mac on the same Wi-Fi, then run Update again with --only iphone.")
    r.done("iPhone", FAILED, out[-800:] or "the Mac did not answer")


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
    return 1 if any(s == FAILED for _, s, _ in r.results) else 0


DESKTOP = """[Desktop Entry]
Type=Application
Name=Update MACalendar
Comment=Update MACalendar on this computer, the Mac and the iPhone
Exec={exec}
Icon={repo}/assistant/calendar_ui/icons/refresh.svg
Terminal=false
Categories=Utility;
"""

#: How each terminal is told to run one program. They do not agree: Ptyxis
#: (Ubuntu's default since 25.04, and what x-terminal-emulator points to
#: there) has no `-e`, so a shortcut written as `x-terminal-emulator -e …`
#: opened nothing. The first one installed wins.
TERMINALS = (("ptyxis", "ptyxis -x"), ("gnome-terminal", "gnome-terminal --"),
             ("konsole", "konsole -e"), ("x-terminal-emulator", "x-terminal-emulator -e"),
             ("xterm", "xterm -e"))

LAUNCHER = """#!/usr/bin/env bash
# Written by `python -m assistant.host.update_all --install-shortcut`.
cd {repo} || exit 1
./.venv/bin/python -m assistant.host.update_all
read -rp 'Press Enter to close.' _
"""


def terminal_command(which=None) -> str:
    """The terminal and its run-one-program flag. `which` is shutil.which,
    injectable for tests."""
    import shutil
    which = which or shutil.which
    for name, form in TERMINALS:
        if which(name):
            return form
    raise RuntimeError("no terminal found (ptyxis, gnome-terminal, konsole, xterm)")


def install_shortcut(which=None) -> pathlib.Path:
    """The "Update MACalendar" icon in the app menu (Linux), and the small
    script it runs. Both are written outside the repo, so the machine's paths
    never enter it; the script means the shortcut needs no nested quoting."""
    home = pathlib.Path.home()
    script = home / ".local/share/macalendar/update.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(LAUNCHER.format(repo=shlex.quote(str(REPO))))
    script.chmod(0o755)
    path = home / ".local/share/applications/macalendar-update.desktop"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DESKTOP.format(repo=REPO, exec=f"{terminal_command(which)} {script}"))
    path.chmod(0o755)
    return path


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Update MACalendar on every device.")
    p.add_argument("--only", default="pc,mac,iphone", help="pc,mac,iphone (any of them)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--install-shortcut", action="store_true")
    a = p.parse_args(argv)
    if a.install_shortcut:
        print(f"Installed {install_shortcut()}")
        return 0
    from assistant.config import load_config
    cfg = load_config().update
    want = {x.strip() for x in a.only.split(",")}
    unknown = want - {"pc", "mac", "iphone"}
    if unknown:
        p.error("--only takes pc, mac and iphone")
    r = Run(a.dry_run)
    if "pc" in want:
        update_pc(r)
    if "mac" in want:
        update_mac(cfg, r)
    if "iphone" in want:
        if any(d == "Mac" and s in (FAILED, NEEDS_YOU) for d, s, _ in r.results):
            r.done("iPhone", SKIPPED, "the Mac step did not finish; the phone is built by the Mac")
        else:
            update_iphone(cfg, r)
    return summary(r)


if __name__ == "__main__":
    sys.exit(main())
