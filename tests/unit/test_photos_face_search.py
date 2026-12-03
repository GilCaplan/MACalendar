"""Find a person by a picture of them: the picture's largest face against
every indexed face, in the folders and span picked, best first.

SYNTHETIC only: faces are random 128-number vectors around invented centres;
the "picture" is never decoded (the face model is stood in for); no real
face, photo or name is used."""
from __future__ import annotations

import datetime as dt
import io
import os
import time

import numpy as np
import pytest
from flask import Flask

from assistant.photos import face_search, faces, routes
from assistant.photos.store import PhotoStore

RNG = np.random.default_rng(11)


def _unit(v):
    return (v / np.linalg.norm(v)).astype(np.float32)


ME, OTHER = _unit(RNG.normal(size=128)), _unit(RNG.normal(size=128))


def _near(c, noise=0.15):
    return _unit(c + noise * RNG.normal(size=128) / np.sqrt(128) * 4)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    s = PhotoStore()
    with s.conn() as c:
        for sid in ("home", "drive"):
            c.execute("INSERT INTO sources (id, kind, path, access, granted_at) VALUES (?,'folder','/x','granted',0)",
                      (sid,))
    return s


def _photo(store, source, taken, vecs):
    pid = os.urandom(8).hex()
    with store.conn() as c:
        c.execute("INSERT INTO photos (id, source_id, rel_path, taken_at, faces_done, indexed_at) VALUES (?,?,?,?,1,?)",
                  (pid, source, pid, taken, time.time()))
        for v in vecs:
            c.execute("INSERT INTO faces (id, photo_id, box, score, embedding) VALUES (?,?,?,?,?)",
                      (os.urandom(8).hex(), pid, "[0,0,1,1]", 0.9, v.tobytes()))
    return pid


def test_the_photos_with_that_face_come_first_in_the_folders_and_span_picked(store):
    today = dt.date(2026, 12, 3)
    mine_recent = _photo(store, "home", "2026-11-20 10:00", [_near(ME), _near(OTHER)])   # me with a friend
    mine_old = _photo(store, "drive", "2024-05-01", [_near(ME)])
    _photo(store, "home", "2026-11-25", [_near(OTHER)])                               # not me
    mine_undated = _photo(store, "home", None, [_near(ME)])
    got = face_search.search(store, ME, k=10)
    assert {p["id"] for p in got["photos"] if p["match"] == "same person"} == {mine_recent, mine_old, mine_undated}
    first, last = face_search.span("month", today=today)
    got = face_search.search(store, ME, first=first, last=last)
    assert [p["id"] for p in got["photos"]] == [mine_recent] and got["undated_left_out"] == 1
    got = face_search.search(store, ME, sources=["drive"])
    assert [p["id"] for p in got["photos"]] == [mine_old]
    assert got["photos"][0]["similarity"] > got["threshold"]


def test_spans_and_k_are_checked():
    assert face_search.span("year", today=dt.date(2026, 12, 3)) == (dt.date(2025, 12, 2), dt.date(2026, 12, 3))
    assert face_search.span("", "2026-01-01", "") == (dt.date(2026, 1, 1), None)
    with pytest.raises(face_search.FaceSearchError):
        face_search.span("decade")
    with pytest.raises(face_search.FaceSearchError):
        face_search.span("", "01/01/2026")


def test_the_route_reads_the_picture_and_answers_without_keeping_it(store, monkeypatch):
    _photo(store, "home", "2026-11-20", [_near(ME)])
    monkeypatch.setattr(faces, "available", lambda: True)
    monkeypatch.setattr(face_search.imaging, "load_rgb", lambda data, **kw: np.zeros((8, 8, 3), np.uint8))
    crop = np.zeros((112, 112, 3), np.uint8)
    monkeypatch.setattr(faces, "faces_in", lambda rgb: [{"box": [0, 0, 4, 4], "score": 0.9, "embedding": ME, "crop": crop},
                                                        {"box": [0, 0, 1, 1], "score": 0.9, "embedding": OTHER, "crop": crop}])
    monkeypatch.setattr(faces, "embed", lambda c: ME)
    app = Flask(__name__)
    app.register_blueprint(routes.blueprint)
    client = app.test_client()
    r = client.post("/photos/search/face", data={"image": (io.BytesIO(b"x"), "me.jpg"), "sources": "home", "k": "5"},
                    content_type="multipart/form-data")
    body = r.get_json()
    assert r.status_code == 200 and len(body["photos"]) == 1 and body["photos"][0]["thumb"].startswith("/photos/thumb/")
    assert client.post("/photos/search/face", data={}, content_type="multipart/form-data").status_code == 400
    r = client.post("/photos/search/face", data={"image": (io.BytesIO(b"x"), "me.jpg"), "sources": "nope"},
                    content_type="multipart/form-data")
    assert r.status_code == 400
    monkeypatch.setattr(faces, "faces_in", lambda rgb: [])
    r = client.post("/photos/search/face", data={"image": (io.BytesIO(b"x"), "me.jpg")}, content_type="multipart/form-data")
    assert r.status_code == 400 and "No face" in r.get_json()["error"]


