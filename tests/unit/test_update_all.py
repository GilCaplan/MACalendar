"""Update everything (TASKS 77): each device ends OK, SKIPPED, NEEDS YOU or
FAILED with what to do, and nothing runs for real here (commands are faked)."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from assistant.host import update_all as ua


def _cfg(**kw):
    base = dict(mac_host="me@mac", mac_key="~/.ssh/k", mac_checkout="~/P/MACalendar",
                mac_python="python3.11", iphone_build_id="UDID", iphone_device_id="DEV")
    base.update(kw)
    return SimpleNamespace(**base)


class Fake(ua.Run):
    """Answers each command by the first matching rule: (substring, rc, stdout)."""
    def __init__(self, rules):
        super().__init__(dry=False)
        self.rules, self.cmds = rules, []

    def sh(self, cmd, *, cwd=None, timeout=900):
        line = " ".join(str(c) for c in cmd)
        self.cmds.append(line)
        for needle, rc, out in self.rules:
            if needle in line:
                return subprocess.CompletedProcess(cmd, rc, out, "")
        return subprocess.CompletedProcess(cmd, 0, "", "")


def test_the_pc_refuses_to_move_a_checkout_that_is_not_on_main():
    r = Fake([("rev-parse --abbrev-ref", 0, "task/x\n")])
    ua.update_pc(r)
    assert r.results[-1][:2] == ("PC", ua.NEEDS_YOU)
    assert not any("merge --ff-only" in c for c in r.cmds)


def test_the_pc_stops_without_changing_anything_when_main_cannot_fast_forward():
    r = Fake([("rev-parse --abbrev-ref", 0, "main\n"), ("merge --ff-only", 1, "")])
    ua.update_pc(r)
    assert r.results[-1][1] == ua.NEEDS_YOU
    assert not any("systemctl --user restart" in c for c in r.cmds)


def test_the_pc_restarts_only_running_services_and_refreshes_packages_on_change(monkeypatch):
    monkeypatch.setattr(ua, "find_uv", lambda: None)
    r = Fake([("rev-parse --abbrev-ref", 0, "main\n"), ("rev-parse HEAD", 0, "abc\n"),
              ("diff --name-only", 0, "pyproject.toml\n"),
              ("is-active macalendar-brain", 0, "active\n"), ("is-active jude", 0, "inactive\n")])
    # before == after would skip the diff: make HEAD differ on the second call
    heads = iter(["aaa\n", "bbb\n"])
    orig = r.sh

    def sh(cmd, **kw):
        if "rev-parse HEAD" in " ".join(map(str, cmd)):
            return subprocess.CompletedProcess(cmd, 0, next(heads), "")
        return orig(cmd, **kw)
    r.sh = sh
    ua.update_pc(r)
    assert any("pip install" in c for c in r.cmds)
    assert any("restart macalendar-brain" in c for c in r.cmds)
    assert not any("restart jude" in c for c in r.cmds)
    assert r.results[-1][1] == ua.OK


def test_an_unreachable_mac_says_what_to_do_and_skips_the_phone():
    r = Fake([("echo ok", 255, "")])
    ua.update_mac(_cfg(), r)
    assert r.results[-1][:2] == ("Mac", ua.NEEDS_YOU) and "Tailscale" in r.results[-1][2]


def test_a_missing_runner_is_named():
    r = Fake([("NO_RUNNER", 9, "NO_RUNNER\n")])
    ua.update_mac(_cfg(), r)
    assert r.results[-1][1] == ua.NEEDS_YOU and "runner" in r.results[-1][2]


def test_a_phone_out_of_reach_needs_you_not_a_failure():
    r = Fake([("devicectl", 5, "BUILD_OK\nINSTALL_FAILED\n")])
    ua.update_iphone(_cfg(), r)
    assert r.results[-1][:2] == ("iPhone", ua.NEEDS_YOU) and "Unlock" in r.results[-1][2]


def test_xcode_waiting_on_an_unreachable_phone_is_not_a_build_failure():
    # 2026-12-05, the exact words: the code built everywhere else; the phone was away
    said = ("BUILDING_AT bca680e8\nxcodebuild: error: Timed out waiting for all destinations matching "
            "the provided destination specifier to become available\n\t\t{ platform:iOS, "
            "error:The developer disk image could not be mounted on this device. }\nBUILD_FAILED\n")
    r = Fake([("devicectl", 65, said)])
    ua.update_iphone(_cfg(), r)
    assert r.results[-1][:2] == ("iPhone", ua.NEEDS_YOU) and "Unlock" in r.results[-1][2]


def test_a_real_compile_error_is_still_a_failure():
    r = Fake([("devicectl", 65, "error: cannot find 'x' in scope\nBUILD_FAILED\n")])
    ua.update_iphone(_cfg(), r)
    assert r.results[-1][:2] == ("iPhone", ua.FAILED)


def test_a_device_not_configured_is_skipped():
    r = Fake([])
    ua.update_mac(_cfg(mac_host=""), r)
    ua.update_iphone(_cfg(iphone_build_id=""), r)
    assert [s for _, s, _ in r.results] == [ua.SKIPPED, ua.SKIPPED]


def test_the_summary_exit_code_says_failed_needs_you_or_fine(capsys):
    """1 failed, 2 needs you, 0 fine: the background run opens the log on
    anything but 0, because then there is something to read."""
    r = ua.Run(dry=True)
    r.results = [("PC", ua.OK, "x")]
    assert ua.summary(r) == 0
    r.results.append(("iPhone", ua.NEEDS_YOU, "unlock"))
    assert ua.summary(r) == 2
    assert "Needs you: iPhone" in capsys.readouterr().out
    r.results.append(("Mac", ua.FAILED, "boom"))
    assert ua.summary(r) == 1


def test_the_pc_shortcut_runs_in_the_background_with_no_terminal(tmp_path, monkeypatch):
    monkeypatch.setattr(ua.pathlib.Path, "home", lambda: tmp_path)
    (tmp_path / "Desktop").mkdir()
    path = ua.install_shortcut()
    script = tmp_path / ".local/share/macalendar/update.sh"
    entry = path.read_text()
    assert path.is_relative_to(tmp_path)
    assert f"Exec={script}" in entry and "Terminal=false" in entry
    assert "--background" in script.read_text()
    assert (tmp_path / "Desktop/macalendar-update.desktop").read_text() == entry


class _Notes:
    def __init__(self, monkeypatch, tmp_path):
        self.sent, self.opened = [], []
        monkeypatch.setattr(ua, "log_path", lambda: tmp_path / "update.log")
        monkeypatch.setattr(ua, "notify", lambda t, b: self.sent.append((t, b)))
        monkeypatch.setattr(ua, "open_file", lambda p: self.opened.append(p))


def _ran(*results):
    r = ua.Run(dry=True)
    r.results = list(results)
    return r


def test_a_clean_background_run_only_notifies(tmp_path, monkeypatch):
    n = _Notes(monkeypatch, tmp_path)

    def run():
        print("step output")
        return _ran(("PC", ua.OK, "x"), ("Mac", ua.OK, "y")), 0
    assert ua.run_in_background(run) == 0
    assert n.sent[0][0] == "Updating MACalendar"
    assert n.sent[-1] == ("MACalendar is up to date",
                          "PC OK · Mac OK. Reopen open MACalendar windows.")
    assert not n.opened and "step output" in (tmp_path / "update.log").read_text()


def test_a_background_run_that_needs_you_opens_the_log(tmp_path, monkeypatch):
    n = _Notes(monkeypatch, tmp_path)
    assert ua.run_in_background(lambda: (_ran(("iPhone", ua.NEEDS_YOU, "unlock")), 2)) == 2
    assert n.sent[-1][0] == "MACalendar update needs you"
    assert n.opened == [tmp_path / "update.log"]


def test_a_crash_in_the_background_is_said_not_swallowed(tmp_path, monkeypatch):
    n = _Notes(monkeypatch, tmp_path)

    def run():
        raise RuntimeError("no config")
    assert ua.run_in_background(run) == 1
    assert "no config" in (tmp_path / "update.log").read_text() and n.opened


def test_a_second_click_while_one_runs_does_not_start_another(tmp_path, monkeypatch):
    import fcntl
    n = _Notes(monkeypatch, tmp_path)
    held = open(tmp_path / "update.lock", "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    ran = []
    assert ua.run_in_background(lambda: ran.append(1)) == 0
    assert not ran and n.sent == [("MACalendar update", "An update is already running.")]


def test_the_mac_applet_starts_the_update_detached():
    src = ua.MAC_APPLET.format(repo="CHECKOUT")
    assert "--background" in src and "nohup" in src and src.rstrip().endswith('&"')


@pytest.mark.parametrize("only", ["pc,cloud", "everything"])
def test_unknown_devices_are_refused(only):
    with pytest.raises(SystemExit):
        ua.main(["--only", only, "--dry-run"])


def test_the_pc_checklist_says_to_reopen_the_windows():
    """Only the services restart; an open calendar or thinking card keeps the
    old code until it is reopened (CLAUDE.md: the API reloads itself, nothing else does)."""
    assert "reopen" in ua.CHECKS["PC"]


def test_on_the_mac_it_updates_that_mac_and_builds_the_phone_here(monkeypatch):
    """No SSH and no runner on the Mac itself: the shortcut already runs in
    the logged-in session signing needs."""
    r = Fake([("devicectl", 0, "BUILD_OK\nINSTALL_OK\n")])
    monkeypatch.setattr(ua, "server_up_here", lambda: True)
    ua.update_this_mac(r)
    ua.update_iphone(_cfg(mac_host=""), r, local=True)
    assert [s for _, s, _ in r.results] == [ua.OK, ua.OK]
    assert any("--existing update" in c for c in r.cmds)
    assert not any(c.startswith("ssh ") for c in r.cmds)


def test_the_mac_default_is_this_mac_and_the_phone(monkeypatch, capsys):
    monkeypatch.setattr(ua.sys, "platform", "darwin")
    calls = []
    monkeypatch.setattr(ua, "update_this_mac", lambda r: calls.append("mac") or r.done("Mac", ua.OK, "x"))
    monkeypatch.setattr(ua, "update_iphone", lambda cfg, r, local=False: calls.append(("iphone", local))
                        or r.done("iPhone", ua.OK, "x"))
    monkeypatch.setattr(ua, "update_pc", lambda r: calls.append("pc"))
    assert ua.main(["--dry-run"]) == 0
    assert calls == ["mac", ("iphone", True)]


def _run_job(tmp_path, fake_xcodebuild: str, fake_xcrun: str = "exit 0", device: str = "D",
             fake_git: str = 'if [ "$1" = rev-parse ]; then echo abc1234; fi; exit 0'):
    """The iPhone job for real, with fake xcodebuild / xcrun / git on PATH."""
    import os
    import stat
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (tmp_path / "MACalendar-iOS").mkdir()
    for name, body in (("xcodebuild", fake_xcodebuild), ("xcrun", fake_xcrun), ("git", fake_git)):
        f = bin_ / name
        f.write_text("#!/bin/bash\n" + body + "\n")
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    job = ua.iphone_job(str(tmp_path), "B", device, idle_limit=2, tick=1)
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}")
    return subprocess.run(["bash", "-c", job], capture_output=True, text=True, env=env, timeout=60)


def test_a_build_that_goes_silent_is_killed_and_retried_once(tmp_path):
    """2026-11-30: xcodebuild sat 20 min with an empty log; the update waited."""
    flag = tmp_path / "ran-once"
    got = _run_job(tmp_path, f'if [ -f {flag} ]; then echo compiling; exit 0; fi; touch {flag}; sleep 30')
    assert "BUILD_STALLED_RETRYING" in got.stdout and "INSTALL_OK" in got.stdout


def test_a_build_that_stalls_twice_stops_and_says_so(tmp_path):
    got = _run_job(tmp_path, "sleep 30")
    assert got.returncode == 6 and "BUILD_STALLED" in got.stdout.splitlines()
    r = Fake([("devicectl", 6, got.stdout)])
    ua.update_iphone(_cfg(), r)
    assert r.results[-1][1] == ua.NEEDS_YOU and "Xcode" in r.results[-1][2]


def test_a_stall_then_a_real_error_is_reported_as_the_error(tmp_path):
    flag = tmp_path / "ran-once"
    got = _run_job(tmp_path, f'if [ -f {flag} ]; then echo "x.swift: error: nope"; exit 65; fi; '
                             f'touch {flag}; sleep 30')
    assert got.returncode == 4
    r = Fake([("devicectl", 4, got.stdout)])
    ua.update_iphone(_cfg(), r)
    assert r.results[-1][1] == ua.FAILED and "nope" in r.results[-1][2]


def test_a_steady_build_is_left_alone(tmp_path):
    # Output five times a second against a 2 s idle limit checked every 1 s: a
    # line a second left one late `sleep` on a busy CI runner looking like two
    # silent ticks, and the steady build was called stalled (seen on macOS CI).
    got = _run_job(tmp_path, "for i in $(seq 20); do echo step $i; sleep 0.2; done")
    assert "BUILD_STALLED" not in got.stdout and "INSTALL_OK" in got.stdout


# -- the Mac's server must ANSWER after its update (2026-11-30) ------------------
# An update reset every app's Desktop approval, the relaunched Server sat on
# macOS's question with nobody at the Mac, and the step still said "server
# restarted". Now it waits for /health and says what to click.

SAME = "  same   MACalendar Server  (com.macalendar.server): identical to the one it replaced\n"
BUILT = "  built  MACalendar Server  (com.macalendar.server)\n"


def test_the_mac_is_ok_only_when_its_server_answers():
    r = Fake([("install/install.py", 0, SAME), ("configured_port", 0, "SERVER_UP\n")])
    ua.update_mac(_cfg(), r)
    assert r.results[-1][:2] == ("Mac", ua.OK)
    assert "server answering" in r.results[-1][2] and "keep their Desktop access" in r.results[-1][2]


def test_a_mac_server_that_does_not_come_back_needs_you_and_says_what_to_click():
    r = Fake([("install/install.py", 0, BUILT), ("configured_port", 1, "SERVER_DOWN\n")])
    ua.update_mac(_cfg(), r)
    device, status, note = r.results[-1]
    assert (device, status) == ("Mac", ua.NEEDS_YOU)
    assert "click Allow" in note and "Files and Folders" in note
    assert "apps rebuilt: MACalendar Server" in note


def test_on_the_mac_itself_a_silent_server_needs_you(monkeypatch):
    monkeypatch.setattr(ua, "server_up_here", lambda: False)
    r = Fake([])
    ua.update_this_mac(r)
    assert r.results[-1][:2] == ("Mac", ua.NEEDS_YOU) and "click Allow" in r.results[-1][2]


def test_the_wait_for_the_server_keeps_asking_then_gives_up():
    answers = iter([False, False, True])
    assert ua.server_up_here(wait=5, tick=0, probe=lambda: next(answers))
    assert not ua.server_up_here(wait=0, tick=0, probe=lambda: False)


def test_the_check_reads_the_configured_port_and_has_an_end():
    job = ua.server_check_job("CHECKOUT", "./.venv/bin/python", wait=90, tick=5)
    assert "configured_port" in job and "/health" in job
    assert "seq 1 18" in job and "SERVER_DOWN" in job


def test_the_apps_note_says_rebuilt_or_unchanged():
    assert ua.apps_note(SAME) == "apps unchanged, so they keep their Desktop access"
    assert ua.apps_note(SAME + BUILT).startswith("apps rebuilt: MACalendar Server")


# -- a phone the Mac cannot see needs YOU, not a bug report (2026-11-30) --------
# The update said FAILED: "Unable to find a destination", with the phone
# listed as unavailable on the Mac. Nothing was broken; the phone was away.

PHONE = "70FC0000-TEST-0000-0000-000000000000"
LISTING = ("cat <<'L'\nName  Hostname  Identifier  State  Model\n"
           f"phone  phone.local  {PHONE}  unavailable  iPhone\nL")


def test_an_unavailable_phone_is_said_before_any_build(tmp_path):
    built = tmp_path / "built"
    got = _run_job(tmp_path, f"touch {built}; exit 0", fake_xcrun=LISTING, device=PHONE)
    assert got.returncode == 10 and "PHONE_AWAY" in got.stdout.splitlines()
    assert not built.exists(), "no build is started for a phone that is not there"


def test_xcode_not_finding_the_phone_is_the_same_answer(tmp_path):
    got = _run_job(tmp_path, 'echo "xcodebuild: error: Unable to find a destination matching '
                             'the provided destination specifier:"; exit 70', device=PHONE)
    assert got.returncode == 10 and "PHONE_AWAY" in got.stdout.splitlines()
    assert "BUILD_FAILED" not in got.stdout


def test_a_phone_that_is_there_is_built(tmp_path):
    listing = LISTING.replace("unavailable", "available (paired)")
    got = _run_job(tmp_path, "echo compiling; exit 0", fake_xcrun=listing, device=PHONE)
    assert "INSTALL_OK" in got.stdout and "PHONE_AWAY" not in got.stdout


def test_a_phone_away_needs_you_with_what_to_do():
    r = Fake([("devicectl", 10, "PHONE_AWAY\n")])
    ua.update_iphone(_cfg(), r)
    device, status, note = r.results[-1]
    assert (device, status) == ("iPhone", ua.NEEDS_YOU)
    assert "Unlock" in note and "--only iphone" in note


def test_the_iphone_is_built_from_main_as_it_is_now():
    """--only iphone once built the Mac's stale checkout and reinstalled a crash already fixed on main."""
    from assistant.host import update_all
    job = update_all.iphone_job("/x/MACalendar", "build-id", "device-id")
    assert job.index("git merge --ff-only -q origin/main") < job.index("xcodebuild")
    assert "CODE_BEHIND" in job and "BUILDING_AT" in job


