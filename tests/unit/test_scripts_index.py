"""`scripts/README.md` lists every script by job (T37, 2026-12-22).

The folder stays flat because CI, the installer, the tests and the docs call
scripts by path; the page is what makes it readable. It is only worth having
while it is complete, so a script added or removed without the page fails here.
"""
from __future__ import annotations

import pathlib
import re
import subprocess

SCRIPTS = pathlib.Path(__file__).resolve().parents[2] / "scripts"


def _listed() -> set[str]:
    text = (SCRIPTS / "README.md").read_text(encoding="utf-8")
    return set(re.findall(r"^\| `([^`]+)` \|", text, re.M))


def _on_disk() -> set[str]:
    """Tracked files only, so a local scratch file never fails the build."""
    tracked = subprocess.run(["git", "-C", str(SCRIPTS), "ls-files", "."],
                             capture_output=True, text=True, check=True).stdout.split()
    out = set()
    for rel in tracked:
        top, _, rest = rel.partition("/")
        if top != "README.md":
            out.add(top + "/" if rest else top)
    return out


def test_every_script_is_on_the_page():
    missing = _on_disk() - _listed()
    assert not missing, f"add to scripts/README.md: {sorted(missing)}"


def test_the_page_names_no_script_that_is_gone():
    gone = _listed() - _on_disk()
    assert not gone, f"remove from scripts/README.md: {sorted(gone)}"
