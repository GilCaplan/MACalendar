"""The versions of an event or a to-do, like a file's in git (data review #4).

The version before each change is kept by a trigger, so every way of changing one is
covered: the window, the phone, a command, another computer. Only the hub writes them;
a replica gets them like any table. Going back is itself a change, with the version
before it kept, so nothing is ever lost by it.

`clash` marks a change that wrote over the same field somebody else had changed
meanwhile (`sync/hub.apply_push`), until the person keeps it or goes back.
"""
from __future__ import annotations

import json
import sqlite3

from assistant.sync import changelog as cl

#: What a person would call a change; the rest of a row is bookkeeping.
WATCHED = {
    "events": ("title", "date", "start_time", "end_time", "location", "description", "attendees", "category", "color",
               "recurrence", "recurrence_end", "reminder_minutes", "on_hours"),
    "todos": ("title", "list", "completed", "priority", "due_date", "notes", "tags", "quantity"),
}
CALLED = {"start_time": "start", "end_time": "end", "due_date": "due", "attendees": "guests", "recurrence": "repeats",
          "recurrence_end": "repeats until", "reminder_minutes": "reminder", "on_hours": "on the hours", "completed": "done"}
KEEP_DAYS, KEEP_EACH = 90, 30
CREATE = """
CREATE TABLE IF NOT EXISTS versions (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    tbl   TEXT    NOT NULL,
    rid   INTEGER NOT NULL,
    at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    by    TEXT    NOT NULL DEFAULT '',      -- the computer it came from; '' = this one, or the phone
    gone  INTEGER NOT NULL DEFAULT 0,       -- 1 = the change was a delete
    clash INTEGER NOT NULL DEFAULT 0,
    was   TEXT    NOT NULL                  -- the whole row before the change, as JSON
)"""


def install(conn: sqlite3.Connection) -> None:
    conn.execute(CREATE)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_versions_row ON versions(tbl, rid)")
    cl.state(conn)
    here = f"(SELECT mute = 0 AND cursor IS NULL FROM {cl.STATE})"
    for t, watched in WATCHED.items():
        insert = (f"INSERT INTO versions(tbl, rid, by, gone, was) SELECT '{t}', OLD.id, origin, %d, {cl.as_json(conn, t)} "
                  f"FROM {cl.STATE}")
        moved = " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in watched if c in cl.columns(conn, t))
        cl.trigger(conn, f"_version_{t}_u", f"AFTER UPDATE ON {t} WHEN {here} AND ({moved}) BEGIN {insert % 0}; END")
        cl.trigger(conn, f"_version_{t}_d", f"AFTER DELETE ON {t} WHEN {here} BEGIN {insert % 1}; END")


def _say(field: str, was, now) -> str:
    """One change as a line: "Start: 09:00 → 10:00". A colour has no words worth reading."""
    if field == "color":
        return "Colour changed"
    said = ["nothing" if v in (None, "", "[]") else {0: "no", 1: "yes"}.get(v, v) if field in ("completed", "on_hours")
            else ", ".join(json.loads(v)) if field == "tags" else v for v in (was, now)]
    return f"{CALLED.get(field, field).capitalize()}: {said[0]} → {said[1]}"


class VersionsMixin:
    def versions(self, table: str, rid: int) -> list[dict]:
        """Newest first: {id, at, by, gone, clash, title, said: one line per thing that changed}."""
        with self._conn() as conn:
            now, out = cl.row(conn, table, "id", rid) or {}, []
            for r in conn.execute("SELECT * FROM versions WHERE tbl = ? AND rid = ? ORDER BY id DESC", (table, rid)):
                was = json.loads(r["was"])
                said = ["Deleted"] if r["gone"] else [_say(f, was.get(f), now.get(f))
                                                      for f in WATCHED[table] if was.get(f) != now.get(f)]
                out.append({k: r[k] for k in ("id", "at", "by", "gone", "clash")} | {"title": was.get("title"), "said": said})
                now = was
            return out

    def clashes(self) -> list[dict]:
        """The changes that wrote over somebody else's and nobody has looked at."""
        with self._conn() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id, tbl, rid, at, by, json_extract(was, '$.title') AS title FROM versions WHERE clash = 1 ORDER BY id DESC")]

    def keep_version(self, table: str, rid: int) -> None:
        """The item is right as it is now: its clashes are settled."""
        with self._conn() as conn:
            conn.execute("UPDATE versions SET clash = 0 WHERE clash = 1 AND tbl = ? AND rid = ?", (table, rid))

    def join(self, table: str, rid: int, base: str, fields: dict) -> tuple[dict, bool] | None:
        """`fields` were meant for the item as it was at `base` (its `updated_at` then): the ones
        that differ from then, and whether somebody has changed one of them since. None when
        that version is no longer kept."""
        with self._conn() as conn:
            r = conn.execute("SELECT was FROM versions WHERE tbl = ? AND rid = ? AND json_extract(was, '$.updated_at') = ?",
                             (table, rid, base)).fetchone()
            now = cl.row(conn, table, "id", rid)
        if r is None or now is None:
            return None
        was = json.loads(r["was"])

        def plain(k, v):
            return json.loads(v or "[]") if k == "tags" and not isinstance(v, list) else v or ""
        meant = {k: v for k, v in fields.items() if k not in was or plain(k, v) != plain(k, was[k])}
        return meant, any(plain(k, now[k]) not in (plain(k, was[k]), plain(k, v)) for k, v in meant.items() if k in was)

    def mark_clash(self, table: str, rid: int) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE versions SET clash = 1 WHERE id = (SELECT MAX(id) FROM versions WHERE tbl = ? AND rid = ?)",
                         (table, rid))

    def go_back(self, table: str, rid: int, version_id: int) -> bool:
        """Make the item what it was before that change; False when it has no such version.
        A deleted one comes back under its own number."""
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM versions WHERE id = ? AND tbl = ? AND rid = ?", (version_id, table, rid)).fetchone()
            if r is None:
                return False
            was = json.loads(r["was"])
            there = cl.row(conn, table, "id", rid)
            if there is None:
                cl.upsert(conn, table, "id", was)
        if there is not None:
            fields = {f: was.get(f) for f in WATCHED[table] if was.get(f) != there.get(f)}
            if "tags" in fields:
                fields["tags"] = json.loads(fields["tags"] or "[]")
            (self.update_event if table == "events" else self.update_todo)(rid, **fields)
        self.keep_version(table, rid)
        return True


def trim(conn: sqlite3.Connection) -> None:
    """The last KEEP_EACH of each item, none older than KEEP_DAYS."""
    conn.execute("DELETE FROM versions WHERE julianday(at) < julianday('now') - ? OR id IN (SELECT id FROM "
                 "(SELECT id, ROW_NUMBER() OVER (PARTITION BY tbl, rid ORDER BY id DESC) AS n FROM versions) WHERE n > ?)",
                 (KEEP_DAYS, KEEP_EACH))
