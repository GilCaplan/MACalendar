"""Guard for tests/unit/test_series_matrix.py (item 71, the series scenario matrix).

The matrix is generated; this pins what it must cover and how it behaves:
every scenario has a test named for it, the file is green (a known bug is an
xfail(strict=True) with a reason, never a skip or a silent pass), and it only
ever touches a scratch store.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "tests" / "unit" / "test_series_matrix.py"

# scenario -> a word that must appear in at least one test function name
SCENARIOS = {
    "delete the whole series": "delete_series_all",
    "this and following, at the first occurrence": "from_first",
    "this and following, at a middle occurrence": "from_middle",
    "this and following, at the last occurrence": "from_last",
    "the only remaining occurrence": "only_remaining",
    "weekly with several recur_days": "recur_days",
    "series with a default end (Q57)": "default_end",
    "an occurrence skipped for Shabbat": "shabbat",
    "an edited exception instance": "exception",
    "the linked rolling to-do (Q61)": "rolling_todo",
    "this and previous: a range back to it (Q98)": "previous",
    "this and following edits content from that date only": "edit_leaves_the_past",
}


def _tests():
    tree = ast.parse(MATRIX.read_text())
    return [n for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]


def test_the_matrix_exists():
    assert MATRIX.exists()


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
def test_every_scenario_has_a_test(scenario):
    word = SCENARIOS[scenario]
    assert any(word in t.name for t in _tests()), f"no test named for: {scenario} ({word})"


def test_every_xfail_is_strict_and_has_a_reason():
    for t in _tests():
        for d in t.decorator_list:
            text = ast.unparse(d)
            if "xfail" in text:
                assert "strict=True" in text and "reason=" in text, f"{t.name}: {text}"
            assert "skip" not in text.split("(")[0], f"{t.name} skips instead of asserting"


def test_it_uses_only_a_scratch_store():
    src = MATRIX.read_text()
    assert ".assistant_tools" not in src
    assert "MACALENDAR_DB" in src and "tmp_path" in src
    assert "127.0.0.1" not in src and "localhost" not in src


def test_it_is_green_and_substantial():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "-rxX", str(MATRIX)], cwd=ROOT, capture_output=True, text=True,
                       timeout=600)
    assert r.returncode == 0, r.stdout[-4000:]
    summary = r.stdout.strip().splitlines()[-1]
    passed = int(summary.split(" passed")[0].split()[-1]) if " passed" in summary else 0
    assert passed >= 12, summary
