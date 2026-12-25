"""CI runs the suite on several machines at once (2026-12-05: on one it took
12 of a run's 13-15 minutes), and since 2026-12-19 as one check per device
slice (core, desktop UI, phone, mac). The split must still run every test
exactly once, and each device's install gate must name checks that exist."""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _collected(shard: str | None) -> set[str]:
    env = {k: v for k, v in os.environ.items() if k != "MACALENDAR_SHARD"}
    if shard:
        env["MACALENDAR_SHARD"] = shard
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "--collect-only", "-p", "no:cacheprovider",
                          "tests/unit/test_ios_playground.py", "tests/unit/test_artifact_claims.py"],
                         cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
    return {line for line in out.splitlines() if "::" in line}


def test_the_shards_together_are_the_whole_suite_once():
    whole = _collected(None)
    parts = [_collected(f"{i}/3") for i in (1, 2, 3)]
    assert set().union(*parts) == whole, "a test no shard runs"
    assert sum(len(p) for p in parts) == len(whole), "a test two shards run"
    assert all(parts), "an empty shard"


def _workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))


def test_each_device_slice_is_its_own_check():
    jobs = _workflow()["jobs"]
    for job, part in (("core", "core"), ("ui", "ui"), ("phone", "phone"), ("mac", "mac")):
        envs = [st.get("env", {}) for st in jobs[job]["steps"]]
        assert any(e.get("PART") == part for e in envs), f"{job} must run PART={part}"
    for job in ("core", "ui"):
        n = len(jobs[job]["strategy"]["matrix"]["shard"])
        envs = [st.get("env", {}) for st in jobs[job]["steps"]]
        assert any(e.get("SHARD") == f"${{{{ matrix.shard }}}}/{n}" for e in envs), \
            f"{job}: SHARD's N must equal the matrix size, or tests are skipped or run twice"
        assert jobs[job]["strategy"]["fail-fast"] is False, "one red shard must not hide the others"
    assert jobs["phone"]["runs-on"].startswith("macos") and jobs["mac"]["runs-on"].startswith("macos"), \
        "the phone's and the Mac's tests skip off macOS"


def test_one_off_checks_run_once_and_nothing_filters_the_whole_workflow():
    wf = _workflow()
    steps = " ".join(st.get("run", "") for st in wf["jobs"]["checks"]["steps"])
    for cmd in ("ruff check .", "gen_api_reference", "assistant.cli doctor", "assistant-cli endpoints"):
        assert cmd in steps, f"{cmd} belongs in the checks job"
    others = " ".join(st.get("run", "") for j, job in wf["jobs"].items() if j != "checks"
                      for st in job["steps"])
    assert "ruff check" not in others, "lint once, not per shard"
    trig = wf[True] if True in wf else wf["on"]    # yaml reads a bare `on:` as True
    for event in trig.values() or []:
        assert not (isinstance(event, dict) and ("paths" in event or "paths-ignore" in event)), \
            "a workflow skipped by paths leaves its checks pending for ever: filter jobs instead"


def test_the_install_gate_names_checks_the_workflow_has():
    from assistant.host.ci_gate import REQUIRED
    names = set()
    for job in _workflow()["jobs"].values():
        names.add(re.sub(r" \(\$\{\{.*", "", job.get("name", "")))
    for device, checks in REQUIRED.items():
        for check in checks:
            assert check in names, f"{device} waits on {check!r}, which no job is called"


def test_the_runner_deals_qt_files_out_and_knows_its_parts():
    runner = (ROOT / "scripts/run_tests.sh").read_text(encoding="utf-8")
    assert 'MACALENDAR_SHARD="$SHARD"' in runner and "k % n" in runner, "Qt files dealt out too"
    for part in ("core", "ui", "phone", "mac"):
        assert part in runner.split("case \"$PART\" in", 1)[1].split("esac", 1)[0]


def test_a_job_no_machine_picked_up_is_run_again_and_a_real_failure_is_not():
    """2026-12-22: macOS jobs cancelled before their first step for want of a
    GitHub machine left main red and the phone's install waiting."""
    wf = yaml.safe_load((ROOT / ".github/workflows/rerun-no-machine.yml").read_text(encoding="utf-8"))
    trig = wf[True] if True in wf else wf["on"]
    assert trig["workflow_run"]["workflows"] == [_workflow()["name"]], "it must watch the Tests workflow by its name"
    assert wf["permissions"] == {"actions": "write"}
    script = wf["jobs"]["rerun"]["steps"][0]["run"]
    assert '(.steps | length) == 0' in script, "only jobs that never started"
    assert 'if [ "$failed" -gt 0 ]' in script and "exit 0" in script, "a real failure is never rerun"
    assert 'ATTEMPT" -ge 4' in script, "a cap, or a run that never gets a machine loops"
    assert script.rstrip().endswith('gh run rerun "$RUN" --failed -R "$REPO"')


def test_only_the_newest_commit_of_a_branch_is_checked():
    """2026-12-25: twenty runs of commits already passed by held the Mac machines,
    and each one cancelled was run again."""
    wf = _workflow()
    assert wf["concurrency"]["cancel-in-progress"] is True
    group = wf["concurrency"]["group"]
    assert "github.event_name" in group, "a push to dev and the PR from dev do not cancel each other"
    rerun = (ROOT / ".github/workflows/rerun-no-machine.yml").read_text(encoding="utf-8")
    assert '"$newest" != "$SHA"' in rerun


def test_the_simulator_launch_runs_only_when_the_phone_changed():
    job = _workflow()["jobs"]["phone-launch"]
    assert job["if"].startswith("(needs.changes.outputs.ios == 'true' || github.event_name == 'workflow_dispatch') && ")


def test_dev_then_main_the_mac_machines_run_once_per_merge_and_main_comes_from_dev():
    """Gil, 2026-12-22: the devices run dev; main moves only by a PR from dev with
    every check green. A PR into dev runs the Linux checks only: the macOS jobs (the
    scarce machines) run on the push to dev, which gates the devices, and on the PR
    into main."""
    w = _workflow()
    on = w.get("on", w.get(True))
    assert on["push"]["branches"] == ["main", "dev"] and on["pull_request"]["branches"] == ["main", "dev"]
    mac_if = "github.event_name != 'pull_request' || github.base_ref == 'main'"
    for name in ("phone", "mac"):
        assert w["jobs"][name]["if"] == mac_if, name
    assert w["jobs"]["phone-launch"]["if"].endswith(f"({mac_if})")
    for name in ("checks", "core", "ui"):
        assert "if" not in w["jobs"][name], name                  # every PR, either branch
    gate = w["jobs"]["from-dev"]
    assert gate["name"] == "from dev" and gate["if"] == "github.event_name == 'pull_request' && github.base_ref == 'main'"
    assert '"${{ github.head_ref }}" != "dev"' in gate["steps"][0]["run"]
