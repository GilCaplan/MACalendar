"""Each device moves to main on its own when ITS checks pass, controlled from
the PC (2026-12-19). One codebase; only the timing differs per device."""
from __future__ import annotations

import json

import pytest

from assistant.host import auto_update as au
from assistant.host import ci_gate
from assistant.host import update_all as ua

HEAD = "a" * 40
NEWER = "b" * 40


@pytest.fixture(autouse=True)
def _fresh_state(monkeypatch):
    monkeypatch.setattr(au, "_this_checkout", lambda: "")    # not the real checkout's HEAD
    au.state_path().unlink(missing_ok=True)
    yield
    au.state_path().unlink(missing_ok=True)


class World:
    """The gate, the update steps and the notifier, recorded."""

    def __init__(self, verdicts=None, results=None, busy=False):
        self.verdicts = verdicts or {}
        self.results = results or {}
        self.steps, self.notes = [], []
        self.is_busy = busy

    def gate(self, device, sha):
        return self.verdicts.get(device, (ci_gate.GREEN, []))

    def step(self, device, sha):
        self.steps.append((device, sha))
        return self.results.get(device, (ua.OK, "done"))

    def notify(self, title, body):
        self.notes.append((title, body))

    def run(self, state, head=HEAD):
        return au.tick(state, head, gate=self.gate, step=self.step, busy=lambda: self.is_busy,
                       notify=self.notify)


def test_green_everywhere_updates_every_device_once():
    w = World()
    state = w.run(au.load())
    assert [d for d, _ in w.steps] == ["pc", "mac", "iphone"]
    assert all(state[d]["installed"] == HEAD for d in au.DEVICES)
    w.run(state)
    assert len(w.steps) == 3, "a device already on main is left alone"


def test_a_red_mac_check_holds_only_the_mac():
    w = World(verdicts={"mac": (ci_gate.RED, ["mac: failure"])})
    state = w.run(au.load())
    assert [d for d, _ in w.steps] == ["pc", "iphone"]
    assert state["mac"]["installed"] == "" and "red" in state["mac"]["result"]
    assert any("Mac stays put" in t for t, _ in w.notes)


@pytest.mark.parametrize("verdict", [ci_gate.PENDING, ci_gate.UNKNOWN])
def test_checks_running_or_unreadable_mean_wait_silently(verdict):
    """Fails CLOSED: the manual Update goes on when it cannot read the checks,
    but nothing is installed automatically on a guess."""
    w = World(verdicts={d: (verdict, ["x"]) for d in au.DEVICES})
    state = w.run(au.load())
    assert w.steps == [] and w.notes == []
    assert all(state[d]["result"].startswith("waiting") for d in au.DEVICES)


def test_the_pc_waits_while_it_is_being_used():
    w = World(busy=True)
    state = w.run(au.load())
    assert [d for d, _ in w.steps] == ["mac", "iphone"]
    assert state["pc"]["result"] == "waiting: in use"


def test_a_paused_device_is_not_touched():
    state = au.load()
    state["iphone"]["paused"] = True
    w = World()
    w.run(state)
    assert "iphone" not in [d for d, _ in w.steps]


def test_a_failing_commit_is_tried_three_times_then_left_until_main_moves():
    w = World(results={"mac": (ua.FAILED, "build broke")})
    state = au.load()
    for _ in range(5):
        state = w.run(state)
    assert [d for d, _ in w.steps].count("mac") == au.MAX_TRIES
    assert state["mac"]["result"] == "gave up"
    w.run(state, head=NEWER)
    assert [d for d, _ in w.steps].count("mac") == au.MAX_TRIES + 1, "a newer main is tried again"


def test_an_unreachable_device_is_retried_without_counting_and_said_once():
    w = World(results={"iphone": (ua.NEEDS_YOU, "the Mac cannot see the iPhone right now")})
    state = au.load()
    for _ in range(4):
        state = w.run(state)
    assert [d for d, _ in w.steps].count("iphone") == 4
    assert state["iphone"]["tries"] == 0
    assert sum("iPhone needs you" in t for t, _ in w.notes) == 1, "one notification, not one a round"


def test_the_pc_is_updated_to_the_commit_whose_checks_were_read(monkeypatch):
    """main may move between reading the checks and updating: the PC
    fast-forwards to the checked commit, not to whatever main is now."""
    calls = []
    monkeypatch.setattr(ua, "update_pc", lambda r, target="", branch="main": calls.append(target)
                        or r.done("PC", ua.OK, "x"))
    assert au._run_step("pc", HEAD, cfg=None) == (ua.OK, "x")
    assert calls == [HEAD]


def test_state_survives_a_round_trip_and_lives_where_conftest_points(tmp_path):
    state = au.load()
    state["mac"]["paused"] = True
    au.save(state)
    assert au.state_path().name == "auto_update.json"
    assert json.loads(au.state_path().read_text())["mac"]["paused"] is True
    assert au.load()["mac"]["paused"] is True


def test_pause_and_resume_from_the_command_line(monkeypatch):
    monkeypatch.setattr(au, "main_head", lambda **_: HEAD)
    au.main(["pause", "iphone"])
    assert au.load()["iphone"]["paused"] and not au.load()["mac"]["paused"]
    au.main(["resume", "all"])
    assert not any(au.load()[d]["paused"] for d in au.DEVICES)


def test_the_timer_runs_a_tick_every_15_minutes(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_SYSTEMD_USER_DIR", str(tmp_path))
    ran = []
    au.install(systemctl=lambda cmd, check: ran.append(" ".join(cmd)))
    service = (tmp_path / f"{au.UNIT}.service").read_text()
    timer = (tmp_path / f"{au.UNIT}.timer").read_text()
    assert "-m assistant.host.auto_update tick" in service and ".venv/bin/python" in service
    assert "OnUnitActiveSec=15min" in timer
    assert any("enable --now" in c for c in ran)
    au.uninstall(systemctl=lambda cmd, check: ran.append(" ".join(cmd)))
    assert not list(tmp_path.iterdir())


def test_adopt_records_main_without_updating(monkeypatch):
    monkeypatch.setattr(au, "main_head", lambda **_: HEAD)
    au.main(["adopt", "mac"])
    assert au.load()["mac"]["installed"] == HEAD and au.load()["iphone"]["installed"] == ""
    w = World()
    w.run(au.load())
    assert "mac" not in [d for d, _ in w.steps]


def test_the_pc_starts_on_what_its_checkout_runs(monkeypatch):
    monkeypatch.setattr(au, "_this_checkout", lambda: HEAD)
    w = World()
    w.run(au.load())
    assert "pc" not in [d for d, _ in w.steps]


def test_the_newest_commit_is_read_again_only_when_the_page_allows_it(monkeypatch):
    """Settings ▸ Server asked GitHub on every open (1-2 s): the page takes an
    answer a minute old; a round deciding what to install never does."""
    reads = []
    monkeypatch.setattr(au, "_heads", {})
    monkeypatch.setattr(au, "_read_head", lambda b: reads.append(b) or "abc123")
    assert au.main_head("dev", fresh=60) == "abc123"
    assert au.main_head("dev", fresh=60) == "abc123"
    assert reads == ["dev"]
    au.main_head("dev")
    assert reads == ["dev", "dev"]
