"""Where translations are kept: the tab's own per-user file (`routes.store_path()`,
overridden by MACALENDAR_TRANSLATE) with a folder beside it for each job's files.

    <store>.files/<id>/source.<ext>    what was uploaded
    <store>.files/<id>/result.<ext>    the translation
    <store>.files/<id>/*.pdf           rendered copies for the page previews

Rows: `jobs` (status, progress, what was flagged) and `segments` (each unique
source segment and its translation, so the user can correct one). A correction
is stored as an EDIT and the job is queued to be rendered again: the translation
cache answers every other segment, so nothing else changes.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import sqlite3
import threading
import time
import uuid

from assistant.features.translate import markup
from assistant.features.translate.convert import OUT_FORMATS
from assistant.features.translate.errors import JobError
from assistant.features.translate.style import Style

JOB_ID = re.compile(r"^[0-9a-f]{12}$")
KEEP_TEXTS = 20
PLACES = ("L", "C", "R")        # where the user put a sentence on a page; '' is where it was
#: the columns kept as JSON, and what an empty one is
_JSON = {"flagged": "[]", "notes": "[]", "parts": "[]", "terms": "[]", "steps": "[]", "meant": "{}"}
#: columns added since the first version: a file made before one gets it when it is opened
_ADDED = (
    "ALTER TABLE jobs ADD COLUMN edits INTEGER DEFAULT 0",
    "ALTER TABLE jobs ADD COLUMN kind TEXT DEFAULT 'file'",
    "ALTER TABLE jobs ADD COLUMN style TEXT DEFAULT ''",
    "ALTER TABLE jobs ADD COLUMN attempts INTEGER DEFAULT 0",
    "ALTER TABLE jobs ADD COLUMN parts TEXT DEFAULT ''",
    "ALTER TABLE jobs ADD COLUMN terms TEXT DEFAULT '[]'",
    "ALTER TABLE jobs ADD COLUMN meant TEXT DEFAULT '{}'",
    "ALTER TABLE jobs ADD COLUMN steps TEXT DEFAULT '[]'",
    "ALTER TABLE segments ADD COLUMN trail TEXT DEFAULT '{}'",
    "ALTER TABLE segments ADD COLUMN place TEXT DEFAULT ''")
_COLUMNS_OF = {"jobs": "PRAGMA table_info(jobs)", "segments": "PRAGMA table_info(segments)"}
_UPDATE_JOB = ("UPDATE jobs SET name=?, fmt=?, out_fmt=?, src=?, tgt=?, status=?, done=?, total=?,"
               " error=?, flagged=?, notes=?, engine=?, result_ext=?, updated=?, edits=?, attempts=?, parts=?, terms=?, steps=?"
               " WHERE id=?")


def valid_id(jid) -> bool:
    """A job id is 12 hex characters, never a path: `..` as an id once made
    delete remove the user's whole data folder (QA C1)."""
    return isinstance(jid, str) and bool(JOB_ID.match(jid))


def put(path: pathlib.Path, data: bytes) -> None:
    """Write a file whole: whoever is reading the old one never sees half of the new."""
    part = path.with_name(f"{path.name}.{threading.get_ident()}.part")
    part.write_bytes(data)
    os.replace(part, path)


def _again(db, jid: str) -> None:
    """Back in the queue after a correction. `edits` counts them: a render that
    started before this one sees the count move and queues itself again (QA C15:
    the edit was lost when a running render finished as `done` over it)."""
    db.execute("UPDATE jobs SET status='queued', edits=edits+1, attempts=0, updated=? WHERE id=?", (time.time(), jid))


def _started(db, jid: str):
    """The job, once it has been translated; a draft has no sentences yet to change."""
    row = db.execute("SELECT status, terms, meant FROM jobs WHERE id=?", (jid,)).fetchone()
    if row is None or row["status"] == "draft":
        raise JobError("Its documents were changed: press Translate first.")
    return row


