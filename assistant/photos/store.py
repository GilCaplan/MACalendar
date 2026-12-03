"""Photo Finder's store: one SQLite file per user, owner-only.

`photos.db` (override `MACALENDAR_PHOTOS`, resolved through
`users.paths.resolve`) and a `photos_thumbs/` folder beside it. The folder
holding them is 0700 and every file 0600: face embeddings are biometric data
(DECISION.md), so nothing here is readable by another account on the machine.

What is kept, and nothing else:

- `sources`: what the user granted (a folder they picked, or a phone's photo
  library at the access level the OS reported). Consent IS a row here; no row,
  no reading (`consent.py`).
- `settings`: the user's own choices (K, session length, pause).
- `photos`: one row of METADATA per photo; never the original.
- `faces`, `people`, `person_model`: the people the user chose to name, the
  faces labelled with them and the model fitted on those labels.
- `skipped`: files the indexer refused, with a fixed reason code.

Every statement is a module-level constant with `?` parameters.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
import threading
import time
import uuid

DEFAULT_PATH = os.path.expanduser("~/.assistant_tools/photos.db")
THUMBS_DIR = "photos_thumbs"

_lock = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    path TEXT,
    device TEXT NOT NULL DEFAULT '',
    access TEXT NOT NULL,
    granted_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    rel_path TEXT NOT NULL DEFAULT '',
    asset_id TEXT NOT NULL DEFAULT '',
    sha TEXT NOT NULL DEFAULT '',
    size INTEGER,
    mtime REAL,
    width INTEGER,
    height INTEGER,
    orientation INTEGER,
    taken_at TEXT,
    date_source TEXT NOT NULL DEFAULT 'unknown',
    lat REAL,
    lon REAL,
    place TEXT,
    region TEXT,
    country TEXT,
    thumb TEXT,
    image_vec BLOB,
    faces_done INTEGER NOT NULL DEFAULT 0,
    indexed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS photos_taken ON photos(taken_at);
CREATE INDEX IF NOT EXISTS photos_source ON photos(source_id, rel_path);
CREATE TABLE IF NOT EXISTS photo_tags (
    photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (photo_id, tag)
);
CREATE TABLE IF NOT EXISTS people (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS faces (
    id TEXT PRIMARY KEY,
    photo_id TEXT NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    box TEXT NOT NULL,
    score REAL NOT NULL,
    embedding BLOB,
    cluster INTEGER,
    person_id TEXT REFERENCES people(id) ON DELETE SET NULL,
    label_source TEXT,
    confidence REAL,
    status TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS faces_person ON faces(person_id);
CREATE INDEX IF NOT EXISTS faces_photo ON faces(photo_id);
CREATE TABLE IF NOT EXISTS person_model (
    person_id TEXT PRIMARY KEY REFERENCES people(id) ON DELETE CASCADE,
    centroid BLOB NOT NULL,
    examples INTEGER NOT NULL,
    fitted_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluations (
    at REAL NOT NULL,
    report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS skipped (
    source_id TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    reason TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (source_id, rel_path)
);
"""

_ADD_SOURCE = ("INSERT INTO sources (id, kind, label, path, device, access, granted_at) "
               "VALUES (?, ?, ?, ?, ?, ?, ?)")
