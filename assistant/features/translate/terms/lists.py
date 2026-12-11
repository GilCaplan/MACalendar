"""The word lists: `terms.db`, read only, made by `build.py`. No file, no lists."""
from __future__ import annotations

import os
import sqlite3
import threading
from dataclasses import dataclass

from assistant.features.translate import languages


@dataclass(frozen=True)
class Meaning:
    text: str                          # spelled out, in the language of the document
    gloss: str = ""                    # its usual name in the other language, when one is known
    field: str = ""                    # where it is used ("army", "medicine"), when the source says


def data_dir() -> str:
    return (os.environ.get("MACALENDAR_TRANSLATE_TERMS")
            or os.path.join(os.path.expanduser("~"), ".assistant_tools", "translate_terms"))


SCHEMA = """
CREATE TABLE IF NOT EXISTS short (lang TEXT, tgt TEXT, key TEXT, n INTEGER, meaning TEXT, gloss TEXT,
                                  field TEXT, sources TEXT);
CREATE INDEX IF NOT EXISTS short_key ON short (lang, tgt, key);
"""


class Lists:
    def __init__(self, path: str | None = None):
        path = path or os.path.join(data_dir(), "terms.db")
        self._lock = threading.Lock()
        self.db = (sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
                   if os.path.exists(path) else None)

    def meanings(self, short: str, src: str, tgt: str) -> list[Meaning]:
        if self.db is None:
            return []
        with self._lock:
            rows = self.db.execute("SELECT meaning, gloss, field FROM short WHERE lang=? AND tgt=? AND key=? ORDER BY n",
                                   (src, tgt, languages.get(src).fold(short))).fetchall()
        return [Meaning(m or g, g or "", f or "") for m, g, f in rows]
