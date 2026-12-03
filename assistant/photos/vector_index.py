"""The object vectors as a FAISS index, so a search does not read every
photo's vectors (Gil, 2026-12-03: "make it into a faiss where when new images
are uploaded they also get added").

The vectors stay in photos.db (`object_vecs`): that is the truth, removed
with its photo. This file is an accelerator beside it (`objects.faiss`,
0600): an inner-product index over unit vectors, so a score is the cosine.
Each photo's windows are added under ids `rowid * STRIDE + window`, so a hit
names its photo without a second table.

- **Added to as photos are looked inside** (`add`), and written to disk.
- **Rebuilt when it disagrees with the table** (`ensure`): a removed source
  takes rows out of the table, and the index is rebuilt from what is left the
  next time it is used. Rebuilding 10,000 photos is a second or two.
- **Without faiss installed**, `search` falls back to a plain matrix product
  over the table: slower at scale, identical results.
"""
from __future__ import annotations

import contextlib
import os
import threading

import numpy as np

from assistant.photos.store import PhotoStore

FILE = "objects.faiss"
STRIDE = 64                     # more than the windows a photo has
_lock = threading.Lock()
_cache: dict = {}               # store path -> (index, photos in it)

_ROWS = "SELECT rowid, vecs FROM object_vecs"
_COUNT = "SELECT COUNT(*) FROM object_vecs"
_BY_ROWID = ("SELECT o.rowid, o.photo_id, p.source_id, p.taken_at, p.rel_path, s.kind, s.path "
             "FROM object_vecs o JOIN photos p ON p.id = o.photo_id JOIN sources s ON s.id = p.source_id "
             "WHERE o.rowid IN ({})")


def _faiss():
    try:
        import faiss
    except ImportError:
        return None
    return faiss


def _path(store: PhotoStore) -> str:
    return os.path.join(store.base, FILE)


def _vecs(blob: bytes, dim: int) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float16).reshape(-1, dim).astype(np.float32)


def _ids(rowid: int, n: int) -> np.ndarray:
    return np.arange(n, dtype=np.int64) + np.int64(rowid) * STRIDE


def _build(store: PhotoStore, dim: int):
    faiss = _faiss()
    index = faiss.IndexIDMap2(faiss.IndexFlatIP(dim))
    n = 0
    with store.conn() as c:
        for r in c.execute(_ROWS):
            v = _vecs(r["vecs"], dim)
            index.add_with_ids(v, _ids(r["rowid"], len(v)))
            n += 1
    _save(store, index)
    return index, n


def _save(store: PhotoStore, index) -> None:
    faiss = _faiss()
    tmp = _path(store) + ".tmp"
    faiss.write_index(index, tmp)
    os.chmod(tmp, 0o600)
    os.replace(tmp, _path(store))


def _count(store: PhotoStore) -> int:
    with store.conn() as c:
        return int(c.execute(_COUNT).fetchone()[0])


def ensure(store: PhotoStore, dim: int):
    """The index, loaded or rebuilt so it holds exactly the table's photos; None without faiss."""
    faiss = _faiss()
    if faiss is None:
        return None
    with _lock:
        want = _count(store)
        got = _cache.get(store.path)
        if got and got[1] == want:
            return got[0]
        index, n = None, -1
        if os.path.isfile(_path(store)):
            with contextlib.suppress(Exception):          # a damaged file is rebuilt, never trusted
                index = faiss.read_index(_path(store))
                n = index.ntotal
        if index is None or index.d != dim or _photos_in(index) != want or n < 0:
            index, n = _build(store, dim)
        else:
            n = want
        _cache[store.path] = (index, n)
        return index


def _photos_in(index) -> int:
    if index.ntotal == 0:
        return 0
    ids = _faiss().vector_to_array(index.id_map)
    return len(np.unique(ids // STRIDE))


def add(store: PhotoStore, rowid: int, vecs: np.ndarray) -> None:
    """One photo's windows, added as it is looked inside (and kept on disk)."""
    if _faiss() is None:
        return
    index = ensure(store, vecs.shape[1])
    with _lock:
        if index is None:
            return
        ids = _ids(rowid, len(vecs))
        index.remove_ids(ids)                           # a photo looked at again replaces itself
        index.add_with_ids(np.ascontiguousarray(vecs, dtype=np.float32), ids)
        got = _cache.get(store.path)
        if got:
            _cache[store.path] = (index, _photos_in(index))
        _save(store, index)


def forget(store: PhotoStore) -> None:
    """Drop the cached index and its file (the whole index was deleted)."""
    with _lock:
        _cache.pop(store.path, None)
        with contextlib.suppress(OSError):
            os.unlink(_path(store))


def search(store: PhotoStore, q: np.ndarray, dim: int, *, windows: int = 4000) -> list[tuple[float, dict]]:
    """(best similarity, photo row) for the photos whose windows come closest
    to `q`, best first. FAISS when installed, else every row of the table."""
    index = ensure(store, dim)
    best: dict[int, float] = {}
    if index is not None and index.ntotal:
        scores, ids = index.search(q.reshape(1, -1).astype(np.float32), min(windows, index.ntotal))
        for s, i in zip(scores[0], ids[0], strict=True):
            if i < 0:
                continue
            rowid = int(i) // STRIDE
            if s > best.get(rowid, -2.0):
                best[rowid] = float(s)
    else:
        with store.conn() as c:
            for r in c.execute(_ROWS):
                best[r["rowid"]] = float((_vecs(r["vecs"], dim) @ q).max())
    if not best:
        return []
    out = []
    keys = list(best)
    with store.conn() as c:
        for start in range(0, len(keys), 500):
            part = keys[start:start + 500]
            for r in c.execute(_BY_ROWID.format(",".join("?" * len(part))), part):
                out.append((best[r["rowid"]], dict(r)))
    out.sort(key=lambda x: -x[0])
    return out