_UPDATE_SOURCE_ACCESS = "UPDATE sources SET access = ?, granted_at = ? WHERE id = ?"
_SOURCES = "SELECT id, kind, label, path, device, access, granted_at FROM sources ORDER BY granted_at"
_SOURCE = "SELECT id, kind, label, path, device, access, granted_at FROM sources WHERE id = ?"
_DELETE_SOURCE = "DELETE FROM sources WHERE id = ?"
_SOURCE_THUMBS = "SELECT thumb FROM photos WHERE source_id = ? AND thumb IS NOT NULL"
_DELETE_SOURCE_SKIPPED = "DELETE FROM skipped WHERE source_id = ?"
_GET_SETTING = "SELECT value FROM settings WHERE key = ?"
_SET_SETTING = ("INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value")
_COUNT_PHOTOS = "SELECT COUNT(*) FROM photos"
_COUNT_SOURCE_PHOTOS = "SELECT COUNT(*) FROM photos WHERE source_id = ?"
_COUNT_FACES = "SELECT COUNT(*) FROM faces"
_COUNT_PEOPLE = "SELECT COUNT(*) FROM people"
_COUNT_SKIPPED = "SELECT COUNT(*) FROM skipped"
_PERSON = "SELECT id, name, created_at FROM people WHERE id = ?"
_FORGET_FACES = "DELETE FROM faces WHERE person_id = ?"
_PERSON_FACE_IDS = "SELECT id FROM faces WHERE person_id = ?"
_SOURCE_FACE_IDS = ("SELECT f.id FROM faces f JOIN photos p ON p.id = f.photo_id "
                    "WHERE p.source_id = ?")
_FORGET_PERSON = "DELETE FROM people WHERE id = ?"
_SEEN = "SELECT id, size, mtime FROM photos WHERE source_id = ? AND rel_path = ?"
_SEEN_ASSET = "SELECT id FROM photos WHERE source_id = ? AND asset_id = ?"
_UPSERT_PHOTO = (
    "INSERT INTO photos (id, source_id, rel_path, asset_id, sha, size, mtime, width, height, "
    "orientation, taken_at, date_source, lat, lon, place, region, country, thumb, indexed_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
    "ON CONFLICT(id) DO UPDATE SET sha = excluded.sha, size = excluded.size, "
    "mtime = excluded.mtime, width = excluded.width, height = excluded.height, "
    "orientation = excluded.orientation, taken_at = excluded.taken_at, "
    "date_source = excluded.date_source, lat = excluded.lat, lon = excluded.lon, "
    "place = excluded.place, region = excluded.region, country = excluded.country, "
    "thumb = excluded.thumb, faces_done = 0, indexed_at = excluded.indexed_at")
_CLEAR_SKIP = "DELETE FROM skipped WHERE source_id = ? AND rel_path = ?"
_ADD_SKIP = ("INSERT INTO skipped (source_id, rel_path, reason, at) VALUES (?, ?, ?, ?) "
             "ON CONFLICT(source_id, rel_path) DO UPDATE SET reason = excluded.reason, at = excluded.at")
_SKIPPED_BY_REASON = "SELECT reason, COUNT(*) AS n FROM skipped GROUP BY reason ORDER BY reason"
_PHOTO = "SELECT * FROM photos WHERE id = ?"
_GONE_PATHS = "SELECT id, rel_path, thumb FROM photos WHERE source_id = ?"
_DELETE_PHOTO = "DELETE FROM photos WHERE id = ?"


def work_name(photo_id: str) -> str:
    """A phone photo's working copy, beside its thumbnail."""
    return f"work_{photo_id}.jpg"


def face_crop_name(face_id: str) -> str:
    return f"face_{face_id}.jpg"


def store_path() -> str:
    from assistant.users import paths
    return paths.resolve(os.environ.get("MACALENDAR_PHOTOS") or DEFAULT_PATH)


def new_id() -> str:
    return uuid.uuid4().hex


def _private_dir(path: str) -> None:
    os.makedirs(path, mode=0o700, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o700)


def _private_file(path: str) -> None:
    """Create `path` owner-only if it does not exist, and make it owner-only if it does."""
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


