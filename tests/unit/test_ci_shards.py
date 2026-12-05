"""CI runs the suite on 4 machines at once (2026-12-05: on one it took 12 of
a run's 13-15 minutes). The split must still run every test exactly once."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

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


def test_ci_runs_four_shards_and_the_one_off_checks_once():
    wf = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    assert "shard: [1, 2, 3, 4]" in wf and "SHARD: ${{ matrix.shard }}/4" in wf
    assert "fail-fast: false" in wf, "one red shard must not hide the others' answers"
    assert wf.count("if: matrix.shard == 1") == 4, "lint, docs and the two CLI checks: once, not four times"
    runner = (ROOT / "scripts/run_tests.sh").read_text(encoding="utf-8")
    assert 'MACALENDAR_SHARD="$SHARD"' in runner and "k % n" in runner, "Qt files dealt out too"
