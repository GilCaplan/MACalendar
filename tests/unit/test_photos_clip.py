"""Words about what is IN a photo (clip.py) and hiding shirtless photos.
The model files may be absent (CI): the parts that need them are stood in for
with fixed vectors; nothing reads a real photo."""
from __future__ import annotations

import numpy as np
import pytest
from flask import Flask

from assistant.photos import clip, consent, query, routes
from assistant.photos.store import PhotoStore


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "c" / "photos.db"))
    s = PhotoStore()
    (tmp_path / "f").mkdir()
    src = consent.add_folder(s, str(tmp_path / "f"), consent=True)["id"]
    for i in range(6):
        s.put_photo({"id": f"p{i}", "source_id": src, "rel_path": f"{i}.jpg", "taken_at": f"2025-0{i + 1}-01T10:00:00",
                     "date_source": "exif", "indexed_at": 0}, None)
    clip.ensure_table(s)
    rng = np.random.default_rng(1)
    vecs = clip._unit(rng.normal(size=(6, clip.DIM))).astype(np.float32)
    with s.conn() as c:
        for i in range(6):
            c.execute("INSERT INTO clip_vecs (photo_id, vec) VALUES (?, ?)", (f"p{i}", vecs[i].astype(np.float16).tobytes()))
    clip._matrix.clear()
    clip._hide.clear()
    monkeypatch.setattr(clip, "available", lambda: True)
    monkeypatch.setattr(clip, "text_vector", lambda words: vecs[2] if "dog" in words else vecs[4])
    yield s


def test_content_words_leave_out_phrasing_times_and_names():
    f = query.validate({"text": "photos of a red car at the beach last summer with Dana", "people": ["Dana"]})
    assert query.content_words(f, "", ["Dana"]) == "red car beach"
    assert query.content_words(query.validate({"text": "photos from 2024"}), "", []) == ""


def test_words_rank_by_what_is_in_the_photo_and_shirtless_ones_hide(store, monkeypatch):
    app = Flask(__name__)
    routes.register(app)
    monkeypatch.setattr(routes, "_log_search", lambda *a, **k: None)
    c = app.test_client()
    r = c.post("/photos/search", json={"request": "a dog", "k": 3}).get_json()
    assert r["results"][0]["id"] == "p2" and r["looks_like"] == "dog"
    assert r["results"][0]["why"]["looks_like"] == "dog"
    monkeypatch.setattr(clip, "hidden", lambda s: {"p2"})
    r = c.post("/photos/search", json={"request": "a dog", "k": 3}).get_json()
    assert "p2" not in [p["id"] for p in r["results"]] and r["hidden"] == 1
    assert len(r["results"]) <= 3
    r = c.post("/photos/search", json={"request": "a dog", "k": 3, "show_all": True}).get_json()
    assert r["results"][0]["id"] == "p2" and r["hidden"] == 0
    consent.update_settings(store, {"hide_shirtless": False})
    r = c.post("/photos/search", json={"request": "a dog", "k": 3}).get_json()
    assert r["results"][0]["id"] == "p2", "the setting off shows them"


def test_only_photos_with_a_face_are_checked_for_shirtless(store):
    assert clip.shirtless_scores(store) == {}, "no faces, nothing is judged"
    with store.conn() as c:
        c.execute("INSERT INTO faces (id, photo_id, box, score) VALUES ('f1', 'p1', '[0,0,1,1]', 0.9)")
    assert set(clip.shirtless_scores(store)) == {"p1"}


def test_any_number_of_results_up_to_200(store):
    from assistant.photos import face_search, objects
    assert face_search.MAX_K == objects.MAX_K == 200
    assert routes._more(10) == 20 and routes._more(200) == 200


def test_a_bursts_near_identical_shots_fold_into_its_first(store):
    """Photo Finder: a burst of one shot came back as five results. Taken within
    seconds AND alike: folded, the first saying how many. A shot a minute
    later, or a different picture a second later, stays its own result."""
    rng = np.random.default_rng(7)
    base = clip._unit(rng.normal(size=clip.DIM))
    other = clip._unit(rng.normal(size=clip.DIM))
    near = clip._unit(base + 0.05 * clip._unit(rng.normal(size=clip.DIM)))
    shots = {"b0": ("10:00:00", base), "b1": ("10:00:02", near), "b2": ("10:00:04", base),
             "late": ("10:05:00", base), "diff": ("10:00:01", other)}
    src = store.sources()[0]["id"]
    with store.conn() as c:
        for pid, (hms, v) in shots.items():
            c.execute("INSERT INTO photos (id, source_id, rel_path, taken_at, date_source, indexed_at) VALUES (?,?,?,?,?,0)",
                      (pid, src, pid + ".jpg", f"2025-08-01T{hms}", "exif"))
            c.execute("INSERT INTO clip_vecs (photo_id, vec) VALUES (?, ?)", (pid, v.astype(np.float16).tobytes()))
    clip._matrix.clear()
    got, folded = clip.bursts(store, [{"id": p} for p in ("b0", "diff", "b1", "late", "b2")])
    assert [p["id"] for p in got] == ["b0", "diff", "late"] and folded == 2
    assert got[0]["similar"] == 2 and "similar" not in got[1]
    assert routes._fold(store, [{"id": "b0"}, {"id": "b1"}], "1") == ([{"id": "b0"}, {"id": "b1"}], 0)
