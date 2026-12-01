"""The iPhone auto-reinstall script (TASKS 66) run for real, with stand-ins
for Apple's tools on PATH: it picks the iPhone (not an iPad), is quiet until a
reinstall is due, waits for an unreachable phone, never erases its history on
a failed forced run, says so when paused, steps aside while another build
runs, and installs / uninstalls its launchd agent. No Mac needed."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "macalendar-autoreload.sh"

DEVICES = {"result": {"devices": [
    {"identifier": "IPAD-0000", "hardwareProperties": {"deviceType": "iPad", "udid": "ipad-udid"},
     "connectionProperties": {"pairingState": "paired", "tunnelState": "unavailable"}},
    {"identifier": "PHONE-1111", "hardwareProperties": {"deviceType": "iPhone", "udid": "phone-udid"},
     "connectionProperties": {"pairingState": "paired", "tunnelState": "disconnected"}}]}}


def _fake(bin_dir: pathlib.Path, name: str, body: str) -> None:
    p = bin_dir / name
    p.write_text("#!/bin/bash\n" + body)
    p.chmod(0o755)


@pytest.fixture
def mac(tmp_path):
    """A pretend Mac: a checkout with the script, fake Apple tools, a HOME."""
    home, bin_dir, calls = tmp_path / "home", tmp_path / "bin", tmp_path / "calls.log"
    repo = tmp_path / "repo"
    (repo / "MACalendar-iOS").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / SCRIPT.name).write_text(SCRIPT.read_text())
    home.mkdir()
    bin_dir.mkdir()
    (tmp_path / "devices.json").write_text(json.dumps(DEVICES))
    (tmp_path / "phone_state").write_text("available")
    (tmp_path / "build_rc").write_text("0")
    _fake(bin_dir, "xcrun", f"""
echo "xcrun $*" >> {calls}
if [ "$1 $2 $3" = "devicectl list devices" ]; then
  if [ "${{4:-}}" = "--json-output" ]; then cp {tmp_path}/devices.json "$5"; exit 0; fi
  echo "Name  Identifier  State"
  echo "iPad  IPAD-0000  unavailable"
  echo "Phone PHONE-1111 $(cat {tmp_path}/phone_state)"
  exit 0
