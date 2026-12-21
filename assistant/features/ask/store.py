"""Ask's own file: the conversations, and the tab's settings. Per user.

    chats     id · title · summary (what earlier turns were folded into) · times
    turns     chat_id · role (user|assistant) · text · steps (JSON: the tool
              calls an answer made) · proposals (JSON: changes it offered) ·
              status (done|thinking|error) · folded (1 = in the summary now)
    settings  key · value (JSON)

What you asked is yours: the file lives with your other stores in
`~/.assistant_tools/users/<uid>/`, never in the checkout, and
`MACALENDAR_ASK` redirects it for a suite (`tests/conftest.py`).
"""
from __future__ import annotations

import datetime as _dt
import json
import sqlite3
import threading
import uuid

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, role TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '', steps TEXT NOT NULL DEFAULT '[]',
    proposals TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'done',
    folded INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

_lock = threading.Lock()


def _now() -> str:
    return _dt.datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str) -> None:
        self.path = path
        with self._conn() as c:
            c.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    # ---------------------------------------------------------------- chats
    def new_chat(self, title: str = "") -> str:
        cid = uuid.uuid4().hex[:12]
        with _lock, self._conn() as c:
            c.execute("INSERT INTO chats (id, title, created_at, updated_at) VALUES (?,?,?,?)",
                      (cid, title[:80], _now(), _now()))
        return cid

    def chats(self, limit: int = 50) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT id, title, updated_at FROM chats ORDER BY updated_at DESC LIMIT ?",
                             (limit,)).fetchall()
        return [dict(r) for r in rows]

    def chat(self, cid: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM chats WHERE id = ?", (cid,)).fetchone()
        return dict(row) if row else None

    def delete_chat(self, cid: str) -> None:
        with _lock, self._conn() as c:
            c.execute("DELETE FROM turns WHERE chat_id = ?", (cid,))
            c.execute("DELETE FROM chats WHERE id = ?", (cid,))

    def set_summary(self, cid: str, summary: str, folded_up_to: int) -> None:
        """Earlier turns folded into `summary`: they stay readable in the
        chat, but only the summary goes to the model from now on."""
        with _lock, self._conn() as c:
            c.execute("UPDATE chats SET summary = ? WHERE id = ?", (summary, cid))
            c.execute("UPDATE turns SET folded = 1 WHERE chat_id = ? AND id <= ?", (cid, folded_up_to))

    # ---------------------------------------------------------------- turns
    def add_turn(self, cid: str, role: str, text: str, status: str = "done") -> int:
        with _lock, self._conn() as c:
            cur = c.execute("INSERT INTO turns (chat_id, role, text, status, created_at) VALUES (?,?,?,?,?)",
                            (cid, role, text, status, _now()))
            c.execute("UPDATE chats SET updated_at = ?, title = CASE WHEN title = '' THEN ? ELSE title END "
                      "WHERE id = ?", (_now(), text[:80] if role == "user" else "", cid))
            return int(cur.lastrowid)

    def update_turn(self, tid: int, **fields) -> None:
        """Change what is given (text, status, steps, proposals); the rest stays."""
        js = {k: json.dumps(fields[k]) if k in fields else None for k in ("steps", "proposals")}
        with _lock, self._conn() as c:
            c.execute("UPDATE turns SET text = COALESCE(?, text), status = COALESCE(?, status), "
                      "steps = COALESCE(?, steps), proposals = COALESCE(?, proposals) WHERE id = ?",
                      (fields.get("text"), fields.get("status"), js["steps"], js["proposals"], tid))

    def turns(self, cid: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM turns WHERE chat_id = ? ORDER BY id", (cid,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["steps"], d["proposals"] = json.loads(d["steps"] or "[]"), json.loads(d["proposals"] or "[]")
            out.append(d)
        return out

    def thinking(self, cid: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM turns WHERE chat_id = ? AND status = 'thinking'",
                             (cid,)).fetchone() is not None

    def settle_stale(self, cid: str) -> None:
        """A turn left 'thinking' by a server that restarted mid-answer is
        said to have stopped, so the chat is not locked for good."""
        with _lock, self._conn() as c:
            c.execute("UPDATE turns SET status = 'error', text = 'This answer was interrupted. Ask again.' "
                      "WHERE chat_id = ? AND status = 'thinking' AND created_at < ?",
                      (cid, (_dt.datetime.now() - _dt.timedelta(minutes=10)).isoformat(timespec="seconds")))

    # ---------------------------------------------------------------- settings
    def settings(self) -> dict:
        with self._conn() as c:
            rows = c.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: json.loads(r["value"]) for r in rows}

    def set_settings(self, values: dict) -> None:
        with _lock, self._conn() as c:
            for k, v in values.items():
                c.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                          "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, json.dumps(v)))
