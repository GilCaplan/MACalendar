"""Guard for tests/unit/test_ics_fold.py: it must pass on the real `_fold` and
catch every broken one below (a test that cannot tell these apart tests nothing).

Each mutant is run in a fresh interpreter: `assistant.ics_export._fold` is
replaced BEFORE the fold tests are imported, so a `from ... import _fold` in
them, and `event_to_ics` itself, both see the mutant.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FOLD_TESTS = ROOT / "tests" / "unit" / "test_ics_fold.py"

_GOOD = '''
def m(line):
    out, s = [], line.encode()
    while len(s) > 75:
        cut = 75
        while cut > 1 and (s[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(s[:cut].decode())
        s = b" " + s[cut:]
    out.append(s.decode())
    return "\\r\\n".join(out)
'''

MUTANTS = {
    "limit_74": _GOOD.replace("> 75", "> 74").replace("cut = 75", "cut = 74"),
    "limit_76": _GOOD.replace("> 75", "> 76").replace("cut = 75", "cut = 76"),
    "splits_utf8": _GOOD.replace("while cut > 1 and (s[cut] & 0xC0) == 0x80:\n"
                                 "            cut -= 1",
                                 "pass").replace(".decode()", ".decode('utf-8', 'replace')"),
    "no_space": _GOOD.replace('b" " + s[cut:]', "s[cut:]"),
    "two_spaces": _GOOD.replace('b" " + s[cut:]', 'b"  " + s[cut:]'),
    "lf_join": _GOOD.replace('"\\r\\n".join', '"\\n".join'),
    "counts_chars": '''
def m(line):
    out = []
    while len(line) > 75:
        out.append(line[:75])
        line = " " + line[75:]
    out.append(line)
    return "\\r\\n".join(out)
''',
    "noop": "def m(line):\n    return line\n",
}

_RUNNER = '''
import sys, pytest
import assistant.ics_export as ics
src = sys.argv[1]
if src:
    ns = {}
    exec(src, ns)
    ics._fold = ns["m"]
sys.exit(pytest.main(["-q", "-x", "-p", "no:cacheprovider", sys.argv[2]]))
'''


def _run(src: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", _RUNNER, src, str(FOLD_TESTS)],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)


def test_the_fold_tests_exist_and_are_substantial():
    assert FOLD_TESTS.exists()
    got = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q",
                          "-p", "no:cacheprovider", str(FOLD_TESTS)],
                         cwd=ROOT, capture_output=True, text=True, timeout=120)
    n = sum(1 for line in got.stdout.splitlines() if "::" in line)
    assert n >= 12, got.stdout[-2000:]


def test_they_pass_on_the_real_fold():
    r = _run("")
    assert r.returncode == 0, r.stdout[-3000:]


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_they_catch_the_mutant(name):
    r = _run(MUTANTS[name])
    assert r.returncode == 1, f"{name} survived:\n{r.stdout[-2000:]}"


def test_the_good_copy_matches_the_real_one():
    """If _fold changes, this guard's copy must change with it."""
    import inspect

    from assistant import ics_export
    real = inspect.getsource(ics_export._fold)
    for needle in ("> 75", "cut = 75", "0xC0", 'b" " + s[cut:]', '"\\r\\n".join'):
        assert needle in real, needle
