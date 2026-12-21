"""Ask's own file: the conversations, and the tab's settings. Per user.

    chats     id · title · summary (what earlier turns were folded into) · times
    turns     chat_id · role (user|assistant) · text · steps (JSON: the tool
              calls an answer made) · proposals (JSON: changes it offered) ·
              status (done|thinking|waiting|error|removed; waiting = no graphics
              card has room yet) · progress (JSON: what it is doing, in order) ·
              touched (when its writer last said it was alive) ·
              folded (1 = in the summary now, 2 = cleared) · picked (JSON: the data a
              question was asked with, when the person picked it) ·
              trace (JSON: the steps with their times, `progress.py`; `progress`
              is only their words) · cards (JSON: the list under the answer)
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
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, came_from TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL, role TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '', steps TEXT NOT NULL DEFAULT '[]',
    proposals TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'done',
    progress TEXT NOT NULL DEFAULT '[]', touched TEXT NOT NULL DEFAULT '',
    folded INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
    picked TEXT NOT NULL DEFAULT 'null', trace TEXT NOT NULL DEFAULT '[]',
    cards TEXT NOT NULL DEFAULT 'null', aside TEXT NOT NULL DEFAULT '',
    english TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS facts (
    chat_id TEXT NOT NULL, text TEXT NOT NULL, times INTEGER NOT NULL DEFAULT 1, last INTEGER NOT NULL DEFAULT 0);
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
            have = {r["name"] for r in c.execute("PRAGMA table_info(turns)")}
            if "picked" not in have:                 # a file made before these
                c.execute("ALTER TABLE turns ADD COLUMN picked TEXT NOT NULL DEFAULT 'null'")
            if "trace" not in have:
                c.execute("ALTER TABLE turns ADD COLUMN trace TEXT NOT NULL DEFAULT '[]'")
            if "cards" not in have:
                c.execute("ALTER TABLE turns ADD COLUMN cards TEXT NOT NULL DEFAULT 'null'")
            if "came_from" not in {r["name"] for r in c.execute("PRAGMA table_info(chats)")}:
                c.execute("ALTER TABLE chats ADD COLUMN came_from TEXT NOT NULL DEFAULT ''")
            if "aside" not in have:
                c.execute("ALTER TABLE turns ADD COLUMN aside TEXT NOT NULL DEFAULT ''")
            if "english" not in have:                # an answer put into Hebrew keeps its English (T27)
                c.execute("ALTER TABLE turns ADD COLUMN english TEXT NOT NULL DEFAULT ''")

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
            c.execute("DELETE FROM facts WHERE chat_id = ?", (cid,))
            c.execute("DELETE FROM chats WHERE id = ?", (cid,))

    def rename(self, cid: str, title: str) -> None:
        with _lock, self._conn() as c:
            c.execute("UPDATE chats SET title = ? WHERE id = ?", (title[:80], cid))

    def fork(self, cid: str, before: int, title: str) -> str:
        """A new conversation with every turn of this one before turn `before`.
        The old one stays whole. It knows where it came from until something is
        said in it, so a branch nobody used can be taken back."""
        new = self.new_chat(title)
        with _lock, self._conn() as c:
            n = c.execute("INSERT INTO turns (chat_id, role, text, steps, proposals, status, progress, touched, folded, "
                          "created_at, picked, trace, cards, aside) SELECT ?, role, text, steps, proposals, status, progress, "
                          "touched, folded, created_at, picked, trace, cards, aside FROM turns "
                          "WHERE chat_id = ? AND id < ? AND status NOT IN ('thinking', 'waiting') ORDER BY id",
                          (new, cid, before)).rowcount
            c.execute("UPDATE chats SET came_from = ? WHERE id = ?", (cid, new))
            # its notes stand for turns it has, or it gets the turns themselves
            whole = c.execute("SELECT 1 FROM turns WHERE chat_id = ? AND folded > 0 AND id >= ?", (cid, before)).fetchone()
            if n and not whole:
                c.execute("UPDATE chats SET summary = (SELECT summary FROM chats WHERE id = ?) WHERE id = ?", (cid, new))
                c.execute("INSERT INTO facts (chat_id, text, times, last) SELECT ?, text, times, last FROM facts WHERE chat_id = ?", (new, cid))
            else:
                c.execute("UPDATE turns SET folded = 0 WHERE chat_id = ?", (new,))
        return new

    def drop_turn(self, tid: int) -> None:
        with _lock, self._conn() as c:
            c.execute("DELETE FROM turns WHERE id = ?", (tid,))

    def forget(self, cid: str) -> None:
        """Nothing said so far goes to the model again; it stays on screen."""
        with _lock, self._conn() as c:
            c.execute("UPDATE chats SET summary = '' WHERE id = ?", (cid,))
            c.execute("UPDATE turns SET folded = 2 WHERE chat_id = ?", (cid,))
            c.execute("DELETE FROM facts WHERE chat_id = ?", (cid,))

    def facts(self, cid: str) -> list[dict]:
        """What was said that must not get lost (facts.py): text, how many
        times it came up, and the turn it last did."""
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT rowid AS id, text, times, last FROM facts WHERE chat_id = ? ORDER BY rowid", (cid,))]

    def used(self, ids: list[int]) -> None:
        """These facts were wanted for a question: they came up once more."""
        with _lock, self._conn() as c:
            c.executemany("UPDATE facts SET times = times + 1 WHERE rowid = ?", [(i,) for i in ids])

    def set_summary(self, cid: str, summary: str, folded_up_to: int, facts: list[dict] | None = None) -> bool:
        """Earlier turns folded into `summary`: they stay readable in the
        chat, but only the summary, and `facts`, go to the model from now on. False, and
        nothing kept, when they were cleared while the notes were written."""
        with _lock, self._conn() as c:
            if not c.execute("SELECT 1 FROM turns WHERE chat_id = ? AND id = ? AND folded = 0", (cid, folded_up_to)).fetchone():
                return False
            c.execute("UPDATE chats SET summary = ? WHERE id = ?", (summary, cid))
            if facts is not None:
                c.execute("DELETE FROM facts WHERE chat_id = ?", (cid,))
                c.executemany("INSERT INTO facts (chat_id, text, times, last) VALUES (?,?,?,?)",
                              [(cid, f["text"], f["times"], f["last"]) for f in facts])
            c.execute("UPDATE turns SET folded = 1 WHERE chat_id = ? AND id <= ? AND folded = 0", (cid, folded_up_to))
        return True

    # ---------------------------------------------------------------- turns
    def add_turn(self, cid: str, role: str, text: str, status: str = "done", picked: dict | None = None, aside: str = "") -> int:
        """`aside`: a command and its answer, which the model is not given as talk (commands.py)."""
        with _lock, self._conn() as c:
            cur = c.execute("INSERT INTO turns (chat_id, role, text, status, created_at, touched, picked, aside) "
                            "VALUES (?,?,?,?,?,?,?,?)", (cid, role, text, status, _now(), _now(), json.dumps(picked), aside))
            c.execute("UPDATE chats SET updated_at = ?, came_from = '', title = CASE WHEN title = '' THEN ? ELSE title END "
                      "WHERE id = ?", (_now(), text[:80] if role == "user" and aside != "shown" else "", cid))
            return int(cur.lastrowid)

    def update_turn(self, tid: int, **fields) -> None:
        """Change what is given (text, status, steps, proposals, progress,
        trace, cards, english); the rest stays. One taken out of the queue is not written to again."""
        js = {k: json.dumps(fields[k]) if k in fields else None for k in ("steps", "proposals", "progress", "trace", "cards")}
        with _lock, self._conn() as c:
            c.execute("UPDATE turns SET text = COALESCE(?, text), status = COALESCE(?, status), "
                      "steps = COALESCE(?, steps), proposals = COALESCE(?, proposals), "
                      "progress = COALESCE(?, progress), trace = COALESCE(?, trace), cards = COALESCE(?, cards), "
                      "english = COALESCE(?, english), touched = ? WHERE id = ? AND status != 'removed'",
                      (fields.get("text"), fields.get("status"), js["steps"], js["proposals"],
                       js["progress"], js["trace"], js["cards"], fields.get("english"), _now(), tid))

    def set_aside(self, tid: int, aside: str) -> None:
        with _lock, self._conn() as c:
            c.execute("UPDATE turns SET aside = ? WHERE id = ?", (aside, tid))

    def alive(self, tid: int) -> bool:
        """Is this answer still wanted? Not when it was removed or its chat deleted."""
        with self._conn() as c:
            row = c.execute("SELECT status FROM turns WHERE id = ?", (tid,)).fetchone()
        return row is not None and row["status"] != "removed"

    def waiting(self) -> list[dict]:
        """The questions waiting for a graphics card, in every chat, oldest first."""
        with self._conn() as c:
            rows = c.execute(
                "SELECT t.id, t.chat_id, t.progress, t.touched, t.created_at, t.aside = 'shown' AS notes, (SELECT q.text FROM turns q WHERE "
                "q.chat_id = t.chat_id AND q.role = 'user' AND q.id < t.id ORDER BY q.id DESC LIMIT 1) AS question "
                "FROM turns t WHERE t.status = 'waiting' ORDER BY t.id").fetchall()
        return [{**dict(r), "progress": json.loads(r["progress"] or "[]")} for r in rows]

    def cancel(self, tid: int) -> bool:
        """An answer nobody wants any more, waiting or being written. Its
        writer finds out at its next sign of life and stops the model."""
        with _lock, self._conn() as c:
            return c.execute("UPDATE turns SET status = 'removed', text = 'Cancelled.' "
                             "WHERE id = ? AND status IN ('waiting', 'thinking')", (tid,)).rowcount > 0

    def traces(self, limit: int = 60) -> list[list[dict]]:
        """The steps of the latest answers, for how long each usually takes."""
        with self._conn() as c:
            rows = c.execute("SELECT trace FROM turns WHERE role = 'assistant' AND status = 'done' AND trace != '[]' "
                             "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(r["trace"]) for r in rows]

    def turns(self, cid: str) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM turns WHERE chat_id = ? ORDER BY id", (cid,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("steps", "proposals", "progress", "picked", "trace", "cards"):
                d[k] = json.loads(d[k] or "[]")
            out.append(d)
        return out

    def thinking(self, cid: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM turns WHERE chat_id = ? AND status IN ('thinking', 'waiting')",
                             (cid,)).fetchone() is not None

    def settle_stale(self, cid: str) -> None:
        """A turn left 'thinking' by a server that restarted mid-answer is
        said to have stopped, so the chat is not locked for good."""
        with _lock, self._conn() as c:
            c.execute("UPDATE turns SET status = 'error', text = 'This answer was interrupted. Ask again.' "
                      "WHERE chat_id = ? AND status = 'thinking' AND touched < ?",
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
