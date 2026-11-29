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


def test_the_pc_restarts_only_running_services_and_refreshes_packages_on_change():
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


def test_a_device_not_configured_is_skipped():
    r = Fake([])
    ua.update_mac(_cfg(mac_host=""), r)
    ua.update_iphone(_cfg(iphone_build_id=""), r)
    assert [s for _, s, _ in r.results] == [ua.SKIPPED, ua.SKIPPED]


def test_the_summary_fails_only_on_a_real_failure(capsys):
    r = ua.Run(dry=True)
    r.results = [("PC", ua.OK, "x"), ("iPhone", ua.NEEDS_YOU, "unlock")]
    assert ua.summary(r) == 0
    assert "Needs you: iPhone" in capsys.readouterr().out
    r.results.append(("Mac", ua.FAILED, "boom"))
    assert ua.summary(r) == 1


def test_the_shortcut_is_written_outside_the_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(ua.pathlib.Path, "home", lambda: tmp_path)
    path = ua.install_shortcut(which=lambda n: n == "xterm")
    script = tmp_path / ".local/share/macalendar/update.sh"
    assert path.is_relative_to(tmp_path)
    assert "assistant.host.update_all" in script.read_text()
    assert f"Exec=xterm -e {script}" in path.read_text()


@pytest.mark.parametrize("installed, expect", [
    ("ptyxis", "ptyxis -x"),                   # Ubuntu 25.04+: no -e at all
    ("gnome-terminal", "gnome-terminal --"),
    ("xterm", "xterm -e"),
])
def test_the_shortcut_uses_each_terminals_own_run_flag(installed, expect):
    assert ua.terminal_command(which=lambda n: n == installed) == expect


def test_ptyxis_wins_over_its_x_terminal_emulator_alias():
    """x-terminal-emulator IS ptyxis on Ubuntu 25.04+, and `-e` there runs nothing."""
    assert ua.terminal_command(which=lambda n: n in ("ptyxis", "x-terminal-emulator")) == "ptyxis -x"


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


def test_the_mac_shortcut_is_a_desktop_command_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ua.pathlib.Path, "home", lambda: tmp_path)
    (tmp_path / "Desktop").mkdir()
    path = ua.install_mac_shortcut()
    assert path == tmp_path / "Desktop" / "Update MACalendar.command"
    assert path.stat().st_mode & 0o111 and "assistant.host.update_all" in path.read_text()