def test_a_mac_checkout_that_cannot_reach_main_builds_nothing(tmp_path):
    got = _run_job(tmp_path, "echo SHOULD_NOT_BUILD", fake_git='[ "$1" = merge ] && exit 1; exit 0')
    assert "CODE_BEHIND" in got.stdout and "SHOULD_NOT_BUILD" not in got.stdout and got.returncode == 7


def test_with_uv_the_pc_refreshes_packages_from_the_lock(monkeypatch):
    """A changed uv.lock alone is a package change, and uv installs exactly it."""
    monkeypatch.setattr(ua, "find_uv", lambda: "/opt/uv/uv")
    r = Fake([("rev-parse --abbrev-ref", 0, "main\n"), ("diff --name-only", 0, "uv.lock\n")])
    heads = iter(["aaa\n", "bbb\n"])
    orig = r.sh

    def sh(cmd, **kw):
        if "rev-parse HEAD" in " ".join(map(str, cmd)):
            return subprocess.CompletedProcess(cmd, 0, next(heads), "")
        return orig(cmd, **kw)
    r.sh = sh
    ua.update_pc(r)
    assert any("/opt/uv/uv sync -q --frozen --inexact --extra nlp" in c for c in r.cmds)
    assert not any("pip install" in c for c in r.cmds)


