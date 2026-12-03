"""The object vectors' FAISS index (vector_index.py): added to as photos are
looked inside, rebuilt when a source's rows go, and the same answers as a
plain scan of the table. Vectors are random; no model or photo is used."""
from __future__ import annotations

import numpy as np
import pytest

from assistant.photos import consent, objects, vector_index
from assistant.photos.store import PhotoStore

pytest.importorskip("faiss")
DIM = objects.DIM


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "s" / "photos.db"))
    s = PhotoStore()
    objects.ensure_table(s)
    yield s
    vector_index.forget(s)


def _unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _photo(store, src, n, rng):
    pid = f"p{n:04d}"
    store.put_photo({"id": pid, "source_id": src, "rel_path": f"{pid}.jpg", "taken_at": "2025-01-01T10:00:00",
                     "date_source": "exif", "indexed_at": 0}, None)
    vecs = _unit(rng.normal(size=(len(objects.WINDOWS) + 1, DIM))).astype(np.float16)
    with store.conn() as c:
        rowid = c.execute("INSERT INTO object_vecs (photo_id, vecs) VALUES (?, ?)", (pid, vecs.tobytes())).lastrowid
    vector_index.add(store, rowid, vecs.astype(np.float32))
    return pid, vecs


def test_new_photos_are_added_and_found_like_a_plain_scan(store, tmp_path):
    rng = np.random.default_rng(3)
    (tmp_path / "a").mkdir()
    src = consent.add_folder(store, str(tmp_path / "a"), consent=True)["id"]
    made = [_photo(store, src, i, rng) for i in range(40)]
    target_id, target = made[17]
    q = _unit(target[5].astype(np.float32) + 0.05 * rng.normal(size=DIM)).astype(np.float32)
    got = vector_index.search(store, q, DIM)
    assert got[0][1]["photo_id"] == target_id
    scan = sorted(((float((v.astype(np.float32) @ q).max()), pid) for pid, v in made), reverse=True)
    assert [r["photo_id"] for _, r in got[:10]] == [pid for _, pid in scan[:10]]
    assert abs(got[0][0] - scan[0][0]) < 1e-2
    import os
    path = os.path.join(store.base, vector_index.FILE)
    assert os.path.isfile(path) and oct(os.stat(path).st_mode & 0o777) == "0o600"


def test_a_removed_source_leaves_the_index_on_its_next_use(store, tmp_path):
    rng = np.random.default_rng(4)
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
    a = consent.add_folder(store, str(tmp_path / "a"), consent=True)["id"]
    b = consent.add_folder(store, str(tmp_path / "b"), consent=True)["id"]
    _photo(store, a, 1, rng)
    gone, vecs = _photo(store, b, 2, rng)
    store.remove_source(b)
    got = vector_index.search(store, vecs[0].astype(np.float32), DIM)
    assert [r["photo_id"] for _, r in got] == ["p0001"]


def test_a_damaged_file_is_rebuilt_not_trusted(store, tmp_path):
    rng = np.random.default_rng(5)
    (tmp_path / "a").mkdir()
    src = consent.add_folder(store, str(tmp_path / "a"), consent=True)["id"]
    pid, vecs = _photo(store, src, 1, rng)
    vector_index.forget(store)
    import os
    with open(os.path.join(store.base, vector_index.FILE), "wb") as f:
        f.write(b"not an index")
    assert vector_index.search(store, vecs[0].astype(np.float32), DIM)[0][1]["photo_id"] == pid


def test_the_refresh_pass_reads_and_looks_inside_on_its_own(tmp_path, monkeypatch):
    from assistant.photos import autorun, faces, indexer, people
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "t" / "photos.db"))
    (tmp_path / "pics").mkdir()
    consent.add_folder(PhotoStore(), str(tmp_path / "pics"), consent=True)
    ran = []
    monkeypatch.setattr(indexer, "run", lambda s: ran.append("read") or {})
    monkeypatch.setattr(faces, "available", lambda: True)
    monkeypatch.setattr(people, "run", lambda s: ran.append("faces") or {})
    monkeypatch.setattr(objects, "available", lambda: True)
    monkeypatch.setattr(objects, "run", lambda s: ran.append("objects") or {})
    autorun.one_pass()
    assert ran == ["read", "faces", "objects"]
    ran.clear()
    consent.set_paused(PhotoStore(), True)
    autorun.one_pass()
    assert ran == [], "paused means nothing runs"
