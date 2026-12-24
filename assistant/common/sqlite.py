"""How the small per-user stores open their own SQLite file."""
from __future__ import annotations

import contextlib
import sqlite3


@contextlib.contextmanager
def session(path: str):
    """A connection with named columns: committed at the end, rolled back on an error, always closed."""
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
