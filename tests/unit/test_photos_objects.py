"""Find any object by a circled picture (objects.py): DINOv2 candidates,
then SIFT + RANSAC for the same object.

Every image is GENERATED: a random-textured "object" pasted into plain or
noisy scenes at different places and sizes; nothing reads a real photo. The
model-backed test runs only where the model file is installed."""
from __future__ import annotations

import io

import numpy as np
import pytest

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from assistant.photos import consent, objects  # noqa: E402
from assistant.photos.store import PhotoStore  # noqa: E402

RNG = np.random.default_rng(7)


def _object(seed: int) -> np.ndarray:
    """A made-up object: random shapes, lines and blocks on a card, like a sign or a logo."""
    from PIL import ImageDraw
    r = np.random.default_rng(seed)
    img = Image.new("RGB", (280, 180), tuple(int(v) for v in r.integers(150, 255, 3)))
    d = ImageDraw.Draw(img)
    for _ in range(40):
        x, y = int(r.integers(0, 260)), int(r.integers(0, 160))
        w, h = int(r.integers(8, 60)), int(r.integers(8, 60))
        col = tuple(int(v) for v in r.integers(0, 255, 3))
        shape = r.integers(0, 3)
        if shape == 0:
            d.rectangle([x, y, x + w, y + h], fill=col)
        elif shape == 1:
            d.ellipse([x, y, x + w, y + h], fill=col)
        else:
            d.line([x, y, x + w, y + h], fill=col, width=3)
    return np.asarray(img.resize((140, 90)))


THING = _object(1)
OTHER = _object(2)


def _scene(obj=None, at=(40, 60), scale=1.0, bg=(90, 140, 90)) -> np.ndarray:
    img = np.zeros((360, 480, 3), np.uint8) + np.array(bg, np.uint8)
    img = np.clip(img + RNG.normal(0, 6, img.shape), 0, 255).astype(np.uint8)
    if obj is not None:
        o = np.asarray(Image.fromarray(obj).resize((int(140 * scale), int(90 * scale))))
        y, x = at
        img[y:y + o.shape[0], x:x + o.shape[1]] = o
    return img


def _jpeg(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "JPEG", quality=92)
    return buf.getvalue()


def test_the_circle_becomes_a_mask_and_a_scribble_is_refused():
    m = objects.mask_from([[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]], 100, 100)
    assert m is not None and 1200 < m.sum() < 2000
    assert objects.mask_from([[0.1, 0.1], [0.2, 0.2]], 100, 100) is None
    assert objects.mask_from("junk", 100, 100) is None
    assert objects.mask_from([[0.1, 0.1], [0.1001, 0.1], [0.1, 0.1001]], 100, 100) is None, "too small to mean anything"


def test_windows_cover_the_grid():
    assert objects.WINDOWS[0] == (0, objects.GRID, 0, objects.GRID)
    for r0, r1, c0, c1 in objects.WINDOWS:
        assert 0 <= r0 < r1 <= objects.GRID and 0 <= c0 < c1 <= objects.GRID


def test_ransac_counts_the_same_object_not_another():
    pytest.importorskip("cv2")
    q = objects.query_features(_scene(THING), None)
    assert objects.inliers(q, _scene(THING, at=(200, 300), scale=0.8)) >= objects.SAME_INLIERS
    assert objects.inliers(q, _scene(OTHER, at=(200, 300))) < objects.SAME_INLIERS


