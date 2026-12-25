"""Each device installs only when main's checks for IT are green (2026-12-19):
the phone waits on checks + core + phone + phone launch, the Mac and the PC on the desktop UI
too, and nobody installs past a red core."""
from __future__ import annotations

from assistant.host import ci_gate
from assistant.host import update_all as ua


def run(name, conclusion="success", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion}


ALL_GREEN = [run("checks"), run("core (1/2)"), run("core (2/2)"), run("desktop UI (1/3)"),
             run("desktop UI (2/3)"), run("desktop UI (3/3)"), run("phone"), run("phone launch"), run("mac"),
             run("changes")]


def test_all_green_lets_every_device_install():
    for device in ci_gate.REQUIRED:
        assert ci_gate.verdict(device, ALL_GREEN)[0] == ci_gate.GREEN


def test_a_red_mac_check_does_not_hold_the_phone_back():
    runs = [r if r["name"] != "mac" else run("mac", "failure") for r in ALL_GREEN]
    assert ci_gate.verdict("iphone", runs)[0] == ci_gate.GREEN
    state, why = ci_gate.verdict("mac", runs)
    assert state == ci_gate.RED and why == ["mac: failure"]


def test_a_red_core_shard_holds_every_device_back():
    runs = [r if r["name"] != "core (2/2)" else run("core (2/2)", "failure") for r in ALL_GREEN]
    assert {ci_gate.verdict(d, runs)[0] for d in ci_gate.REQUIRED} == {ci_gate.RED}


def test_running_or_missing_is_pending_and_red_outranks_it():
    running = [r if r["name"] != "phone" else run("phone", None, "in_progress") for r in ALL_GREEN]
    assert ci_gate.verdict("iphone", running)[0] == ci_gate.PENDING
    assert ci_gate.verdict("iphone", [run("checks")])[0] == ci_gate.PENDING
    both = running + [run("core (1/2)", "failure")]
    assert ci_gate.verdict("iphone", both)[0] == ci_gate.RED


def test_a_check_is_matched_by_name_not_by_prefix_of_another():
    assert not ci_gate._matches("macos thing", "mac")
    assert ci_gate._matches("core (1/2)", "core")


def test_update_all_skips_a_device_whose_checks_are_red():
    r = ua.Run(dry=False)
    assert not ua.ci_allows(r, "mac", "Mac", gate=lambda key, ref="main": (ci_gate.RED, ["mac: failure"]))
    assert r.results == [("Mac", ua.SKIPPED, r.results[0][2])]
    assert "mac: failure" in r.results[0][2] and "--skip-ci" in r.results[0][2]


def test_update_all_goes_on_when_the_checks_cannot_be_read():
    r = ua.Run(dry=False)
    assert ua.ci_allows(r, "pc", "PC", gate=lambda key, ref="main": (ci_gate.UNKNOWN, ["no gh"]))
    assert ua.ci_allows(r, "pc", "PC", gate=lambda key, ref="main": (ci_gate.GREEN, []))
    assert r.results == []


def test_a_dry_run_never_reaches_github():
    def boom(key):
        raise AssertionError("a dry run asked GitHub")
    assert ua.ci_allows(ua.Run(dry=True), "iphone", "iPhone", gate=boom)


def test_the_launch_is_its_own_check_and_a_skipped_one_passes():
    """`phone launch` runs beside `phone` (2026-12-22) and is skipped, whole,
    on a PR that does not touch the phone. "phone" must not match it."""
    red = [r if r["name"] != "phone launch" else run("phone launch", "failure") for r in ALL_GREEN]
    assert ci_gate.verdict("iphone", red) == (ci_gate.RED, ["phone launch: failure"])
    skipped = [r if r["name"] != "phone launch" else run("phone launch", "skipped") for r in ALL_GREEN]
    assert ci_gate.verdict("iphone", skipped)[0] == ci_gate.GREEN
    missing = [r for r in ALL_GREEN if r["name"] != "phone launch"]
    assert ci_gate.verdict("iphone", missing)[0] == ci_gate.PENDING


def test_asked_alone_it_reads_the_branch_the_devices_follow(monkeypatch, capsys):
    """The devices follow update.branch (dev since 2026-12-22); the command
    asked of main by name, so 'ask the same question alone' answered another."""
    from assistant.host import ci_gate, update_all
    asked = []
    monkeypatch.setattr(update_all, "branch_of", lambda cfg=None: "dev")
    monkeypatch.setattr(ci_gate, "gate", lambda device, ref="main": asked.append(ref) or (ci_gate.GREEN, []))
    assert ci_gate.main(["--device", "pc"]) == 0 and asked == ["dev"]
    assert "pc on dev: green" in capsys.readouterr().out
    ci_gate.main(["--device", "pc", "--sha", "main"])
    assert asked[-1] == "main"
