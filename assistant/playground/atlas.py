"""The project's own code as a source a tab can read (T16, the code atlas):
every TRACKED file one row, placed once on each dimension, summed by fixed
SELECT queries. A description names a dimension to group by and picks a value
per dimension to filter on; it never supplies SQL, a path or a column.

Tracked files only (`git ls-files` in the repository this code runs from), so
nothing under `~/.assistant_tools`, nothing gitignored, and every path is
relative to the repository root. The table lives in memory, rebuilt when the
checkout's commit changes, so there is no store to scratch or to leak.
"""
from __future__ import annotations

import os
import pathlib
import sqlite3
import subprocess
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]

from assistant.playground.spec import QUERY_SOURCES

#: the dimensions a file is placed on, in the order a picker lists them
DIMENSIONS = QUERY_SOURCES["code_files"]["dimensions"]

_LANG = {".py": "Python", ".swift": "Swift", ".sh": "Shell", ".command": "Shell",
         ".json": "JSON", ".jsonl": "JSON", ".md": "Markdown", ".html": "HTML", ".yaml": "YAML",
         ".yml": "YAML", ".css": "CSS", ".js": "JavaScript", ".csv": "CSV", ".svg": "SVG"}

_CREATE = ("CREATE TABLE files (path TEXT PRIMARY KEY, platform TEXT, layer TEXT, feature TEXT,"
           " language TEXT, category TEXT, lines INTEGER)")
_INSERT = "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?)"
#: one fixed query per dimension; a filter adds fixed "AND <dimension> = ?" pieces
_GROUP = {d: f"SELECT {d} AS key, COUNT(*) AS files, SUM(lines) AS lines FROM files WHERE 1 = 1"
          for d in DIMENSIONS}
_WHERE = {d: f" AND {d} = ?" for d in DIMENSIONS}
_TAIL = " GROUP BY key ORDER BY key"
_VALUES = {d: f"SELECT DISTINCT {d} FROM files ORDER BY {d}" for d in DIMENSIONS}

_lock = threading.Lock()
_cache: dict = {"head": None, "db": None}


def _features() -> set[str]:
    try:
        from assistant.features import registry
        return {f.name for f in registry.all_features()}
    except Exception:                          # noqa: BLE001 - a feature-less atlas still works
        return set()


def place(path: str, features: set[str]) -> dict:
    """One tracked file on every dimension. Each answer is one judgement,
    written here once: platform (iPhone, desktop: the Mac and PC app, shared:
    the server, the engine and everything both use), layer (interface, server,
    engine, tests, tooling, docs), feature (a tab's name, else none)."""
    p = path.lower()
    ext = os.path.splitext(path)[1].lower()
    if path.startswith("MACalendar-iOS/"):
        platform = "iPhone"
    elif path.startswith(("assistant/calendar_ui/", "assistant/thinking_hud", "assistant/host/")):
        platform = "desktop"
    else:
        platform = "shared"
    if path.startswith("tests/") or "UITests/" in path or "/tests/" in path:
        layer = "tests"
    elif path.startswith(("scripts/", "dataset/", "install/")) or "/experiments/" in path:
        layer = "tooling"
    elif ext in (".md", ".html") or path.startswith("DOCUMENTATION/"):
        layer = "docs"
    elif path.startswith("assistant/engine/") or path.startswith("assistant/intent/"):
        layer = "engine"
    elif platform in ("iPhone", "desktop"):
        layer = "interface"
    elif path.startswith("assistant/"):
        layer = "server"
    else:
        layer = "other"
    base = os.path.basename(p)
    feature = next((f for f in sorted(features, key=len, reverse=True)
                    if f"/features/{f}/" in p or base.startswith((f"{f}_", f"{f}view.", f"{f}."))), "none")
    try:
        from scripts import code_stats
        category = code_stats.category(path) or "uncategorised"
    except Exception:                          # noqa: BLE001 - the categories are a script's
        category = "uncategorised"
    return {"platform": platform, "layer": layer, "feature": feature,
            "language": _LANG.get(ext, ext.lstrip(".") or "none"), "category": category}


def _tracked(root: pathlib.Path) -> tuple[str, list[str]]:
    run = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, text=True,  # noqa: E731
                                    check=True).stdout
    return run("rev-parse", "HEAD").strip(), [f for f in run("ls-files", "-z").split("\0") if f]


def _lines(path: pathlib.Path) -> int:
    try:
        with open(path, "rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def table(root: pathlib.Path | None = None) -> sqlite3.Connection:
    """The in-memory table for the checkout's current commit."""
    root = root or ROOT
    with _lock:
        head, files = _tracked(root)
        if _cache["head"] == (str(root), head) and _cache["db"] is not None:
            return _cache["db"]
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.execute(_CREATE)
        feats = _features()
        db.executemany(_INSERT, [
            (f, *(lambda d: (d["platform"], d["layer"], d["feature"], d["language"], d["category"]))(
                place(f, feats)), _lines(root / f) if os.path.splitext(f)[1].lower() in _LANG else 0)
            for f in files if (root / f).is_file()])
        _cache.update(head=(str(root), head), db=db)
        return db


def query(group_by: str, where: dict | None = None, root: pathlib.Path | None = None) -> dict:
    """Groups of the tracked files: {key, files, lines} per value of
    `group_by`, among the files matching every pick in `where`, plus the
    values each dimension can be picked from. ValueError for a dimension not
    in DIMENSIONS (said without echoing it)."""
    if group_by not in DIMENSIONS:
        raise ValueError(f"group by one of: {', '.join(DIMENSIONS)}")
    where = {k: str(v) for k, v in (where or {}).items() if v not in (None, "")}
    if any(k not in DIMENSIONS for k in where):
        raise ValueError(f"pick only on: {', '.join(DIMENSIONS)}")
    db = table(root)
    sql = _GROUP[group_by] + "".join(_WHERE[k] for k in where) + _TAIL
    groups = [{"key": k, "count": n, "sum": s or 0}
              for k, n, s in db.execute(sql, tuple(where.values())).fetchall()]
    options = {d: [r[0] for r in db.execute(_VALUES[d]).fetchall()] for d in DIMENSIONS}
    return {"groups": groups, "options": options, "group_by": group_by, "where": where}