@pytest.mark.skipif(not objects.available(), reason="object model not installed")
def test_the_circled_object_is_found_first(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    store = PhotoStore()
    folder = tmp_path / "pics"
    folder.mkdir()
    scenes = {"same_a.jpg": _scene(THING, at=(220, 300), scale=0.7),
              "same_b.jpg": _scene(THING, at=(30, 20), scale=1.4, bg=(120, 90, 160)),
              "other.jpg": _scene(OTHER, at=(100, 150)),
              "empty.jpg": _scene()}
    for name, rgb in scenes.items():
        (folder / name).write_bytes(_jpeg(rgb))
    consent.add_folder(store, str(folder), consent=True)
    from assistant.photos import indexer
    indexer.run(store)
    assert objects.run(store)["photos"] == 4
    query = _scene(THING, at=(130, 170), bg=(200, 200, 200))
    h, w = query.shape[:2]
    ring = [[(170 + 140 * t) / w, 130 / h] for t in (0, 1)] + [[310 / w, 220 / h], [170 / w, 220 / h]]
    got = objects.search(store, _jpeg(query), ring, k=4)
    with store.conn() as c:
        names = {r["id"]: r["rel_path"] for r in c.execute("SELECT id, rel_path FROM photos")}
    order = [names[p["id"]] for p in got["photos"]]
    assert set(order[:2]) == {"same_a.jpg", "same_b.jpg"}, got
    assert all(p["match"] == "same object" for p in got["photos"][:2])
    assert got["circled"] is True


@pytest.mark.skipif(not objects.available(), reason="object model not installed")
def test_the_route_takes_a_picture_and_a_circle(tmp_path, monkeypatch):
    from flask import Flask

    from assistant.photos import routes
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    app = Flask(__name__)
    routes.register(app)
    c = app.test_client()
    pic = (io.BytesIO(_jpeg(_scene(THING))), "q.jpg")
    r = c.post("/photos/search/object", data={"image": pic, "points": "[[0.1,0.1],[0.6,0.1],[0.6,0.6]]"},
               content_type="multipart/form-data")
    assert r.status_code == 200 and r.get_json()["circled"] is True
    pic = (io.BytesIO(_jpeg(_scene(THING))), "q.jpg")
    bad = c.post("/photos/search/object", data={"image": pic, "points": "{not json"},
                 content_type="multipart/form-data")
    assert bad.status_code == 400
    assert c.post("/photos/search/object", data={}).status_code == 400


@pytest.mark.skipif(not objects.available(), reason="object model not installed")
def test_words_narrow_a_picture_search(tmp_path, monkeypatch):
    """One prompt, a picture and words: only the photos the words allow come back."""
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    store = PhotoStore()
    folder = tmp_path / "pics"
    folder.mkdir()
    for name, rgb in {"same_a.jpg": _scene(THING, at=(220, 300), scale=0.7),
                      "same_b.jpg": _scene(THING, at=(30, 20), scale=1.4)}.items():
        (folder / name).write_bytes(_jpeg(rgb))
    consent.add_folder(store, str(folder), consent=True)
    from assistant.photos import indexer
    indexer.run(store)
    objects.run(store)
    with store.conn() as c:
        ids = {r["rel_path"]: r["id"] for r in c.execute("SELECT id, rel_path FROM photos")}
    got = objects.search(store, _jpeg(_scene(THING, bg=(200, 200, 200))), None, k=4, allowed={ids["same_b.jpg"]})
    assert [p["id"] for p in got["photos"]] == [ids["same_b.jpg"]]


@pytest.mark.skipif(not objects.available(), reason="object model not installed")
def test_the_picture_searched_with_is_not_an_answer_and_a_result_can_be_viewed(tmp_path, monkeypatch):
    """Gil: 'it shouldn't find a duplicate'. The same photo, sent back re-encoded
    and smaller, is left out (counted); the other photo with the object stays."""
    from flask import Flask

    from assistant.photos import indexer, routes
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    store = PhotoStore()
    folder = tmp_path / "pics"
    folder.mkdir()
    mine = _scene(THING, at=(220, 300), scale=0.7)
    (folder / "mine.jpg").write_bytes(_jpeg(mine))
    (folder / "other.jpg").write_bytes(_jpeg(_scene(THING, at=(30, 20), scale=1.4, bg=(120, 90, 160))))
    consent.add_folder(store, str(folder), consent=True)
    indexer.run(store)
    objects.run(store)
    with store.conn() as c:
        ids = {r["rel_path"]: r["id"] for r in c.execute("SELECT id, rel_path FROM photos")}
    sent_back = np.asarray(Image.fromarray(mine).resize((240, 180)))          # what a phone would send
    got = objects.search(store, _jpeg(sent_back), None, k=5)
    assert ids["mine.jpg"] not in [p["id"] for p in got["photos"]] and got["left_out_same"] == 1
    assert got["photos"][0]["id"] == ids["other.jpg"]

    app = Flask(__name__)
    routes.register(app)
    r = app.test_client().get(f"/photos/full/{ids['other.jpg']}")
    assert r.status_code == 200 and r.mimetype == "image/jpeg"
    assert Image.open(io.BytesIO(r.data)).size == (480, 360)
    assert app.test_client().get("/photos/full/nosuch").status_code == 404
