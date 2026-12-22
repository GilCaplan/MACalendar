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
    folders   id · name · parent ('' = at the top) · position (T35)
    search    every message, for finding words in old chats (FTS5, trigram:
              it finds a word inside a longer one, which Hebrew needs, since
              ב, ה, ו, ל and ש are written onto the word they belong to)

A chat sits in one folder ('' = none; a branch starts in its chat's), may be pinned, and when deleted waits
in Recently deleted (`deleted_at`) for `KEEP_DELETED_DAYS` before it goes.

What you asked is yours: the file lives with your other stores in
`~/.assistant_tools/users/<uid>/`, never in the checkout, and
`MACALENDAR_ASK` redirects it for a suite (`tests/conftest.py`).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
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
CREATE TABLE IF NOT EXISTS flags (
    turn_id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
    steps TEXT NOT NULL DEFAULT '[]', at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS folders (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, parent TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
"""

# The index of every message, kept by the file itself: a turn written, changed
# or removed changes it in the same breath, so no code path can forget to.
# rowid = the turn's id.
_SEARCH = """
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(text, chat_id UNINDEXED, tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS search_in AFTER INSERT ON turns BEGIN
    INSERT INTO search (rowid, text, chat_id) VALUES (new.id, new.text, new.chat_id); END;
CREATE TRIGGER IF NOT EXISTS search_changed AFTER UPDATE OF text ON turns BEGIN
    DELETE FROM search WHERE rowid = old.id;
    INSERT INTO search (rowid, text, chat_id) VALUES (new.id, new.text, new.chat_id); END;
CREATE TRIGGER IF NOT EXISTS search_out AFTER DELETE ON turns BEGIN
    DELETE FROM search WHERE rowid = old.id; END;
"""

#: how long a deleted chat waits in Recently deleted
KEEP_DELETED_DAYS = 30
#: how long an answer marked wrong is kept, with its question and steps, after
#: its chat is gone: the weekly review and the lab read them (`flags`)
KEEP_FLAGS_DAYS = 90
#: the longest name a folder may have
FOLDER_CHARS = 60
#: how deep folders go
FOLDER_DEPTH = 8
#: the most words, and characters, a search may have
SEARCH_CHARS = 200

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
            if "folder" not in {r["name"] for r in c.execute("PRAGMA table_info(chats)")}:   # T35
                c.commit()
                self._backup("before-folders")
                c.execute("ALTER TABLE chats ADD COLUMN folder TEXT NOT NULL DEFAULT ''")
                c.execute("ALTER TABLE chats ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
                c.execute("ALTER TABLE chats ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''")
            if "branch_of" not in {r["name"] for r in c.execute("PRAGMA table_info(chats)")}:
                # where a branch came from, for good (`came_from` is cleared once it is used)
                c.execute("ALTER TABLE chats ADD COLUMN branch_of TEXT NOT NULL DEFAULT ''")
            self.fts = self._index(c)

    def _backup(self, why: str) -> None:
        """A copy of the file as it was, beside it, before its shape changes.
        Kept once: a second upgrade never overwrites the first copy."""
        if self.path == ":memory:" or not os.path.exists(self.path):
            return
        to = f"{self.path}.{why}"
        if not os.path.exists(to):
            src = sqlite3.connect(self.path)
            dst = sqlite3.connect(to)
            with dst:
                src.backup(dst)
            src.close()
            dst.close()

    @staticmethod
    def _index(c: sqlite3.Connection) -> bool:
        """The search index, made and filled once. False when this SQLite has no
        FTS5: search then reads the messages one by one (slower, same answers)."""
        try:
            new = not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'search'").fetchone()
            c.executescript(_SEARCH)
            if new:
                c.execute("INSERT INTO search (rowid, text, chat_id) SELECT id, text, chat_id FROM turns")
                c.commit()
            return True
        except sqlite3.OperationalError:
            return False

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

    _ROW = "id, title, updated_at, folder, pinned, came_from, branch_of"

    def chats(self, limit: int = 50) -> list[dict]:
        """The newest chats that are not deleted, wherever they are filed."""
        with self._conn() as c:
            rows = c.execute(f"SELECT {self._ROW} FROM chats WHERE deleted_at = '' ORDER BY updated_at DESC LIMIT ?",
                             (limit,)).fetchall()
        return [dict(r) for r in rows]

    def listing(self, folder: str | None = "", offset: int = 0, limit: int = 50,
                deleted: bool = False) -> tuple[list[dict], bool]:
        """One page of a folder's chats ('' = filed nowhere, None = all),
        newest first; or of Recently deleted. Returns (rows, more after these)."""
        where, args = ("deleted_at != ''", []) if deleted else ("deleted_at = ''", [])
        if folder is not None and not deleted:
            where += " AND folder = ?"
            args.append(folder)
        order = "deleted_at DESC" if deleted else "updated_at DESC"
        with self._conn() as c:
            rows = c.execute(f"SELECT {self._ROW}, deleted_at FROM chats WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
                             (*args, limit + 1, max(0, offset))).fetchall()
        return [dict(r) for r in rows[:limit]], len(rows) > limit

    def stamps(self) -> dict[str, str]:
        """For each chat, a mark that changes whenever anything said in it does."""
        with self._conn() as c:
            rows = c.execute("SELECT chat_id, COUNT(*) || ':' || MAX(touched) || ':' || SUM(LENGTH(text)) || ':' || "
                             "MAX(status) AS s FROM turns GROUP BY chat_id").fetchall()
        return {r["chat_id"]: r["s"] for r in rows}

    def pinned(self) -> list[dict]:
        with self._conn() as c:
            rows = c.execute(f"SELECT {self._ROW} FROM chats WHERE pinned = 1 AND deleted_at = '' "
                             "ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]

    def counts(self) -> dict:
        """How many chats each folder holds ('' = filed nowhere), and how many are deleted."""
        with self._conn() as c:
            rows = c.execute("SELECT folder, COUNT(*) AS n FROM chats WHERE deleted_at = '' GROUP BY folder").fetchall()
            gone = c.execute("SELECT COUNT(*) FROM chats WHERE deleted_at != ''").fetchone()[0]
        return {"folders": {r["folder"]: r["n"] for r in rows}, "deleted": gone}

    def throw_away(self, ids: list[str]) -> int:
        """Into Recently deleted. Nothing is lost yet: `restore` brings them back."""
        with _lock, self._conn() as c:
            return sum(c.execute("UPDATE chats SET deleted_at = ?, pinned = 0 WHERE id = ? AND deleted_at = ''",
                                 (_now(), i)).rowcount for i in ids)

    def restore(self, ids: list[str]) -> int:
        """Back where they were; to the top when their folder has gone since."""
        with _lock, self._conn() as c:
            n = sum(c.execute("UPDATE chats SET deleted_at = '' WHERE id = ?", (i,)).rowcount for i in ids)
            c.execute("UPDATE chats SET folder = '' WHERE folder != '' AND folder NOT IN (SELECT id FROM folders)")
            return n

    def purge(self, days: int = KEEP_DELETED_DAYS, ids: list[str] | None = None) -> int:
        """Gone for good: what waited `days` in Recently deleted, or these (already deleted) ones now."""
        with self._conn() as c:
            if ids is None:
                since = (_dt.datetime.now() - _dt.timedelta(days=days)).isoformat(timespec="seconds")
                gone = [r[0] for r in c.execute("SELECT id FROM chats WHERE deleted_at != '' AND deleted_at < ?", (since,))]
            else:
                gone = [i for i in ids if c.execute("SELECT 1 FROM chats WHERE id = ? AND deleted_at != ''", (i,)).fetchone()]
        for i in gone:
            self.delete_chat(i)
        if ids is None:
            since = (_dt.datetime.now() - _dt.timedelta(days=KEEP_FLAGS_DAYS)).isoformat(timespec="seconds")
            with _lock, self._conn() as c:
                c.execute("DELETE FROM flags WHERE at < ?", (since,))
        return len(gone)

    def expire(self, days: int) -> int:
        """Into Recently deleted: every chat with nothing said in it for `days`,
        except a pinned one, one put in a folder, and one still being answered.
        0 days keeps everything."""
        if days <= 0:
            return 0
        since = (_dt.datetime.now() - _dt.timedelta(days=days)).isoformat(timespec="seconds")
        with _lock, self._conn() as c:
            return c.execute(
                "UPDATE chats SET deleted_at = ? WHERE deleted_at = '' AND pinned = 0 AND folder = '' AND updated_at < ? "
                "AND id NOT IN (SELECT chat_id FROM turns WHERE status IN ('thinking', 'waiting'))",
                (_now(), since)).rowcount

    def flag(self, tid: int, on: bool) -> bool:
        """Mark an answer wrong (or not after all). A copy of the question, the
        answer and the look-ups it made is kept apart, so clearing old chats
        does not take the evidence with it. False when it is not a written answer."""
        with _lock, self._conn() as c:
            t = c.execute("SELECT chat_id, text, steps FROM turns WHERE id = ? AND role = 'assistant' AND status = 'done'",
                          (tid,)).fetchone()
            if t is None:
                return False
            if not on:
                c.execute("DELETE FROM flags WHERE turn_id = ?", (tid,))
                return True
            q = c.execute("SELECT text FROM turns WHERE chat_id = ? AND role = 'user' AND id < ? ORDER BY id DESC LIMIT 1",
                          (t["chat_id"], tid)).fetchone()
            c.execute("INSERT OR REPLACE INTO flags (turn_id, chat_id, question, answer, steps, at) VALUES (?,?,?,?,?,?)",
                      (tid, t["chat_id"], q["text"] if q else "", t["text"], t["steps"], _now()))
            return True

    def flagged(self, cid: str) -> set[int]:
        with self._conn() as c:
            return {r[0] for r in c.execute("SELECT turn_id FROM flags WHERE chat_id = ?", (cid,))}

    def flags(self, days: int) -> list[dict]:
        """The answers marked wrong in the last `days`, newest first."""
        since = (_dt.datetime.now() - _dt.timedelta(days=days)).isoformat(timespec="seconds")
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM flags WHERE at >= ? ORDER BY at DESC", (since,))]

    def answered(self, days: int) -> int:
        """How many answers were written in the last `days` (chats deleted since and gone are not counted)."""
        since = (_dt.datetime.now() - _dt.timedelta(days=days)).isoformat(timespec="seconds")
        with self._conn() as c:
            return int(c.execute("SELECT COUNT(*) FROM turns WHERE role = 'assistant' AND status = 'done' "
                                 "AND created_at >= ?", (since,)).fetchone()[0])

    def pin(self, cid: str, on: bool) -> None:
        with _lock, self._conn() as c:
            c.execute("UPDATE chats SET pinned = ? WHERE id = ? AND deleted_at = ''", (1 if on else 0, cid))

    def move(self, ids: list[str], folder: str) -> int:
        """Into `folder` ('' = out of every folder). ValueError for a folder that is not there."""
        with _lock, self._conn() as c:
            if folder and not c.execute("SELECT 1 FROM folders WHERE id = ?", (folder,)).fetchone():
                raise ValueError("no such folder")
            return sum(c.execute("UPDATE chats SET folder = ? WHERE id = ? AND deleted_at = ''", (folder, i)).rowcount
                       for i in ids)

    # ---------------------------------------------------------------- folders
    def folders(self) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT id, name, parent, position FROM folders ORDER BY position, name")]

    def _chain(self, c: sqlite3.Connection, fid: str) -> list[str]:
        """This folder and every folder above it, nearest first."""
        out = []
        while fid and fid not in out and len(out) <= FOLDER_DEPTH + 1:
            out.append(fid)
            row = c.execute("SELECT parent FROM folders WHERE id = ?", (fid,)).fetchone()
            fid = row["parent"] if row else ""
        return out

    def new_folder(self, name: str, parent: str = "") -> str:
        fid = uuid.uuid4().hex[:12]
        with _lock, self._conn() as c:
            if parent and not c.execute("SELECT 1 FROM folders WHERE id = ?", (parent,)).fetchone():
                raise ValueError("no such folder")
            if len(self._chain(c, parent)) >= FOLDER_DEPTH:
                raise ValueError(f"folders go {FOLDER_DEPTH} deep at most")
            pos = c.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM folders WHERE parent = ?", (parent,)).fetchone()[0]
            c.execute("INSERT INTO folders (id, name, parent, position, created_at) VALUES (?,?,?,?,?)",
                      (fid, name, parent, pos, _now()))
        return fid

    def rename_folder(self, fid: str, name: str) -> None:
        with _lock, self._conn() as c:
            if not c.execute("UPDATE folders SET name = ? WHERE id = ?", (name, fid)).rowcount:
                raise ValueError("no such folder")

    def move_folder(self, fid: str, parent: str, position: int | None = None) -> None:
        """Into `parent` ('' = the top). Never into itself or a folder inside it."""
        with _lock, self._conn() as c:
            if not c.execute("SELECT 1 FROM folders WHERE id = ?", (fid,)).fetchone():
                raise ValueError("no such folder")
            if parent and not c.execute("SELECT 1 FROM folders WHERE id = ?", (parent,)).fetchone():
                raise ValueError("no such folder")
            if fid in self._chain(c, parent):
                raise ValueError("a folder cannot go inside itself")
            if len(self._chain(c, parent)) + self._depth_below(c, fid) >= FOLDER_DEPTH:
                raise ValueError(f"folders go {FOLDER_DEPTH} deep at most")
            if position is None:
                position = c.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM folders WHERE parent = ? AND id != ?",
                                     (parent, fid)).fetchone()[0]
            c.execute("UPDATE folders SET position = position + 1 WHERE parent = ? AND position >= ? AND id != ?",
                      (parent, position, fid))
            c.execute("UPDATE folders SET parent = ?, position = ? WHERE id = ?", (parent, position, fid))

    def _depth_below(self, c: sqlite3.Connection, fid: str, seen: int = 0) -> int:
        """How many levels of folders hang under this one, it included."""
        if seen > FOLDER_DEPTH:
            return seen
        kids = [r[0] for r in c.execute("SELECT id FROM folders WHERE parent = ?", (fid,))]
        return 1 + max((self._depth_below(c, k, seen + 1) for k in kids), default=0)

    def delete_folder(self, fid: str) -> None:
        """The folder goes; never its chats or the folders in it, which move up one."""
        with _lock, self._conn() as c:
            row = c.execute("SELECT parent FROM folders WHERE id = ?", (fid,)).fetchone()
            if not row:
                raise ValueError("no such folder")
            c.execute("UPDATE chats SET folder = ? WHERE folder = ?", (row["parent"], fid))
            c.execute("UPDATE folders SET parent = ? WHERE parent = ?", (row["parent"], fid))
            c.execute("DELETE FROM folders WHERE id = ?", (fid,))

    # ---------------------------------------------------------------- search
    def find(self, words: list[str], limit: int = 200) -> list[dict]:
        """Messages holding every word (case and accents aside), newest first:
        chat_id, turn id, text. Words of three letters or more go through the
        index; shorter ones, which a trigram cannot hold, are checked one by one."""
        words = [w for w in words if w][:12]
        if not words:
            return []
        long_ = [w for w in words if len(w) >= 3]
        short = [w for w in words if len(w) < 3]
        sql, args = ("SELECT t.chat_id, t.id, t.text FROM turns t JOIN chats ch ON ch.id = t.chat_id "
                     "WHERE ch.deleted_at = '' AND t.status != 'removed' AND t.aside != 'shown'"), []
        if long_ and self.fts:
            sql += " AND t.id IN (SELECT rowid FROM search WHERE search MATCH ?)"
            args.append(" AND ".join('"' + w.replace('"', '""') + '"' for w in long_))
        else:
            short = words
        for w in short:
            sql += " AND t.text LIKE ? ESCAPE '\\'"
            args.append("%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        sql += " ORDER BY t.id DESC LIMIT ?"
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, (*args, limit))]

    def titled(self, words: list[str], limit: int = 50) -> list[dict]:
        """Chats whose title holds every word."""
        words = [w for w in words if w][:12]
        if not words:
            return []
        sql = f"SELECT {self._ROW} FROM chats WHERE deleted_at = ''"
        args = []
        for w in words:
            sql += " AND title LIKE ? ESCAPE '\\'"
            args.append("%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql + " ORDER BY updated_at DESC LIMIT ?", (*args, limit))]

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
            c.execute("UPDATE chats SET came_from = ?, branch_of = ?, folder = (SELECT folder FROM chats WHERE id = ?) "
                      "WHERE id = ?", (cid, cid, cid, new))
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