class JobStore:
    def __init__(self, path: str | os.PathLike):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.files = self.path.with_suffix(self.path.suffix + ".files")
        self.files.mkdir(exist_ok=True)
        self._lock = threading.Lock()
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, created REAL, name TEXT, fmt TEXT, out_fmt TEXT,
                    src TEXT, tgt TEXT, status TEXT, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
                    error TEXT DEFAULT '', flagged TEXT DEFAULT '[]', notes TEXT DEFAULT '[]',
                    engine TEXT DEFAULT '', result_ext TEXT DEFAULT '', updated REAL);
                CREATE TABLE IF NOT EXISTS segments (
                    job TEXT, i INTEGER, source TEXT, target TEXT, problems TEXT DEFAULT '',
                    edited INTEGER DEFAULT 0, PRIMARY KEY (job, i));
                CREATE TABLE IF NOT EXISTS usual (key TEXT PRIMARY KEY, value TEXT);
            """)
            for sql in _ADDED:
                _, _, table, _, _, column, *_ = sql.split()
                if column not in {r["name"] for r in db.execute(_COLUMNS_OF[table])}:
                    db.execute(sql)

    def _db(self):
        db = sqlite3.connect(str(self.path), timeout=30)
        db.row_factory = sqlite3.Row
        return db

    # ------------------------------------------------------------ jobs
    def create(self, name: str, data: bytes, fmt: str, out_fmt: str = "same",
               src: str | None = None, tgt: str | None = None, style: Style | None = None,
               kind: str = "file", status: str = "queued") -> str:
        if out_fmt not in OUT_FORMATS:
            raise JobError(f"Output must be one of: {', '.join(OUT_FORMATS)}.")
        jid = uuid.uuid4().hex[:12]
        d = self.files / jid
        d.mkdir(parents=True)
        (d / f"source.{fmt}").write_bytes(data)
        now = time.time()
        with self._lock, self._db() as db:
            db.execute("INSERT INTO jobs (id, created, name, fmt, out_fmt, src, tgt, status, updated, style, kind)"
                       " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (jid, now, name, fmt, out_fmt, src or "", tgt or "", status, now,
                        (style or Style.chosen()).dump(), kind))
        return jid

    def create_text(self, text: str, src: str | None, tgt: str | None) -> str:
        """A pasted text is a job like a file, so leaving the screen loses
        nothing. The last few are kept; the newest is what the tab shows."""
        jid = self.create("Pasted text", text.encode("utf-8"), "txt", "same", src, tgt, kind="text")
        with self._db() as db:
            old = [r["id"] for r in db.execute(
                "SELECT id FROM jobs WHERE kind='text' ORDER BY created DESC LIMIT -1 OFFSET ?", (KEEP_TEXTS,))]
        for j in old:
            self.delete(j)
        return jid

    def latest_text(self) -> dict | None:
        with self._db() as db:
            r = db.execute("SELECT * FROM jobs WHERE kind='text' ORDER BY created DESC LIMIT 1").fetchone()
        return _job(r) if r else None

    def get(self, jid: str) -> dict | None:
        if not valid_id(jid):
            return None
        with self._db() as db:
            r = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        return _job(r) if r else None

    def list(self) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM jobs WHERE kind='file' ORDER BY created DESC").fetchall()
        return [_job(r) for r in rows]

    _COLUMNS = ("name", "fmt", "out_fmt", "src", "tgt", "status", "done", "total", "error",
                "flagged", "notes", "engine", "result_ext", "updated", "edits", "attempts", "parts", "terms", "steps")

    def update(self, jid: str, **fields) -> None:
        """Merge `fields` into the job and write the whole row with one fixed
        statement (no SQL is assembled from names)."""
        unknown = set(fields) - set(self._COLUMNS)
        if unknown:
            raise ValueError(f"no such job field: {sorted(unknown)}")
        fields = {k: json.dumps(v, ensure_ascii=False) if k in _JSON else v for k, v in fields.items()}
        fields["updated"] = time.time()
        with self._lock, self._db() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                return
            merged = {k: fields.get(k, row[k]) for k in self._COLUMNS}
            db.execute(_UPDATE_JOB, (*merged.values(), jid))

    def set_parts(self, jid: str, parts: list[dict]) -> None:
        """The project's documents changed: it waits to be started again."""
        self.update(jid, parts=parts, fmt=parts[0]["fmt"], status="draft", error="", flagged=[], notes=[],
                    done=0, total=0, result_ext="", steps=[])
        with self._lock:
            (self.dir(jid) / "joined.pdf").unlink(missing_ok=True)

    def copy_look(self, jid: str, to: str) -> None:
        with self._lock, self._db() as db:
            db.execute("UPDATE jobs SET style=(SELECT style FROM jobs WHERE id=?) WHERE id=?", (jid, to))

    # ------------------------------------------------------------ the usual choices
    def usual(self) -> dict:
        """What a new translation starts with, as last chosen on any screen:
        `fonts`, `size`, `signatures`, `names`, `src`, `tgt`, `out` (each only
        once chosen). Kept here, on the main computer, so the phone starts
        where the PC left off."""
        with self._db() as db:
            out = {}
            for r in db.execute("SELECT key, value FROM usual"):
                try:
                    out[r["key"]] = json.loads(r["value"])
                except ValueError:
                    continue
            return out

    def set_usual(self, values: dict) -> None:
        with self._lock, self._db() as db:
            db.executemany("INSERT INTO usual (key, value) VALUES (?, ?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           [(k, json.dumps(v)) for k, v in values.items()])

    def set_style(self, jid: str, style: Style) -> None:
        """The look of a translation that has not been started yet."""
        with self._lock, self._db() as db:
            db.execute("UPDATE jobs SET style=? WHERE id=?", (style.dump(), jid))

    def delete(self, jid: str) -> bool:
        if not valid_id(jid):
            return False
        with self._lock, self._db() as db:
            n = db.execute("DELETE FROM jobs WHERE id=?", (jid,)).rowcount
            db.execute("DELETE FROM segments WHERE job=?", (jid,))
        if n:                                   # only a folder this store made, by its id
            folder = (self.files / jid).resolve()
            if folder.parent == self.files.resolve():
                shutil.rmtree(folder, ignore_errors=True)
        return bool(n)

    def retry(self, jid: str) -> bool:
        """A failed job back in the queue as it was: same documents, direction and
        look. What it translated before is in the cache, so it goes on from there."""
        with self._lock, self._db() as db:
            n = db.execute("UPDATE jobs SET status='queued', error='', attempts=0, updated=?"
                           " WHERE id=? AND status='failed'", (time.time(), jid)).rowcount
        return bool(n)

    def next_queued(self, kind: str = "file") -> str | None:
        with self._db() as db:
            r = db.execute("SELECT id FROM jobs WHERE status IN ('queued','running') AND kind=?"
                           " ORDER BY created LIMIT 1", (kind,)).fetchone()
        return r["id"] if r else None

    # ------------------------------------------------------------ files
    def dir(self, jid: str) -> pathlib.Path:
        if not valid_id(jid):
            raise JobError("No such translation.")
        return self.files / jid

    def result_path(self, jid: str) -> pathlib.Path | None:
        j = self.get(jid)
        if not j or not j["result_ext"]:
            return None
        p = self.dir(jid) / f"result.{j['result_ext']}"
        return p if p.exists() else None

    # ------------------------------------------------------------ segments
    def segments(self, jid: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM segments WHERE job=? ORDER BY i", (jid,)).fetchall()
        return [{"i": r["i"], "source": markup.plain(r["source"]), "target": markup.plain(r["target"]),
                 "problems": [p for p in r["problems"].split(",") if p], "edited": bool(r["edited"]),
                 "place": r["place"] or "", "trail": json.loads(r["trail"] or "{}")}
                for r in rows]

    def save_segments(self, jid: str, pairs: list[tuple[str, str]], flagged: dict[str, list],
                      trails: list[dict] | None = None) -> None:
        """`trails`, beside `pairs`: how each one got its translation (chain.Result.trails)."""
        trails = trails or [{}] * len(pairs)
        with self._lock, self._db() as db:
            edited, placed = self.overrides(jid, db), self.places(jid, db)
            db.execute("DELETE FROM segments WHERE job=?", (jid,))
            db.executemany("INSERT INTO segments (job, i, source, target, problems, edited, trail, place)"
                           " VALUES (?,?,?,?,?,?,?,?)", [
                (jid, i, s, edited.get(s, t), ",".join(flagged.get(s, [])), int(s in edited),
                 json.dumps(tr, ensure_ascii=False), placed.get(s, ""))
                for i, ((s, t), tr) in enumerate(zip(pairs, trails))])

    def edit_segment(self, jid: str, i: int, text: str) -> None:
        """The user's own translation for one segment. Stored marked: the words
        escaped; any picture or field in it is put back by the rebuild."""
        with self._lock, self._db() as db:
            _started(db, jid)
            n = db.execute("UPDATE segments SET target=?, edited=1, problems='' WHERE job=? AND i=?",
                           (markup.escape(text.strip()), jid, i)).rowcount
            if not n:
                raise JobError("That sentence is not part of this translation.")
            _again(db, jid)

    def restyle(self, jid: str, style: Style, out_fmt: str) -> None:
        """New fonts, size or kind of file for a finished translation: rebuilt
        from the cached sentences, nothing is translated again. Counted like a
        correction, so a render already under way runs once more with it. The
        finished file stays until the new one is there."""
        with self._lock, self._db() as db:
            db.execute("UPDATE jobs SET style=?, out_fmt=? WHERE id=?", (style.dump(), out_fmt, jid))
            _again(db, jid)

    def set_meaning(self, jid: str, short: str, meaning: str) -> None:
        """What an abbreviation stands for in this document, said by the user.
        Only the sentences it is in are translated again; "" = do not explain it."""
        with self._lock, self._db() as db:
            row = _started(db, jid)
            if short not in {t["short"] for t in json.loads(row["terms"] or "[]")}:
                raise JobError("That abbreviation is not in this document's list.")
            meant = {**json.loads(row["meant"] or "{}"), short: meaning.strip()}
            db.execute("UPDATE jobs SET meant=? WHERE id=?", (json.dumps(meant, ensure_ascii=False), jid))
            _again(db, jid)

    def place_segment(self, jid: str, i: int, place: str) -> None:
        """Where the user put one sentence on the page: left, centre or right of
        its text, or '' for where the translation put it. The file is drawn again;
        nothing is translated again."""
        if place not in ("", *PLACES):
            raise JobError("A sentence goes left, centre or right, or back where it was.")
        with self._lock, self._db() as db:
            _started(db, jid)
            if not db.execute("UPDATE segments SET place=? WHERE job=? AND i=?", (place, jid, i)).rowcount:
                raise JobError("That sentence is not part of this translation.")
            _again(db, jid)

    def places(self, jid: str, db=None) -> dict[str, str]:
        """{source: where the user put it}."""
        rows = (db or self._db()).execute("SELECT source, place FROM segments WHERE job=? AND place != ''", (jid,))
        return {r["source"]: r["place"] for r in rows}

    def overrides(self, jid: str, db=None) -> dict[str, str]:
        """{source: the user's own translation of it}."""
        rows = (db or self._db()).execute("SELECT source, target FROM segments WHERE job=? AND edited=1", (jid,))
        return {r["source"]: r["target"] for r in rows}


def _job(r) -> dict:
    d = dict(r)
    d.update({k: json.loads(d[k] or empty) for k, empty in _JSON.items()})
    d["style"] = json.loads(Style.load(d.get("style") or "").dump())
    return d