fi
if [ "$1 $2 $3" = "devicectl device install" ]; then exit 0; fi
exit 0
""")
    _fake(bin_dir, "xcodebuild", f'echo "xcodebuild $*" >> {calls}; echo building; exit $(cat {tmp_path}/build_rc)\n')
    _fake(bin_dir, "launchctl", f'echo "launchctl $*" >> {calls}; exit 0\n')
    env = {**os.environ, "HOME": str(home), "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "MACALENDAR_AUTORELOAD_HOME": str(home / ".macalendar-autoreload"),
           "MACALENDAR_AUTORELOAD_AGENTS": str(home / "agents"),
           "MACALENDAR_AUTORELOAD_POLL": "0.1"}
    env.pop("MACALENDAR_AUTORELOAD_HOME_OVERRIDE", None)

    class Mac:
        state = home / ".macalendar-autoreload"
        script = repo / "scripts" / SCRIPT.name

        def run(self, *args, script=None):
            return subprocess.run(["bash", str(script or self.script), *args], env=env,
                                  capture_output=True, text=True, timeout=60)

        def calls(self):
            return calls.read_text() if calls.exists() else ""

        def set(self, name, value):
            (tmp_path / name).write_text(value)
    return Mac()


def _installed(mac):
    r = mac.run("install")
    assert r.returncode == 0, r.stdout + r.stderr
    return r


def test_install_picks_the_iphone_and_sets_up_the_agent(mac):
    out = _installed(mac).stdout
    conf = (mac.state / "config").read_text()
    assert 'DEVICE_ID="PHONE-1111"' in conf and 'BUILD_ID="phone-udid"' in conf      # not the iPad
    assert f'CHECKOUT="{mac.script.parent.parent}"' in conf
    plist = (mac.state.parent / "agents" / "com.macalendar.autoreload.plist").read_text()
    assert "<key>RunAtLoad</key><true/>" in plist and "<integer>3600</integer>" in plist
    assert str(mac.state / "macalendar-autoreload.sh") in plist
    assert "launchctl bootstrap" in mac.calls()
    assert "Next due:" in out and "Last good:   never" in out


def test_a_tick_reinstalls_when_due_and_is_quiet_when_not(mac):
    _installed(mac)
    r = mac.run("tick", script=mac.state / "macalendar-autoreload.sh")
    assert r.returncode == 0
    assert "-allowProvisioningUpdates" in mac.calls() and "-destination id=phone-udid" in mac.calls()
    assert "devicectl device install app --device PHONE-1111" in mac.calls()
    first = (mac.state / "last_success").read_text()
    before = mac.calls()
    assert mac.run("tick", script=mac.state / "macalendar-autoreload.sh").returncode == 0
    assert mac.calls() == before                     # not due: not even a device check
    assert (mac.state / "last_success").read_text() == first


def test_an_unreachable_phone_is_waited_for_not_built_for(mac):
    _installed(mac)
    mac.set("phone_state", "unavailable")
    r = mac.run("now")
    assert r.returncode == 10 and "not reachable" in r.stdout
    assert "xcodebuild" not in mac.calls()
    assert not (mac.state / "last_success").exists()


def test_a_failed_forced_run_keeps_the_last_good_install(mac):
    _installed(mac)
    assert mac.run("now").returncode == 0
    good = (mac.state / "last_success").read_text()
    mac.set("build_rc", "65")
    time.sleep(1)
    r = mac.run("now")
    assert r.returncode == 4 and "build failed" in r.stdout
    assert (mac.state / "last_success").read_text() == good
    assert "failed: build" in mac.run("status").stdout


def test_now_while_paused_says_so_and_does_nothing(mac):
    _installed(mac)
    mac.run("pause")
    r = mac.run("now")
    assert r.returncode == 1 and "Paused" in r.stdout
    assert "xcodebuild" not in mac.calls()
    assert mac.run("tick", script=mac.state / "macalendar-autoreload.sh").returncode == 0
    assert "xcodebuild" not in mac.calls()             # a paused agent stays quiet
    mac.run("resume")
    assert mac.run("now").returncode == 0


def test_it_steps_aside_while_the_update_runner_builds(mac):
    _installed(mac)
    (mac.state.parent / ".mc-devrun").mkdir()          # the runner is mid-build: no `done` yet
    r = mac.run("now")
    assert r.returncode == 11 and "runner is building" in r.stdout
    assert "xcodebuild" not in mac.calls()


def test_settings_are_checked_and_cannot_carry_shell(mac):
    _installed(mac)
    assert mac.run("config", "DAYS", "4").returncode == 0
    assert "DAYS=4" in (mac.state / "config").read_text()
    assert mac.run("config", "DAYS", "soon").returncode == 2
    assert mac.run("config", "NOPE", "1").returncode == 2
    r = mac.run("config", "CHECKOUT", '$(touch pwned)"')
    assert r.returncode == 2 and not (mac.state / "pwned").exists()


def test_reschedule_and_uninstall(mac):
    _installed(mac)
    assert mac.run("reschedule", "30").returncode == 0
    plist = mac.state.parent / "agents" / "com.macalendar.autoreload.plist"
    assert "<integer>1800</integer>" in plist.read_text()
    assert mac.run("uninstall").returncode == 0
    assert not plist.exists() and mac.state.exists()
    assert mac.run("uninstall", "--purge").returncode == 0
    assert not mac.state.exists()


def test_the_script_names_no_device_or_personal_path():
    text = SCRIPT.read_text()
    for bad in ("/Users/", "00008", "70FCC", "Applications/MACalendar APPs"):
        assert bad not in text