def test_the_mac_paths_are_one_shell_word_each():
    """config.yaml can be changed from another device, and these paths go into
    scripts run on the Mac (code review, 2026-12-20): each is quoted, with a
    leading "~/" left outside the quotes so the shell still expands it."""
    from assistant.host import update_all as ua
    assert ua.sh_path("~/MACalendar/MACalendar") == "~/MACalendar/MACalendar"
    assert ua.sh_path("~/My Code/x; rm -rf ~") == "~/'My Code/x; rm -rf ~'"
    assert ua.sh_path("/tmp; touch pwned") == "'/tmp; touch pwned'"
    job = ua.server_check_job("/tmp; touch pwned", "python3; id")
    assert "cd '/tmp; touch pwned' || exit 3" in job and "P=$('python3; id' -c" in job
    job = ua.iphone_job("/x; id", "B; id", "D")
    assert "cd '/x; id' || exit 3" in job and "cd '/x; id'/MACalendar-iOS" in job
    assert "id='B; id'" in job


def test_every_device_follows_the_branch_config_names(monkeypatch):
    """Gil, 2026-12-22: the devices run dev while it is tested. `update.branch`
    names it, and the PC, the Mac and the phone build all move to that branch."""
    from types import SimpleNamespace

    from assistant.host import update_all as ua
    assert ua.branch_of(SimpleNamespace(branch="dev")) == "dev" and ua.branch_of(SimpleNamespace(branch="")) == "main"
    job = ua.iphone_job("~/m", "b", "d", branch="dev")
    assert "origin/main" not in job
    r = ua.Run(dry=True)
    ua.update_pc(r, branch="dev")
    assert r.results[-1][2].startswith("on dev")


