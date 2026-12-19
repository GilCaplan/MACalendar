#!/usr/bin/env bash
# The whole suite, the way CI runs it: everything in one pytest process,
# except each Qt UI test file, which gets a process of its own.
#
#   scripts/run_tests.sh -v          # extra args go to every pytest call
#   PYTHON=./.venv/bin/python scripts/run_tests.sh
#   SHARD=2/4 scripts/run_tests.sh   # one quarter of it
#   PART=core scripts/run_tests.sh   # one device's slice of it (below)
#
# PART picks a slice; unset runs core + ui, which is everything Linux can run.
# CI runs each as its own check so an install waits only on what its device
# runs (scripts/install_gate.py):
#
#   core    everything outside the Qt files, one process (the brain, the API,
#           storage) — every device runs this code
#   ui      the Qt files (the Mac / PC desktop windows), one process each
#   phone   the files that compile the phone's Swift and hold it to the
#           Python side (MACalendar-iOS/ + swiftc) — they skip off a Mac,
#           so before the macOS check (2026-12-19) CI never ran them
#   mac     the other files with tests gated on macOS (darwin)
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

PART="${PART:-}"
case "$PART" in ""|core|ui|phone|mac) ;; *) echo "PART=$PART: want core, ui, phone or mac"; exit 2;; esac
ALL_QT=()
while IFS= read -r f; do ALL_QT+=("$f"); done < <(grep -l "PyQt6" tests/unit/test_*.py | sort)

phone_files() { grep -l "swiftc" tests/unit/test_*.py | xargs grep -l "MACalendar-iOS" | sort; }
mac_files() { grep -lE "darwin|Darwin" tests/unit/test_*.py | grep -vxF -f <(phone_files) | sort; }

ignores=()
for f in "${ALL_QT[@]}"; do ignores+=("--ignore=$f"); done

# phone / mac: a fixed list of files, each Qt file still in its own process.
if [ "$PART" = "phone" ] || [ "$PART" = "mac" ]; then
    picked=(); plain=(); qt=()
    while IFS= read -r f; do picked+=("$f"); done < <(${PART}_files)
    for f in "${picked[@]}"; do
        if printf '%s\n' "${ALL_QT[@]}" | grep -qxF "$f"; then qt+=("$f"); else plain+=("$f"); fi
    done
    echo "PART=$PART: ${#plain[@]} files in one process, ${#qt[@]} Qt files alone"
    status=0
    if [ "${#plain[@]}" -gt 0 ]; then "$PY" -m pytest "${plain[@]}" "$@" || status=$?; fi
    for f in "${qt[@]}"; do
        "$PY" -m pytest "$f" "$@"; rc=$?
        if [ "$rc" -ne 0 ] && [ "$rc" -ne 5 ]; then echo "failed: $f (exit $rc)"; status=1; fi
    done
    exit "$status"
fi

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
if [ "$PART" = "ui" ]; then
    :                                   # the Qt files only
else
    MACALENDAR_SHARD="$SHARD" "$PY" -m pytest tests/ "${ignores[@]}" "$@" || status=$?
fi
if [ "$PART" = "core" ]; then QT_FILES=(); fi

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
