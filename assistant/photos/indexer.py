"""Building the index: one granted folder at a time, incrementally, resumably.

A first index of a big library runs a long time, so it follows the project's
long-run rule (`assistant/checkpoint.py`): one unit per line, flushed before
the next, a progress line with a rate and an ETA, and a re-run resumes. The
checkpoint key is a HASH of the file's place and version, never its name, so
the checkpoint folder holds nothing personal.

Before every file the indexer asks `consent.allowed()`: the folder is still
granted, indexing is not paused, and the file really is inside the folder
(links resolved). Pausing or removing a source stops a run at the next file.

Incremental: a file whose size and modification time match its row is not
read again; a file that disappeared from a folder loses its row and thumbnail.
Only phones send their photos themselves (`add_phone_items`), already limited
by the OS permission.
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import logging
import os
import threading

from assistant.photos import consent, gazetteer, imaging
from assistant.photos.store import PhotoStore

logger = logging.getLogger(__name__)

_run_lock = threading.Lock()
_state: dict = {"running": False, "done": 0, "total": 0, "skipped": 0, "eta_s": None,
                "stopped": None}


def state() -> dict:
    return dict(_state)


def photo_id(source_id: str, key: str) -> str:
    return hashlib.sha256(f"{source_id}\x00{key}".encode()).hexdigest()[:32]


def _limits():
    cfg = consent._config()
    return cfg.max_file_mb * 1024 * 1024, cfg.max_pixels


def _file_date(st: os.stat_result) -> tuple[str, str]:
    birth = getattr(st, "st_birthtime", None)          # macOS / BSD: when the file was created
    if birth:
        return _dt.datetime.fromtimestamp(birth).isoformat(timespec="seconds"), "os"
    return _dt.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"), "file"


def _walk(root: str):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith(".") or not name.lower().endswith(imaging.EXTENSIONS):
                continue
            yield os.path.relpath(os.path.join(dirpath, name), root)


_UNPLACED = "SELECT id, lat, lon FROM photos WHERE lat IS NOT NULL AND lon IS NOT NULL AND place IS NULL"
_SET_PLACE = "UPDATE photos SET place = ?, region = ?, country = ? WHERE id = ?"


def fill_places(store: PhotoStore) -> int:
    """Name the place of photos read before the place names were installed
    (their GPS was kept, the name was not looked up). Returns how many."""
    if not gazetteer.available():
        return 0
    with store.conn() as c:
        rows = [dict(r) for r in c.execute(_UNPLACED)]
    named = []
    for r in rows:
        found = gazetteer.place(r["lat"], r["lon"])
        if found:
            named.append((found.get("place"), found.get("region"), found.get("country"), r["id"]))
    if named:
        with store.conn() as c:
            c.executemany(_SET_PLACE, named)
    return len(named)


def _place(meta: dict) -> dict:
    found = gazetteer.place(meta.get("lat"), meta.get("lon")) or {}
    return {"place": found.get("place"), "region": found.get("region"),
            "country": found.get("country")}


def index_file(store: PhotoStore, source: dict, rel: str, *, max_bytes: int,
               max_pixels: int) -> str:
    """Index one file of a granted folder. Returns "new", "same", "skipped" or "refused"."""
    path = os.path.join(source["path"], rel)
    if consent.allowed(store, path) is None:
        return "refused"
    try:
        st = os.stat(path)
    except OSError:
        store.skip(source["id"], rel, imaging.UNREADABLE)
        return "skipped"
    seen = store.seen(source["id"], rel)
    if seen and seen["size"] == st.st_size and seen["mtime"] == st.st_mtime:
        return "same"
    if st.st_size > max_bytes:
        store.skip(source["id"], rel, imaging.TOO_BIG)
        return "skipped"
    try:
        with open(path, "rb") as f:
            data = f.read(max_bytes + 1)
        meta = imaging.read(data, max_bytes=max_bytes, max_pixels=max_pixels)
    except imaging.Skip as s:
        store.skip(source["id"], rel, s.reason)
        return "skipped"
    except OSError:
        store.skip(source["id"], rel, imaging.UNREADABLE)
        return "skipped"
    taken, how = (meta["taken_at"], "exif") if meta["taken_at"] else _file_date(st)
    row = {"id": photo_id(source["id"], rel), "source_id": source["id"], "rel_path": rel,
           "sha": hashlib.sha256(data).hexdigest(), "size": st.st_size, "mtime": st.st_mtime,
           "width": meta["width"], "height": meta["height"], "orientation": meta["orientation"],
           "taken_at": taken, "date_source": how, "lat": meta["lat"], "lon": meta["lon"],
           **_place(meta)}
    store.put_photo(row, meta["thumb"])
    return "new"


def run(store: PhotoStore, source_id: str | None = None, *, progress_every: int = 25) -> dict:
    """Index every granted folder (or one). One run at a time per process."""
    from assistant.checkpoint import Checkpoint
    if not _run_lock.acquire(blocking=False):
        return {"started": False, "reason": "already running"}
    counts = {"new": 0, "same": 0, "skipped": 0, "refused": 0, "removed": 0}
    try:
        max_bytes, max_pixels = _limits()
        folders = [s for s in store.sources()
                   if s["kind"] == consent.FOLDER and consent.readable(s)
                   and (source_id is None or s["id"] == source_id)]
        for source in folders:
            if consent.paused(store):
                _state["stopped"] = "paused"
                break
            rels = list(_walk(source["path"]))
            _state.update(running=True, done=0, total=len(rels), skipped=0, eta_s=None, stopped=None)
            ck = Checkpoint(f"photos_index_{photo_id(store.path, source['id'])[:16]}",
                            total=len(rels), every=progress_every)
            try:
                for i, rel in enumerate(rels):
                    try:
                        st = os.stat(os.path.join(source["path"], rel))
                    except OSError:
                        st = None
                    key = photo_id(source["id"], f"{rel}\x00{st.st_size if st else 0}\x00"
                                                 f"{st.st_mtime if st else 0}")
                    if ck.has(key) and store.seen(source["id"], rel):
                        counts["same"] += 1
                    else:
                        if consent.paused(store) or store.source(source["id"]) is None:
                            _state["stopped"] = "paused"
                            break
                        got = index_file(store, source, rel, max_bytes=max_bytes,
                                         max_pixels=max_pixels)
                        counts[got] += 1
                        if got != "refused":
                            ck.record(key, got)
                    _state.update(done=i + 1, skipped=counts["skipped"])
                else:
                    counts["removed"] += store.prune(source["id"], set(rels))
            finally:
                ck.finish()
        counts["placed"] = fill_places(store)
        return {"started": True, **counts, "stopped": _state.get("stopped")}
    finally:
        _state["running"] = False
        _run_lock.release()


def run_in_background(store: PhotoStore, source_id: str | None = None) -> bool:
    if _state["running"]:
        return False
    _state.update(running=True, done=0, total=0, skipped=0, stopped=None)
    threading.Thread(target=run, args=(store, source_id), daemon=True,
                     name="photos-index").start()
    return True


# ---------------------------------------------------------------- the phone

PHONE_ITEM_CAP = 200
THUMB_BYTES_CAP = 2 * 1024 * 1024


def _num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if lo <= v <= hi else None


def _iso(v) -> str | None:
    if not isinstance(v, str) or len(v) > 40:
        return None
    try:
        _dt.datetime.fromisoformat(v)
    except ValueError:
        return None
    return v


#: the capture time and size of every photo in a granted folder (to know a phone's copy of it)
_FOLDER_SHOTS = ("SELECT p.taken_at, p.width, p.height FROM photos p JOIN sources s ON s.id = p.source_id "
                 "WHERE s.kind = 'folder' AND p.taken_at IS NOT NULL")


def _instant(v) -> int | None:
    """A capture time as whole UTC seconds, when it says its offset; else None."""
    try:
        when = _dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return int(when.timestamp()) if when.tzinfo else None


def _on_pc(store: PhotoStore) -> set:
    """(instant, long side, short side) of each folder photo with a full capture time."""
    out = set()
    with store.conn() as c:
        for r in c.execute(_FOLDER_SHOTS):
            t = _instant(r["taken_at"])
            if t is not None and r["width"] and r["height"]:
                out.add((t, max(r["width"], r["height"]), min(r["width"], r["height"])))
    return out


def already_on_pc(shots: set, taken, width, height) -> bool:
    """A phone photo is one a folder already holds (a camera roll copied to the
    PC) when it was taken the same second and has the same size either way round."""
    t = _instant(taken)
    if t is None or not isinstance(width, int) or not isinstance(height, int):
        return False
    size = (max(width, height), min(width, height))
    return any((t + d, *size) in shots for d in (-1, 0, 1))


def add_phone_items(store: PhotoStore, source: dict, items: list) -> dict:
    """Photos a phone read itself (thumbnail + metadata), within its OS permission.

    The phone sends thumbnails, never originals. Every field is checked and a
    bad one is dropped (stored unknown), never coerced into something else.
    A photo a granted folder already holds (the same shot copied to the PC) is
    not kept twice: it is counted in `on_pc` and the folder's copy is used."""
    counts = {"new": 0, "skipped": 0, "on_pc": 0}
    shots = _on_pc(store)
    for item in items[:PHONE_ITEM_CAP]:
        if not isinstance(item, dict):
            counts["skipped"] += 1
            continue
        asset = item.get("asset_id")
        if not isinstance(asset, str) or not 0 < len(asset) <= 200:
            counts["skipped"] += 1
            continue
        if already_on_pc(shots, item.get("taken_at"), item.get("width"), item.get("height")):
            counts["on_pc"] += 1
            continue
        thumb = None
        raw = item.get("thumb")
        meta = {}
        if isinstance(raw, str) and len(raw) <= THUMB_BYTES_CAP * 4 // 3 + 4:
            try:
                meta = imaging.read(base64.b64decode(raw, validate=True),
                                    max_bytes=THUMB_BYTES_CAP, max_pixels=4_000_000, work=True)
                thumb = meta["thumb"]
            except (imaging.Skip, ValueError):
                store.skip(source["id"], asset, imaging.UNREADABLE)
                counts["skipped"] += 1
                continue
        taken = _iso(item.get("taken_at"))
        how = item.get("date_source") if item.get("date_source") in ("exif", "os") else "os"
        lat = _num(item.get("lat"), -90, 90)
        lon = _num(item.get("lon"), -180, 180)
        if lat is None or lon is None:
            lat = lon = None
        row = {"id": photo_id(source["id"], "asset:" + asset), "source_id": source["id"],
               "asset_id": asset, "taken_at": taken, "date_source": how if taken else "unknown",
               "lat": lat, "lon": lon,
               "width": int(_num(item.get("width"), 1, 200_000) or 0) or None,
               "height": int(_num(item.get("height"), 1, 200_000) or 0) or None,
               **_place({"lat": lat, "lon": lon})}
        store.put_photo(row, thumb, meta.get("work"))
        counts["new"] += 1
    return counts
