"""May this device install main? Only when main's checks for IT are green.

    python -m assistant.host.ci_gate --device iphone      # exit 0 green, 1 red, 2 not yet
    python -m assistant.host.ci_gate --device mac --sha <commit>

CI runs one check per slice of the suite (.github/workflows/tests.yml,
2026-12-19), and each device waits only on the slices it runs. `core` is in
every row: the brain is the same code on all of them, so no device installs
past a red engine. `update_all` asks this before each device's step.

Reads main's check runs with the GitHub CLI (`gh`). Without it, or offline,
the answer is UNKNOWN and the caller decides — `update_all` says so and goes
on, as it did before there was a gate.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys

# device -> the check names (a matrix check is "core (1/2)", matched by prefix)
REQUIRED: dict[str, tuple[str, ...]] = {
    "iphone": ("checks", "core", "phone", "phone launch"),
    "mac": ("checks", "core", "desktop UI", "mac"),
    "pc": ("checks", "core", "desktop UI"),
}
GREEN, RED, PENDING, UNKNOWN = "green", "red", "pending", "unknown"
PASSING = {"success", "neutral", "skipped"}
REPO = pathlib.Path(__file__).resolve().parents[2]   # gh reads owner/repo from it


def _matches(name: str, check: str) -> bool:
    return name == check or name.startswith(check + " (")


def verdict(device: str, runs: list[dict]) -> tuple[str, list[str]]:
    """(GREEN | RED | PENDING, the lines that say why) from GitHub's check runs
    (`name`, `status`, `conclusion`). A required check with no run yet is
    PENDING: the workflow may not have started."""
    worst, lines = GREEN, []
    for check in REQUIRED[device]:
        mine = [r for r in runs if _matches(r.get("name", ""), check)]
        if not mine:
            lines.append(f"{check}: no run yet")
            worst = RED if worst == RED else PENDING
            continue
        for r in mine:
            if r.get("status") != "completed":
                lines.append(f"{r['name']}: {r.get('status')}")
                worst = RED if worst == RED else PENDING
            elif r.get("conclusion") not in PASSING:
                lines.append(f"{r['name']}: {r.get('conclusion')}")
                worst = RED
    return worst, lines


def check_runs(ref: str = "main") -> list[dict] | None:
    """Every check run on `ref`'s head commit, or None when gh cannot say."""
    if not shutil.which("gh"):
        return None
    try:
        out = subprocess.run(
            ["gh", "api", "--paginate", f"repos/{{owner}}/{{repo}}/commits/{ref}/check-runs",
             "--jq", ".check_runs[] | {name, status, conclusion}"],
            capture_output=True, text=True, timeout=60, cwd=REPO)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return [json.loads(line) for line in out.stdout.splitlines() if line.strip()]


def gate(device: str, ref: str = "main") -> tuple[str, list[str]]:
    runs = check_runs(ref)
    if runs is None:
        return UNKNOWN, ["could not read the checks (is `gh` installed and signed in?)"]
    return verdict(device, runs)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--device", required=True, choices=sorted(REQUIRED))
    p.add_argument("--sha", default="", help="a commit or branch (default: the one update.branch names)")
    a = p.parse_args(argv)
    if not a.sha:          # the devices' own question: they follow update.branch, not main by name
        from assistant.host.update_all import branch_of
        a.sha = branch_of()
    state, lines = gate(a.device, a.sha)
    print(f"{a.device} on {a.sha}: {state}  (needs {', '.join(REQUIRED[a.device])})")
    for line in lines:
        print(f"  {line}")
    return {GREEN: 0, RED: 1}.get(state, 2)


if __name__ == "__main__":
    sys.exit(main())
