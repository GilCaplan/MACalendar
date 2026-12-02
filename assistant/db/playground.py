"""Custom tabs and their records, as rows (T9, the tab playground): the store
half. `assistant/playground/spec.py` decides what a description and a record
may be; this only keeps them, every description checked on the way OUT too,
so a row edited by hand or written by a newer app is skipped, not drawn.
"""
from __future__ import annotations

import json
import logging
import time
import uuid

from pydantic import ValidationError

logger = logging.getLogger(__name__)

_SELECT_TABS = "SELECT name, spec, updated_at FROM custom_tabs ORDER BY name"
_SELECT_TAB = "SELECT spec FROM custom_tabs WHERE name = ?"
_UPSERT_TAB = ("INSERT INTO custom_tabs (name, spec, updated_at) VALUES (?, ?, ?)"
               " ON CONFLICT(name) DO UPDATE SET spec = excluded.spec, updated_at = excluded.updated_at")
_DELETE_TAB = "DELETE FROM custom_tabs WHERE name = ?"
#: a tab's records, every record set: "<tab>" and "<tab>:<set>" (`set_key`)
_DELETE_TAB_ROWS = "DELETE FROM tab_rows WHERE tab = ? OR substr(tab, 1, ?) = ?"
_SELECT_ROWS = "SELECT * FROM tab_rows WHERE tab = ? ORDER BY position, created_at, id LIMIT ?"
_SELECT_ROW = "SELECT * FROM tab_rows WHERE tab = ? AND id = ?"
_MAX_POSITION = "SELECT COALESCE(MAX(position), 0) FROM tab_rows WHERE tab = ?"
_INSERT_ROW = ("INSERT INTO tab_rows (id, tab, data, position, created_at, updated_at)"
               " VALUES (?, ?, ?, ?, ?, ?)")
_UPDATE_ROW = "UPDATE tab_rows SET data = ?, updated_at = ? WHERE tab = ? AND id = ?"
_DELETE_ROW = "DELETE FROM tab_rows WHERE tab = ? AND id = ?"


def set_key(tab: str, record_set: str = "") -> str:
    """Where a record set's rows live: the tab's own name for its first set,
    "<tab>:<set>" for another. Both are slugs, so the two never collide, and
    no new column (or migration, or replication change) is needed."""
    return f"{tab}:{record_set}" if record_set else tab


def _row(r) -> dict:
    try:
        data = json.loads(r["data"] or "{}")
    except ValueError:
        data = {}
    return {"id": r["id"], "data": data if isinstance(data, dict) else {},
            "position": r["position"], "created_at": r["created_at"], "updated_at": r["updated_at"]}


class PlaygroundMixin:
    def custom_tabs(self) -> tuple[list, list[dict]]:
        """(valid TabSpecs, [{name, why}] skipped): a description that does not
        validate is never handed to a renderer (T9d)."""
        from assistant.playground.spec import TabSpec
        good, skipped = [], []
        with self._conn() as conn:
            rows = conn.execute(_SELECT_TABS).fetchall()
        for r in rows:
            try:
                good.append(TabSpec.model_validate_json(r["spec"]))
            except (ValidationError, ValueError) as e:
                why = str(e.errors()[0].get("msg", "not a tab")) if isinstance(e, ValidationError) else "not a tab"
                logger.warning("Custom tab %r skipped: %s", r["name"], why)
                skipped.append({"name": r["name"], "why": why.removeprefix("Value error, ")})
        good.sort(key=lambda s: (s.order, s.name))
        return good, skipped

    def custom_tab(self, name: str):
        from assistant.playground.spec import TabSpec
        with self._conn() as conn:
            r = conn.execute(_SELECT_TAB, (name,)).fetchone()
        if r is None:
            return None
        try:
            return TabSpec.model_validate_json(r["spec"])
        except (ValidationError, ValueError):
            return None

    def save_custom_tab(self, spec) -> None:
        with self._conn() as conn:
            conn.execute(_UPSERT_TAB, (spec.name, spec.model_dump_json(), time.time()))

    def delete_custom_tab(self, name: str) -> bool:
        """The tab and every record it kept."""
        with self._conn() as conn:
            gone = conn.execute(_DELETE_TAB, (name,)).rowcount
            conn.execute(_DELETE_TAB_ROWS, (name, len(name) + 1, name + ":"))
        return bool(gone)

    def tab_rows(self, tab: str, limit: int = 500) -> list[dict]:
        with self._conn() as conn:
            return [_row(r) for r in conn.execute(_SELECT_ROWS, (tab, int(limit))).fetchall()]

    def tab_row(self, tab: str, row_id: str) -> dict | None:
        with self._conn() as conn:
            r = conn.execute(_SELECT_ROW, (tab, row_id)).fetchone()
        return _row(r) if r else None

    def add_tab_row(self, tab: str, data: dict) -> dict:
        now = time.time()
        rid = "r-" + uuid.uuid4().hex[:16]
        with self._conn() as conn:
            (top,) = conn.execute(_MAX_POSITION, (tab,)).fetchone()
            conn.execute(_INSERT_ROW, (rid, tab, json.dumps(data, ensure_ascii=False), int(top) + 1, now, now))
        return self.tab_row(tab, rid)

    def update_tab_row(self, tab: str, row_id: str, data: dict) -> dict | None:
        """Merge `data` into the record's values."""
        have = self.tab_row(tab, row_id)
        if have is None:
            return None
        merged = {**have["data"], **data}
        with self._conn() as conn:
            conn.execute(_UPDATE_ROW, (json.dumps(merged, ensure_ascii=False), time.time(), tab, row_id))
        return self.tab_row(tab, row_id)

    def delete_tab_row(self, tab: str, row_id: str) -> bool:
        with self._conn() as conn:
            return bool(conn.execute(_DELETE_ROW, (tab, row_id)).rowcount)