class PhotoStore:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or store_path()
        self.base = os.path.dirname(os.path.abspath(self.path))
        self.thumbs = os.path.join(self.base, THUMBS_DIR)
        os.makedirs(self.base, exist_ok=True)
        with _lock:
            _private_file(self.path)
            with self.conn() as c:
                c.executescript(_SCHEMA)

    @contextlib.contextmanager
    def conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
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

    def thumbs_dir(self) -> str:
        _private_dir(self.thumbs)
        return self.thumbs

    # ------------------------------------------------------------ sources

    def add_source(self, kind: str, *, label: str = "", path: str | None = None,
                   device: str = "", access: str = "granted") -> dict:
        sid = new_id()
        with self.conn() as c:
            c.execute(_ADD_SOURCE, (sid, kind, label, path, device, access, time.time()))
        return self.source(sid)

    def set_access(self, source_id: str, access: str) -> dict | None:
        with self.conn() as c:
            c.execute(_UPDATE_SOURCE_ACCESS, (access, time.time(), source_id))
        return self.source(source_id)

    def sources(self) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute(_SOURCES)]

    def source(self, source_id: str) -> dict | None:
        with self.conn() as c:
            row = c.execute(_SOURCE, (source_id,)).fetchone()
        return dict(row) if row else None

    def remove_source(self, source_id: str) -> bool:
        """Forget a source and everything indexed from it (photos, faces, thumbnails)."""
        with self.conn() as c:
            thumbs = [r[0] for r in c.execute(_SOURCE_THUMBS, (source_id,))]
            thumbs += [face_crop_name(r[0]) for r in c.execute(_SOURCE_FACE_IDS, (source_id,))]
            gone = c.execute(_DELETE_SOURCE, (source_id,)).rowcount
            c.execute(_DELETE_SOURCE_SKIPPED, (source_id,))
        for name in thumbs:
            self._unlink_thumb(name)
        return bool(gone)

    def _unlink_thumb(self, name: str) -> None:
        if not name or os.sep in name or name.startswith("."):
            return
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(self.thumbs, name))
        if name.endswith(".jpg") and not name.startswith("face_"):       # its working copy, if any
            with contextlib.suppress(OSError):
                os.unlink(os.path.join(self.thumbs, work_name(name[:-4])))

    # ------------------------------------------------------------ settings

    def setting(self, key: str, default: str | None = None) -> str | None:
        with self.conn() as c:
            row = c.execute(_GET_SETTING, (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.conn() as c:
            c.execute(_SET_SETTING, (key, str(value)))

    # ------------------------------------------------------------ counts

    def counts(self) -> dict:
        with self.conn() as c:
            return {"photos": c.execute(_COUNT_PHOTOS).fetchone()[0],
                    "faces": c.execute(_COUNT_FACES).fetchone()[0],
                    "people": c.execute(_COUNT_PEOPLE).fetchone()[0],
                    "skipped": c.execute(_COUNT_SKIPPED).fetchone()[0]}

    def source_count(self, source_id: str) -> int:
        with self.conn() as c:
            return c.execute(_COUNT_SOURCE_PHOTOS, (source_id,)).fetchone()[0]

    # ------------------------------------------------------------ photos

    def seen(self, source_id: str, rel_path: str) -> dict | None:
        with self.conn() as c:
            row = c.execute(_SEEN, (source_id, rel_path)).fetchone()
        return dict(row) if row else None

    def seen_asset(self, source_id: str, asset_id: str) -> str | None:
        with self.conn() as c:
            row = c.execute(_SEEN_ASSET, (source_id, asset_id)).fetchone()
        return row[0] if row else None

    def write_private(self, name: str, data: bytes) -> None:
        """One owner-only file in the thumbnails folder (a thumbnail or a face crop)."""
        if not name or os.sep in name or name.startswith("."):
            raise ValueError("bad file name")
        fd = os.open(os.path.join(self.thumbs_dir(), name), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)

    def put_photo(self, row: dict, thumb: bytes | None, work: bytes | None = None) -> None:
        """Insert or refresh one photo's metadata and write its thumbnail (0600),
        and its working copy when its original stays on a phone."""
        name = None
        if thumb:
            name = row["id"] + ".jpg"
            self.write_private(name, thumb)
        if work:
            self.write_private(work_name(row["id"]), work)
        with self.conn() as c:
            c.execute(_UPSERT_PHOTO, (
                row["id"], row["source_id"], row.get("rel_path", ""), row.get("asset_id", ""),
                row.get("sha", ""), row.get("size"), row.get("mtime"), row.get("width"),
                row.get("height"), row.get("orientation"), row.get("taken_at"),
                row.get("date_source", "unknown"), row.get("lat"), row.get("lon"),
                row.get("place"), row.get("region"), row.get("country"), name, time.time()))
            c.execute(_CLEAR_SKIP, (row["source_id"], row.get("rel_path") or row.get("asset_id", "")))

    def skip(self, source_id: str, rel_path: str, reason: str) -> None:
        with self.conn() as c:
            c.execute(_ADD_SKIP, (source_id, rel_path, reason, time.time()))

    def skipped_by_reason(self) -> dict:
        with self.conn() as c:
            return {r["reason"]: r["n"] for r in c.execute(_SKIPPED_BY_REASON)}

    def photo(self, photo_id: str) -> dict | None:
        with self.conn() as c:
            row = c.execute(_PHOTO, (photo_id,)).fetchone()
        return dict(row) if row else None

    def thumb_hash(self, photo_id: str) -> int | None:
        """The dhash of a photo's thumbnail (imaging.dhash), or None."""
        from assistant.photos import imaging
        tp = self.thumb_path(photo_id)
        if not tp:
            return None
        try:
            with open(tp, "rb") as f:
                return imaging.dhash(imaging.load_rgb(f.read(), max_bytes=4 << 20, max_pixels=4_000_000))
        except (imaging.Skip, OSError):
            return None

    def work_path(self, photo_id: str) -> str | None:
        """A phone photo's working copy (WORK_PX a side), if one was sent."""
        if not photo_id.isalnum():
            return None
        path = os.path.join(self.thumbs, work_name(photo_id))
        return path if os.path.isfile(path) else None

    def thumb_path(self, photo_id: str) -> str | None:
        p = self.photo(photo_id)
        if not p or not p["thumb"]:
            return None
        path = os.path.join(self.thumbs, p["thumb"])
        return path if os.path.isfile(path) else None

    def prune(self, source_id: str, keep: set[str]) -> int:
        """Drop rows of a folder source whose file is no longer there."""
        with self.conn() as c:
            gone = [r for r in c.execute(_GONE_PATHS, (source_id,)) if r["rel_path"] not in keep]
            for r in gone:
                c.execute(_DELETE_PHOTO, (r["id"],))
        for r in gone:
            self._unlink_thumb(r["thumb"])
        return len(gone)

    # ------------------------------------------------------------ people

    def forget_person(self, person_id: str) -> bool:
        """Delete a person: their name, every face tagged with them (by the user
        or automatically, embeddings included) and their model entry."""
        with self.conn() as c:
            if c.execute(_PERSON, (person_id,)).fetchone() is None:
                return False
            crops = [face_crop_name(r[0]) for r in c.execute(_PERSON_FACE_IDS, (person_id,))]
            c.execute(_FORGET_FACES, (person_id,))
            c.execute(_FORGET_PERSON, (person_id,))
        for name in crops:
            self._unlink_thumb(name)
        return True

    # ------------------------------------------------------------ the whole index

    def delete_index(self, *, keep_sources: bool = True) -> None:
        """Delete every photo row, face, person, model entry and thumbnail.

        Consent is a separate choice: by default the granted sources stay and
        indexing is PAUSED, so the index is not rebuilt behind the user's back;
        `keep_sources=False` forgets the grants too (the file itself goes)."""
        with _lock:
            sources = self.sources() if keep_sources else []
            for suffix in ("", "-journal", "-wal", "-shm"):
                with contextlib.suppress(OSError):
                    os.unlink(self.path + suffix)
            shutil.rmtree(self.thumbs, ignore_errors=True)
            with contextlib.suppress(OSError):          # the object index beside it (vector_index)
                os.unlink(os.path.join(self.base, "objects.faiss"))
            _private_file(self.path)
            with self.conn() as c:
                c.executescript(_SCHEMA)
                for s in sources:
                    c.execute(_ADD_SOURCE, (s["id"], s["kind"], s["label"], s["path"],
                                            s["device"], s["access"], s["granted_at"]))
                if keep_sources:
                    c.execute(_SET_SETTING, ("paused", "1"))
