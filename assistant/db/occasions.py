"""Occasions as rows: the store half (DEVQA Q99 step 2).

They were `occasions.json` beside the calendar, so a replica never had them.
`occasions/store.py` keeps the rules (what an occasion may be, `clean`); this
keeps the rows, every one through `OccasionRow` (pydantic) on the way in and
out, so a stored row always has the shape the banners and reminders read.
Also the generic record of which legacy file a moved store took in.
"""
from __future__ import annotations

import logging

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

COLUMNS = ("id", "kind", "title", "calendar", "month", "day", "year", "adar",
           "remind_days", "color", "note", "created_at", "updated_at")


class OccasionRow(BaseModel):
    id: str
    kind: str
    title: str
    calendar: str = "gregorian"
    month: int
    day: int
    year: int | None = None
    adar: str | None = None
    remind_days: int | None = None
    color: str | None = None
    note: str = ""
    created_at: float | None = None
    updated_at: float | None = None


def _row(rec) -> OccasionRow | None:
    try:
        return OccasionRow.model_validate(rec)
    except (ValidationError, TypeError) as e:
        logger.info("Occasions: dropped a row that is not an occasion: %s", e)
        return None


class OccasionsMixin:
    def occasion_rows(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM occasions ORDER BY created_at, id").fetchall()
        out = []
        for r in rows:
            row = _row(dict(r))
            if row is not None:
                out.append(row.model_dump())
        return out

    def replace_occasions(self, recs: list[dict]) -> None:
        """Make the stored occasions exactly `recs`, in one transaction."""
        rows = [r for r in (_row(x) for x in recs or []) if r is not None]
        keep = {r.id for r in rows}
        with self._conn() as conn:
            for (oid,) in conn.execute("SELECT id FROM occasions").fetchall():
                if oid not in keep:
                    conn.execute("DELETE FROM occasions WHERE id = ?", (oid,))
            for r in rows:
                d = r.model_dump()
                conn.execute(
                    "INSERT INTO occasions (id, kind, title, calendar, month, day, year, adar,"
                    " remind_days, color, note, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(id) DO UPDATE SET kind = excluded.kind, title = excluded.title,"
                    " calendar = excluded.calendar, month = excluded.month, day = excluded.day,"
                    " year = excluded.year, adar = excluded.adar,"
                    " remind_days = excluded.remind_days, color = excluded.color,"
                    " note = excluded.note, created_at = excluded.created_at,"
                    " updated_at = excluded.updated_at",
                    tuple(d[c] for c in COLUMNS))

    def file_import_stamp(self, key: str) -> str | None:
        with self._conn() as conn:
            r = conn.execute("SELECT stamp FROM file_imports WHERE key = ?", (key,)).fetchone()
        return r[0] if r else None

    def set_file_import_stamp(self, key: str, stamp: str) -> None:
        with self._conn() as conn:
            conn.execute("INSERT INTO file_imports (key, stamp) VALUES (?, ?)"
                         " ON CONFLICT(key) DO UPDATE SET stamp = excluded.stamp", (key, stamp))
