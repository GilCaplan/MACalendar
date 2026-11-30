"""Event categories as rows: the store half (DEVQA Q99).

What a person changed over the built-in categories used to be a JSON file
beside the calendar, so it never reached a replica: a phone on the backup saw
the events but none of the categories they are coloured by. It is now three
tables in the calendar file (`schema._CREATE_CATEGORIES_TABLE` and the two
after it). The merging with the built-ins, the classifier and the colours stay
in `actions/calendar/categories.py`, which reads and writes through here.

Every row in and out goes through `CategoryRow` (pydantic): a name, colours
as #rrggbb, keywords lower-cased, the two Q51 durations in their bounds. A
row that does not validate is dropped with a log line, never stored, the way
the old loader dropped a bad hand-edited entry.
"""
from __future__ import annotations

import json
import logging
import re
import time

from pydantic import BaseModel, ValidationError, field_validator

logger = logging.getLogger(__name__)

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
#: (lowest, highest) minutes, the same bounds as `categories._BOUNDS`.
_BOUNDS = {"default_minutes": (5, 24 * 60), "chain_gap_minutes": (0, 24 * 60)}
FIELDS = ("color", "alt", "keywords", "default_minutes", "chain_gap_minutes")


class CategoryRow(BaseModel):
    """One category as the user set it. None = the built-in's value."""
    name: str
    color: str | None = None
    alt: str | None = None
    keywords: list[str] | None = None
    default_minutes: int | None = None
    chain_gap_minutes: int | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(str(v).split())
        if not v or len(v) > 64:
            raise ValueError("a category name is 1 to 64 characters")
        return v

    @field_validator("color", "alt")
    @classmethod
    def _hex(cls, v):
        if v in (None, ""):
            return None
        if not _HEX.fullmatch(str(v)):
            raise ValueError("a colour is #rrggbb")
        return str(v)

    @field_validator("keywords")
    @classmethod
    def _keywords(cls, v):
        if v is None:
            return None
        return [str(k).strip().lower() for k in v if str(k).strip()]

    @field_validator("default_minutes", "chain_gap_minutes")
    @classmethod
    def _minutes(cls, v, info):
        if v is None:
            return None
        if isinstance(v, bool):
            raise ValueError("minutes are a whole number")
        lo, hi = _BOUNDS[info.field_name]
        if not lo <= int(v) <= hi:
            raise ValueError(f"{info.field_name} must be between {lo} and {hi}")
        return int(v)

    def as_entry(self) -> dict:
        """The shape `categories._load` merges: only what was set."""
        return {"name": self.name, **{k: getattr(self, k) for k in FIELDS
                                      if getattr(self, k) is not None}}


def parse(entry) -> CategoryRow | None:
    try:
        return CategoryRow.model_validate(entry)
    except (ValidationError, TypeError) as e:
        logger.info("Categories: dropped an entry that is not a category: %s", e.errors()[0]["msg"]
                    if isinstance(e, ValidationError) else e)
        return None


class CategoriesMixin:
    def category_doc(self) -> dict:
        """{"categories": [entry, …] in order, "removed": [name, …]}: the same
        document the JSON file held, so the merging code did not change."""
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM categories ORDER BY position, name").fetchall()
            removed = [r[0] for r in conn.execute("SELECT name FROM category_removed ORDER BY name")]
        out = []
        for r in rows:
            d = dict(r)
            d["keywords"] = json.loads(d["keywords"]) if d.get("keywords") else (
                [] if d.get("keywords") == "[]" else None)
            row = parse({k: d[k] for k in ("name", *FIELDS)})
            if row is not None:
                out.append(row.as_entry())
        return {"categories": out, "removed": removed}

    def save_category_doc(self, doc: dict) -> None:
        """Replace what is stored with `doc`, in one transaction. A name given
        twice keeps its last entry (names are unique now, case-insensitively)."""
        rows: dict[str, CategoryRow] = {}
        for entry in (doc or {}).get("categories") or []:
            row = parse(entry)
            if row is not None:
                rows.pop(row.name.lower(), None)
                rows[row.name.lower()] = row
        removed = sorted({" ".join(str(n).split()) for n in (doc or {}).get("removed") or []
                          if str(n).strip()})
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        with self._conn() as conn:
            keep = {r.name.lower() for r in rows.values()}
            for (name,) in conn.execute("SELECT name FROM categories").fetchall():
                if name.lower() not in keep:
                    conn.execute("DELETE FROM categories WHERE name = ?", (name,))
            for pos, row in enumerate(rows.values()):
                conn.execute(
                    "INSERT INTO categories (name, color, alt, keywords, default_minutes,"
                    " chain_gap_minutes, position, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(name) DO UPDATE SET name = excluded.name, color = excluded.color,"
                    " alt = excluded.alt, keywords = excluded.keywords,"
                    " default_minutes = excluded.default_minutes,"
                    " chain_gap_minutes = excluded.chain_gap_minutes,"
                    " position = excluded.position, updated_at = excluded.updated_at",
                    (row.name, row.color, row.alt,
                     None if row.keywords is None else json.dumps(row.keywords, ensure_ascii=False),
                     row.default_minutes, row.chain_gap_minutes, pos, now))
            current = {r[0] for r in conn.execute("SELECT name FROM category_removed")}
            for name in current - set(removed):
                conn.execute("DELETE FROM category_removed WHERE name = ?", (name,))
            for name in set(removed) - current:
                conn.execute("INSERT OR IGNORE INTO category_removed (name) VALUES (?)", (name,))

    def category_stamp(self) -> tuple:
        """Changes whenever what is stored changes: the cache key."""
        with self._conn() as conn:
            return tuple(conn.execute(
                "SELECT (SELECT count(*) FROM categories), (SELECT max(updated_at) FROM categories),"
                " (SELECT group_concat(name) FROM category_removed)").fetchone())

    def category_import_stamp(self, path: str) -> str | None:
        with self._conn() as conn:
            r = conn.execute("SELECT stamp FROM category_imports WHERE path = ?", (path,)).fetchone()
        return r[0] if r else None

    def set_category_import_stamp(self, path: str, stamp: str) -> None:
        with self._conn() as conn:
            conn.execute("INSERT INTO category_imports (path, stamp) VALUES (?, ?)"
                         " ON CONFLICT(path) DO UPDATE SET stamp = excluded.stamp", (path, stamp))
