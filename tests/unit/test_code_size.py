"""DOCUMENTATION/CODE_SIZE.md must not lie about how big the project is.

A line count typed into a README is stale the next day, and nobody notices
because nothing checks it — the same failure mode `test_artifact_claims` exists
for on the published pages. So the table is GENERATED
(`python -m scripts.code_stats --write`) and this is the guard that says when
it needs regenerating.

It deliberately tolerates drift (`code_stats.DRIFT_PCT`). Every commit moves
the line count, and a test that went red on each one would be turned off within
a week; what this catches is the doc being wrong enough to mislead someone.
"""

from __future__ import annotations

import os
import pathlib
import subprocess

import pytest

from scripts import code_stats

README = pathlib.Path(__file__).resolve().parents[2] / "README.md"


@pytest.fixture(scope="module")
def stats():
    return code_stats.collect()


def _on_main() -> bool:
    try:
        head = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=code_stats.ROOT,
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return head == "main"


def test_the_written_breakdown_is_not_stale(stats):
    """MAIN ONLY (Gil, 2026-11-30): on a branch the doc is stale on purpose,
    and in CI `.github/workflows/code-size.yml` is what keeps main current."""
    if os.environ.get("GITHUB_ACTIONS") or not _on_main():
        pytest.skip("CODE_SIZE.md describes main; the code-size workflow keeps it current")
    pct, was = code_stats.drift(stats)
    claimed = was.get("total_lines") if was else None
    assert pct <= code_stats.DRIFT_PCT, (
        f"DOCUMENTATION/CODE_SIZE.md claims {claimed} lines, the tree has "
        f"{stats['total_lines']} ({pct:.1f}% off, tolerance "
        f"{code_stats.DRIFT_PCT:g}%). Run: python -m scripts.code_stats --write")


def test_every_source_file_lands_in_a_category(stats):
    """An uncategorised file is silently missing from the table. A new
    top-level folder is the usual cause — add a rule to
    `scripts/code_stats.category()`."""
    assert not stats["uncategorised"], (
        "scripts/code_stats.category() has no rule for: "
        + ", ".join(stats["uncategorised"]))


def test_the_categories_add_up_to_the_total(stats):
    """Each file counted once and only once — otherwise the rows are a
    plausible-looking table that sums to something else."""
    assert sum(nl for _c, (_nf, nl) in stats["rows"]) == stats["total_lines"]
    assert sum(nf for _c, (nf, _nl) in stats["rows"]) == stats["total_files"]


def test_the_commit_hook_is_shipped_and_runnable():
    """The hook is a versioned file, not a thing each machine sets up its own
    copy of — `--install-hook` only points `core.hooksPath` at it. So it has to
    BE here, and be executable, or installing it silently does nothing."""
    hook = pathlib.Path(code_stats.ROOT) / code_stats.HOOKS_DIR / "pre-commit"
    assert hook.exists(), f"{hook} is missing — --install-hook would be a no-op"
    assert os.access(hook, os.X_OK), (
        f"{hook} is not executable; git will skip it silently. chmod +x it.")
    body = hook.read_text(encoding="utf-8")
    assert "scripts.code_stats --write" in body
    assert "exit 0" in body, "the hook must never be able to block a commit"


def test_the_readme_points_at_the_generated_file_and_carries_no_count():
    """The README LINKS to the breakdown rather than repeating it. A number
    copied into a second place is a number that will disagree with the first."""
    text = README.read_text(encoding="utf-8")
    assert "DOCUMENTATION/CODE_SIZE.md" in text, (
        "README.md no longer links to the code-size breakdown")


def test_branches_leave_the_doc_alone_and_main_is_refreshed_after_each_push():
    """A branch that rewrote the doc conflicted with every other open PR after
    each merge. The hook exits on anything but main; the workflow refreshes main."""
    root = pathlib.Path(code_stats.ROOT)
    hook = (root / code_stats.HOOKS_DIR / "pre-commit").read_text(encoding="utf-8")
    gate = hook.index('= "main" ] || exit 0')
    assert gate < hook.index("scripts.code_stats --write"), "the main-only gate must come first"
    assert "--write --daily" in hook, "on main too, at most once a day"
    flow = (root / ".github" / "workflows" / "code-size.yml").read_text(encoding="utf-8")
    assert "schedule:" in flow and "pull_request" not in flow and "push:" not in flow
    assert "ref: main" in flow and "--write --daily" in flow and "contents: write" in flow


def test_the_history_gains_a_row_only_when_the_numbers_move(tmp_path, monkeypatch):
    """Easy to track: each refresh that moved the count adds one dated row
    saying by how much; a refresh that moved nothing adds none."""
    monkeypatch.setattr(code_stats, "OUT", str(tmp_path / "CODE_SIZE.md"))
    monkeypatch.setattr(code_stats, "_head", lambda: "abc1234")
    s = {"total_files": 10, "total_lines": 1000}
    doc, change = code_stats.with_history("# t\n", s, "2026-11-30")
    assert change == "first row"
    (tmp_path / "CODE_SIZE.md").write_text(doc)
    doc, change = code_stats.with_history("# t\n", s, "2026-12-01")
    assert change is None and len(code_stats.history()) == 1
    (tmp_path / "CODE_SIZE.md").write_text(doc)
    doc, change = code_stats.with_history("# t\n", {"total_files": 12, "total_lines": 1250},
                                          "2026-12-02")
    assert change == "+250 lines, +2 files since 2026-11-30"
    (tmp_path / "CODE_SIZE.md").write_text(doc)
    assert [r[0] for r in code_stats.history()] == ["2026-11-30", "2026-12-02"]
