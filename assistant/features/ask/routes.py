"""Ask's HTTP surface: `/ask*`.

HTTP only — routes, request shapes, CRUD. No parsing or execution: that is the
engine's (CLAUDE.md). After adding a route, run `python -m scripts.gen_api_reference`.
"""

from __future__ import annotations

import os

from flask import Blueprint

blueprint = Blueprint("ask", __name__)

# This tab's own file, per user. `MACALENDAR_ASK` is redirected by tests/conftest.py
# and scratch_env.STORES, so a suite or a board never writes the real one.
DEFAULT_PATH = os.path.expanduser("~/.assistant_tools/ask_chats.db")


def store_path() -> str:
    from assistant.users import paths
    return paths.resolve(os.environ.get("MACALENDAR_ASK") or DEFAULT_PATH)