def test_a_clone_made_of_main_alone_still_moves_to_dev(tmp_path):
    """The Mac's copy was cloned single-branch, so `git fetch origin dev` left
    no origin/dev to check out and the phone build stopped at CODE_BEHIND. The
    job's own git line, run on such a clone, lands on dev's newest commit."""
    import subprocess

    from assistant.host import update_all as ua

    def git(*a, cwd=tmp_path):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd,
                              check=True, capture_output=True, text=True).stdout.strip()
    (tmp_path / "o").mkdir()
    o = tmp_path / "o"
    git("init", "-q", "-b", "main", cwd=o)
    git("commit", "-q", "--allow-empty", "-m", "one", cwd=o)
    git("clone", "-q", "--single-branch", "-b", "main", str(o), "m")
    git("checkout", "-q", "-b", "dev", cwd=o)
    git("commit", "-q", "--allow-empty", "-m", "two", cwd=o)
    line = ua.iphone_job(str(tmp_path / "m"), "b", "d", branch="dev").splitlines()[:2]
    subprocess.run(["bash", "-c", "\n".join(line)], check=True, capture_output=True)
    m = tmp_path / "m"
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=m) == "dev"
    assert git("rev-parse", "HEAD", cwd=m) == git("rev-parse", "HEAD", cwd=o)
    r = ua.Run(dry=True)
    ua.update_pc(r, branch="dev")
    assert r.results[-1][2].startswith("on dev")
