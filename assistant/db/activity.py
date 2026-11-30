"""What was done by hand or by upload: the `activity` table (TASKS 63d).

The store half only. Which writes are recorded, and how an item is put into
words, is `features/account/activity.py`; History reads it back through
`features/account/history.py`. The table is in the person's own calendar file
so the sync triggers copy it (`schema._CREATE_ACTIVITY_TABLE`).
"""

from __future__ import annotations

import time

#: The columns History reads, in order.
ACTIVITY_COLUMNS = ("id", "at", "kind", "action", "record_type", "event_id", "todo_id",
                    "what", "source", "device", "machine")


class ActivityMixin:
    """History's own rows: one per thing done by hand or by upload."""

    def add_activity(self, *, kind: str, action: str, record_type: str, what: str,
                     event_id: int | None = None, todo_id: int | None = None,
                     source: str = "", device: str = "", machine: str = "",
                     at: float | None = None) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO activity (at, kind, action, record_type, event_id, todo_id, what,"
                " source, device, machine) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time() if at is None else float(at), kind, action, record_type,
                 event_id, todo_id, what, source, device, machine))
            return int(cur.lastrowid)

    def get_activity(self, since: float = 0.0, limit: int = 200) -> list[dict]:
        """Newest first, at most `limit`, none older than `since`."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, at, kind, action, record_type, event_id, todo_id, what, source,"
                " device, machine FROM activity WHERE at >= ? ORDER BY at DESC, id DESC LIMIT ?",
                (float(since), int(limit))).fetchall()
        return [dict(r) for r in rows]

    def prune_activity(self, before: float) -> int:
        """Remove what is older than `before`; how many went."""
        with self._conn() as conn:
            return conn.execute("DELETE FROM activity WHERE at < ?", (float(before),)).rowcount
