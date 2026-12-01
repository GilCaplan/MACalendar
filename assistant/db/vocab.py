"""The personal vocabulary as rows: the store half (DEVQA Q99 step 4).

`stt/vocab.py` keeps every rule of the vocabulary (matching, learning,
aliases); this keeps its document as rows: one per word, in order, and the
settings beside them. A save writes only what CHANGED, in one transaction, and
moves `version`, so two processes writing one vocabulary (the calendar window
and the server) see each other's change instead of overwriting it, and a
replica receives the handful of rows that moved rather than the whole list.
"""
from __future__ import annotations

import json
import logging
import time

from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger(__name__)

_SETTINGS = ("auto_correct", "learn_aliases", "threshold", "onboarded", "recent")

_SELECT_ENTRIES = "SELECT * FROM vocab_entries ORDER BY position, word"
_SELECT_SETTINGS = "SELECT key, value FROM vocab_settings"
_SELECT_VERSION = "SELECT value FROM vocab_settings WHERE key = 'version'"
_DELETE_ENTRY = "DELETE FROM vocab_entries WHERE word = ?"
_UPSERT_ENTRY = (
    "INSERT INTO vocab_entries (word, aliases, hits, added, expands_to, label, position)"
    " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(word) DO UPDATE SET"
    " aliases = excluded.aliases, hits = excluded.hits, added = excluded.added,"
    " expands_to = excluded.expands_to, label = excluded.label, position = excluded.position")
_UPSERT_SETTING = ("INSERT INTO vocab_settings (key, value) VALUES (?, ?)"
                   " ON CONFLICT(key) DO UPDATE SET value = excluded.value")


class VocabRow(BaseModel):
    """One word, validated on the way in and out (Q99: a pydantic model per
    moved store), so a stored row always has the shape the matcher reads."""
    word: str = Field(min_length=1)
    aliases: list[str] = []
    hits: int = 0
    added: float | None = None
    expands_to: str = ""
    label: str = ""

    def doc(self) -> dict:
        """The file's shape: `expands_to` and `label` only when set."""
        d = {"word": self.word, "aliases": self.aliases, "hits": self.hits, "added": self.added}
        if self.expands_to:
            d["expands_to"] = self.expands_to
        if self.label:
            d["label"] = self.label
        return d


def _valid(rec) -> VocabRow | None:
    try:
        return VocabRow.model_validate(rec)
    except (ValidationError, TypeError) as e:
        logger.info("Vocabulary: dropped a row that is not a word: %s", e)
        return None


def _row(e: VocabRow, pos: int) -> tuple:
    return (e.word, json.dumps(e.aliases, ensure_ascii=False), e.hits, e.added,
            e.expands_to, e.label, pos)


class VocabMixin:
    def vocab_version(self) -> str:
        with self._conn() as conn:
            r = conn.execute(_SELECT_VERSION).fetchone()
        return r[0] if r else ""

    def vocab_doc(self) -> dict | None:
        """The vocabulary document, in the file's shape; None when never saved."""
        with self._conn() as conn:
            settings = {r[0]: r[1] for r in conn.execute(_SELECT_SETTINGS)}
            if "version" not in settings:
                return None
            rows = conn.execute(_SELECT_ENTRIES).fetchall()
        doc = {k: json.loads(settings[k]) for k in _SETTINGS if k in settings}
        entries = []
        for r in rows:
            try:
                aliases = json.loads(r["aliases"] or "[]")
            except ValueError:
                aliases = []
            e = _valid({**dict(r), "aliases": aliases})
            if e is not None:
                entries.append(e.doc())
        doc["entries"] = entries
        return doc

    def save_vocab_doc(self, doc: dict) -> str:
        """Make the stored vocabulary `doc`, writing only what differs; the new
        version."""
        version = f"{time.time():.6f}"
        seen: set[str] = set()
        entries = []
        for rec in doc.get("entries") or []:
            e = _valid(rec)
            if e is not None and e.word not in seen:
                seen.add(e.word)
                entries.append(e)
        with self._conn() as conn:
            have = {r[0]: tuple(r) for r in conn.execute(
                "SELECT word, aliases, hits, added, expands_to, label, position FROM vocab_entries")}
            for word in set(have) - seen:
                conn.execute(_DELETE_ENTRY, (word,))
            for pos, e in enumerate(entries):
                row = _row(e, pos)
                if have.get(row[0]) != row:
                    conn.execute(_UPSERT_ENTRY, row)
            settings = {r[0]: r[1] for r in conn.execute(_SELECT_SETTINGS)}
            for k in _SETTINGS:
                if k in doc:
                    v = json.dumps(doc[k], ensure_ascii=False)
                    if settings.get(k) != v:
                        conn.execute(_UPSERT_SETTING, (k, v))
            conn.execute(_UPSERT_SETTING, ("version", version))
        return version
