#!/usr/bin/env bash
# The installer's fast check — under a minute, no model, nothing installed.
# Run it before every PR that adds a file, dependency, Swift file, config key
# or tab (INSTALL.md "Keeping the installer working"). It is the tests that
# already guard the install, gathered in one place, so nothing parallel to
# them exists:
#   test_installer.py              every OS's install plan, in dry run
#   test_app_install_is_no_touch   no install path deletes or moves an app
#   test_new_tab_checklist.py      every tab is registered everywhere it must be,
#                                  and every .swift file is in the Xcode project
# The full check of a REAL install is `python3 install/install.py --verify`.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-./.venv/bin/python}"
exec "$PY" -m pytest -q -p no:randomly \
  tests/unit/test_installer.py \
  tests/unit/test_app_install_is_no_touch.py \
  tests/unit/test_new_tab_checklist.py "$@"