def test_the_largest_face_is_the_widest_times_the_tallest_and_its_mirror_is_kept(monkeypatch):
    """A face box is [x, y, width, height]; it was read as corners, so a small
    face far into the picture could be 'the largest' (a background face in a
    selfie was searched for instead of the person in front)."""
    big = {"box": [10, 10, 300, 360], "score": 0.9, "embedding": np.eye(128, dtype=np.float32)[0], "crop": np.zeros((112, 112, 3), np.uint8)}
    small_far = {"box": [900, 900, 40, 50], "score": 0.9, "embedding": np.eye(128, dtype=np.float32)[1],
                 "crop": np.zeros((112, 112, 3), np.uint8)}
    monkeypatch.setattr(faces, "available", lambda: True)
    monkeypatch.setattr(face_search.imaging, "load_rgb", lambda data, **kw: np.zeros((8, 8, 3), np.uint8))
    monkeypatch.setattr(faces, "faces_in", lambda rgb: [small_far, big])
    monkeypatch.setattr(faces, "embed", lambda crop: np.eye(128, dtype=np.float32)[2])
    v = face_search.query_face(b"x")
    assert v.shape == (2, 128) and v[0][0] == 1 and v[1][2] == 1, "the big face, and its mirror"


def test_a_face_on_its_side_is_turned_until_found(monkeypatch):
    seen = []
    tilted = {"box": [0, 0, 50, 50], "score": 0.81, "embedding": np.zeros(128, np.float32),
              "crop": np.zeros((112, 112, 3), np.uint8)}
    upright = {**tilted, "score": 0.97, "embedding": np.ones(128, np.float32)}
    monkeypatch.setattr(faces, "available", lambda: True)
    monkeypatch.setattr(face_search.imaging, "load_rgb", lambda data, **kw: np.zeros((4, 6, 3), np.uint8))
    monkeypatch.setattr(faces, "faces_in", lambda rgb: seen.append(rgb.shape) or ([upright] if rgb.shape[0] == 6 else [tilted]))
    monkeypatch.setattr(faces, "embed", lambda crop: np.ones(128, np.float32))
    v = face_search.query_face(b"x")
    assert len(seen) == 4, "every way up is tried"
    assert v[0][0] == 1, "the surest face (found upright after a turn) is the one searched for"


def test_a_line_round_a_person_picks_their_face_not_the_largest(monkeypatch):
    big = {"box": [10, 10, 300, 300], "score": 0.95, "embedding": np.eye(128, dtype=np.float32)[0],
           "crop": np.zeros((112, 112, 3), np.uint8)}
    small = {"box": [700, 100, 60, 60], "score": 0.9, "embedding": np.eye(128, dtype=np.float32)[1],
             "crop": np.zeros((112, 112, 3), np.uint8)}
    monkeypatch.setattr(faces, "available", lambda: True)
    monkeypatch.setattr(face_search.imaging, "load_rgb", lambda data, **kw: np.zeros((400, 800, 3), np.uint8))
    monkeypatch.setattr(faces, "faces_in", lambda rgb: [big, small] if rgb.shape[:2] == (400, 800) else [])
    monkeypatch.setattr(faces, "embed", lambda crop: np.zeros(128, np.float32))
    ring = [[0.84, 0.2], [0.99, 0.2], [0.99, 0.5], [0.84, 0.5]]           # round the small face only
    assert face_search.query_face(b"x", ring)[0][1] == 1
    assert face_search.query_face(b"x")[0][0] == 1, "no line: the largest face"
    with pytest.raises(face_search.FaceSearchError):
        face_search.query_face(b"x", [[0.4, 0.8], [0.5, 0.8], [0.5, 0.95], [0.4, 0.95]])   # round nobody
