#!/usr/bin/env bash
# The whole suite, the way CI runs it: everything in one pytest process,
# except each Qt UI test file, which gets a process of its own.
#
#   scripts/run_tests.sh -v          # extra args go to every pytest call
#   PYTHON=./.venv/bin/python scripts/run_tests.sh
#   SHARD=2/4 scripts/run_tests.sh   # one quarter of it: CI runs 4 at once
#
# Why the Qt files are split out (2026-10-06, TASKS 53 recurring): CI
# segfaulted intermittently — runs 105-158, about one main run in twelve —
# always inside a Qt test walking a widget tree (findChildren / findChild),
# in whichever Qt test was running when it struck: the Settings dialog's
# observance tests on CI, the HUD's _make_read_only here. Reproduced locally
# on Python 3.11 with the code unchanged; never in a file run alone. A widget
# destroyed by an EARLIER test, at whatever moment the garbage collector frees
# it, leaves PyQt able to hand back a stale wrapper once its address is
# reused. Changing lifetimes inside one process made it worse both ways
# (deleting every leftover window: 4 crashes in 4 runs; keeping them all:
# 34 failures), so no test inherits another file's widgets instead.
set -u
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"

ALL_QT=()
while IFS= read -r f; do ALL_QT+=("$f"); done < <(grep -l "PyQt6" tests/unit/test_*.py | sort)

ignores=()
for f in "${ALL_QT[@]}"; do ignores+=("--ignore=$f"); done

# SHARD=i/N: the one-process part takes every N-th test (tests/conftest.py,
# MACALENDAR_SHARD) and the Qt files are dealt out one by one, so N machines
# together run every test exactly once.
SHARD="${SHARD:-}"
QT_FILES=("${ALL_QT[@]}")
if [ -n "$SHARD" ]; then
    i="${SHARD%/*}"; n="${SHARD#*/}"
    QT_FILES=()
    for k in "${!ALL_QT[@]}"; do
        if [ $((k % n)) -eq $((i - 1)) ]; then QT_FILES+=("${ALL_QT[$k]}"); fi
    done
fi

status=0
MACALENDAR_SHARD="$SHARD" "$PY" -m pytest tests/ "${ignores[@]}" "$@" || status=$?

failed=()
for f in "${QT_FILES[@]}"; do
    "$PY" -m pytest "$f" "$@"
    rc=$?
    # 5 = nothing collected (every test skipped at import) — not a failure.
    if [ "$rc" -ne 0 ] && [ "$rc" -ne 5 ]; then failed+=("$f (exit $rc)"); fi
done

if [ "${#failed[@]}" -gt 0 ]; then
    echo
    echo "Qt test files that failed:"
    printf '  %s\n' "${failed[@]}"
    status=1
fi
exit "$status"
