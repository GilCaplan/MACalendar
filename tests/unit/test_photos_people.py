"""Photo Finder 9h.5: faces, clusters, the closed set of named people.

SYNTHETIC only: "faces" are random 128-number vectors around invented
people's centres, images are generated solid colours, names are invented.
No real face, photo or name is used.
"""
from __future__ import annotations

import io
import json
import os
import time

import numpy as np
import pytest
from flask import Flask

from assistant.photos import consent, faces, people, routes
from assistant.photos.store import PhotoStore, face_crop_name

RNG = np.random.default_rng(7)


def _unit(v):
    return v / np.linalg.norm(v)


CENTRES = {name: _unit(RNG.normal(size=128)) for name in ("ada", "bo", "cy", "di")}


def _face(centre, noise=0.2, rng=RNG):
    return _unit(centre + noise * rng.normal(size=128) / np.sqrt(128) * 4).astype(np.float32)


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    s = PhotoStore()
    with s.conn() as c:
        c.execute("INSERT INTO sources (id, kind, path, access, granted_at) VALUES ('s','folder','/x','granted',0)")
    return s


def _add_faces(store, spec: dict[str, int], rng=RNG) -> dict[str, list[str]]:
    """spec: invented person key -> how many faces. Returns key -> face ids."""
    out: dict[str, list[str]] = {}
    with store.conn() as c:
        for key, n in spec.items():
            for _ in range(n):
                pid = os.urandom(8).hex()
                fid = os.urandom(8).hex()
                c.execute("INSERT INTO photos (id, source_id, rel_path, faces_done, indexed_at) VALUES (?,?,?,1,?)",
                          (pid, "s", pid, time.time()))
                c.execute("INSERT INTO faces (id, photo_id, box, score, embedding) VALUES (?,?,?,?,?)",
                          (fid, pid, "[0,0,1,1]", float(rng.uniform(0.8, 1)),
                           _face(CENTRES[key], rng=rng).tobytes()))
                out.setdefault(key, []).append(fid)
    return out


def _label(store, ids, name):
    for fid in ids:
        people.answer(store, fid, "name", name=name)


def _face_row(store, fid):
    with store.conn() as c:
        return dict(c.execute("SELECT * FROM faces WHERE id = ?", (fid,)).fetchone())


# ---------------------------------------------------------------- model maths

def test_similarity_transform_recovers_a_known_one():
    theta, scale, shift = 0.3, 1.7, np.array([5.0, -2.0])
    rot = scale * np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    src = faces.TEMPLATE
    dst = src @ rot.T + shift
    m = faces.similarity_transform(src, dst)
    assert np.allclose(m[:, :2], rot, atol=1e-6) and np.allclose(m[:, 2], shift, atol=1e-6)


def test_decode_places_a_box_and_nms_drops_duplicates():
    outs = {}
    for s in faces.STRIDES:
        n = (faces.INPUT // s) ** 2
        outs[f"cls_{s}"] = np.zeros((1, n, 1), np.float32)
        outs[f"obj_{s}"] = np.zeros((1, n, 1), np.float32)
        outs[f"bbox_{s}"] = np.zeros((1, n, 4), np.float32)
        outs[f"kps_{s}"] = np.zeros((1, n, 10), np.float32)
    cols = faces.INPUT // 32
    for idx, sc in ((cols * 3 + 4, 0.95), (cols * 3 + 4, 0.95)):
        outs["cls_32"][0, idx, 0] = sc
        outs["obj_32"][0, idx, 0] = sc
    outs["bbox_32"][0, cols * 3 + 4] = [0.5, 0.5, np.log(2), np.log(2)]
    got = faces.decode(outs, scale=2.0)
    assert len(got) == 1
    # centre at (4.5*32, 3.5*32) = (144, 112); 64x64 box; halved by scale 2
    assert np.allclose(got[0]["box"], [(144 - 32) / 2, (112 - 32) / 2, 32, 32])
    dup = faces.nms([{"box": [0, 0, 10, 10], "score": 0.9}, {"box": [1, 1, 10, 10], "score": 0.8},
                     {"box": [50, 50, 10, 10], "score": 0.7}])
    assert [d["score"] for d in dup] == [0.9, 0.7]


def test_face_model_runs_inside_the_gate_at_background(monkeypatch):
    from assistant import model_protocol
    seen = []

    class Gate:
        def __init__(self, kind=None):
            seen.append(kind)

        def __enter__(self):
            return 0

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(model_protocol, "hold", Gate)
    monkeypatch.setattr(faces, "detect", lambda rgb: [{"box": [0, 0, 30, 30], "kps": faces.TEMPLATE.tolist(),
                                                       "score": 0.9}])
    monkeypatch.setattr(faces, "embed", lambda crop: np.ones(128, np.float32))
    got = faces.faces_in(np.zeros((112, 112, 3), np.uint8))
    assert seen == [model_protocol.BACKGROUND] and got[0]["crop"].shape == (112, 112, 3)


def test_installer_pins_the_same_hashes():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mc_install", os.path.join(os.path.dirname(__file__), "..", "..", "install", "install.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    installer = next(v for v in vars(mod).values() if isinstance(v, type) and hasattr(v, "PHOTO_SHA256"))
    from assistant.photos import clip, objects
    assert installer.PHOTO_SHA256 == {**faces.SHA256, **objects.SHA256, **clip.SHA256}


# ---------------------------------------------------------------- clusters and cards

def test_clusters_follow_people_and_cards_put_the_largest_first(store):
    ids = _add_faces(store, {"ada": 12, "bo": 6, "cy": 3})
    assert people.cluster(store) == 21
    clusters = {k: {_face_row(store, f)["cluster"] for f in v} for k, v in ids.items()}
    assert all(len(c) == 1 for c in clusters.values())
    assert len(set().union(*clusters.values())) == 3
    deck = people.cards(store, n=2)
    assert [c["faces"] for c in deck["cards"]] == [12, 6] and deck["total"] == 3


def test_session_length_is_the_users_setting(store):
    _add_faces(store, {"ada": 2, "bo": 2, "cy": 2, "di": 2})
    people.cluster(store)
    consent.update_settings(store, {"session_length": 3})
    assert len(people.cards(store)["cards"]) == 3


def test_naming_labels_the_card_and_its_close_faces_only(store):
    ids = _add_faces(store, {"ada": 6, "bo": 4})
    people.cluster(store)
    people.answer(store, ids["ada"][0], "name", name="Ada Example")
    rows = [_face_row(store, f) for f in ids["ada"]]
    assert rows[0]["label_source"] == "user"
    assert all(r["person_id"] == rows[0]["person_id"] for r in rows if r["label_source"])
    assert all(_face_row(store, f)["person_id"] is None for f in ids["bo"])
    assert [p["name"] for p in people.people_list(store)] == ["Ada Example"]


def test_never_and_not_a_person_are_not_asked_again(store):
    ids = _add_faces(store, {"ada": 3, "bo": 3})
    people.cluster(store)
    people.answer(store, ids["ada"][0], "never")
    people.answer(store, ids["bo"][0], "not_person")
    left = people.cards(store)["cards"]
    assert all(c["face_id"] not in ids["ada"] for c in left)
    assert ids["bo"][0] not in [c["face_id"] for c in left]


# ---------------------------------------------------------------- auto-tagging

def test_no_auto_tag_below_the_minimum_examples(store):
    ids = _add_faces(store, {"ada": 20})
    people.cluster(store)
    for fid in ids["ada"][:4]:
        people.answer(store, fid, "name", name="Ada Example")
    # TIGHT_SIM may have labelled a few more; count only what the user and cluster gave
    examples = sum(1 for f in ids["ada"] if _face_row(store, f)["label_source"] in ("user", "cluster"))
    autos = [f for f in ids["ada"] if _face_row(store, f)["label_source"] == "auto"]
    if examples < 5:
        assert autos == []
    else:
        assert all(_face_row(store, f)["confidence"] >= people.threshold(store) for f in autos)


def test_auto_tags_only_above_the_threshold_and_never_a_stranger(store):
    ids = _add_faces(store, {"ada": 30, "bo": 30, "cy": 10})
    people.cluster(store)
    _label(store, ids["ada"][:8], "Ada Example")
    _label(store, ids["bo"][:8], "Bo Sample")
    thr = people.threshold(store)
    for f in ids["ada"][8:] + ids["bo"][8:]:
        r = _face_row(store, f)
        if r["label_source"] == "auto":
            assert r["confidence"] >= thr
    # cy was never named: none of their faces may carry a name
    assert all(_face_row(store, f)["person_id"] is None for f in ids["cy"])
    tagged = [f for f in ids["ada"][8:] if _face_row(store, f)["label_source"] == "auto"]
    assert tagged, "a well-separated named person should be recognised"


def test_a_rejected_suggestion_is_not_made_again(store):
    ids = _add_faces(store, {"ada": 30})
    people.cluster(store)
    _label(store, ids["ada"][:8], "Ada Example")
    auto = next(f for f in ids["ada"][8:] if _face_row(store, f)["label_source"] == "auto")
    people.answer(store, auto, "reject")
    people.retrain(store)
    assert _face_row(store, auto)["person_id"] is None


def test_the_evaluation_chooses_a_threshold_under_the_target(store):
    ids = _add_faces(store, {"ada": 160, "bo": 160, "cy": 160}, rng=np.random.default_rng(3))
    with store.conn() as c:
        for key, name in (("ada", "Ada Example"), ("bo", "Bo Sample"), ("cy", "Cy Invented")):
            c.execute("INSERT INTO people (id, name, created_at) VALUES (?,?,0)", (key, name))
            c.executemany("UPDATE faces SET person_id = ?, label_source = 'user' WHERE id = ?",
                          [(key, f) for f in ids[key]])
    report = people.evaluate(store)
    assert report["people"] == 3 and report["held_out"] > 60
    assert report["chosen_from_data"] and report["threshold"] >= people.FLOOR_THRESHOLD
    assert report["false_tag_rate"] < 0.02
    assert set(report["per_person"]) == {"ada", "bo", "cy"}
    assert people.threshold(store) == report["threshold"]


def test_too_few_labels_keep_the_strict_default(store):
    ids = _add_faces(store, {"ada": 6, "bo": 6})
    people.cluster(store)
    _label(store, ids["ada"][:3], "Ada Example")
    report = people.last_evaluation(store)
    assert report["chosen_from_data"] is False
    assert people.threshold(store) == people.DEFAULT_THRESHOLD


# ---------------------------------------------------------------- routes and forgetting

def _client():
    app = Flask(__name__)
    routes.register(app)
    return app.test_client()


def test_routes_and_bad_answers(store):
    ids = _add_faces(store, {"ada": 4})
    people.cluster(store)
    c = _client()
    deck = c.get("/photos/who").get_json()
    fid = deck["cards"][0]["face_id"]
    probe = "<b>x</b>" * 20
    for body in ({"face_id": fid, "action": "explode"}, {"face_id": "nope", "action": "skip"},
                 {"face_id": fid, "action": "name", "name": probe}, {"face_id": fid, "action": "name"}):
        r = c.post("/photos/who", json=body)
        assert r.status_code == 400 and "<b>" not in r.get_data(as_text=True)
    assert c.post("/photos/who", json={"face_id": fid, "action": "name", "name": "Ada Example"}).status_code == 200
    listed = c.get("/photos/people").get_json()
    assert listed["people"][0]["name"] == "Ada Example" and listed["threshold"] == people.DEFAULT_THRESHOLD
    assert c.get("/photos/who?n=99").status_code == 400
    assert c.post("/photos/faces").status_code in (202, 409)
    assert ids


def test_forgetting_a_person_removes_their_crops_too(store):
    ids = _add_faces(store, {"ada": 3})
    people.cluster(store)
    for f in ids["ada"]:
        store.write_private(face_crop_name(f), b"jpeg")
    people.answer(store, ids["ada"][0], "name", name="Ada Example")
    pid = people.people_list(store)[0]["id"]
    named = [f for f in ids["ada"] if _face_row(store, f)["person_id"] == pid]
    assert store.forget_person(pid)
    for f in named:
        assert not os.path.exists(os.path.join(store.thumbs, face_crop_name(f)))
    assert people.people_list(store) == []


def test_the_pipeline_on_generated_images(store, tmp_path, monkeypatch):
    from PIL import Image
    pics = tmp_path / "pics"
    pics.mkdir()
    for i in range(3):
        Image.new("RGB", (80, 60), (i * 60, 10, 10)).save(pics / f"{i}.jpg")
    src = consent.add_folder(store, str(pics), consent=True)
    from assistant.photos import indexer
    indexer.run(store, src["id"])
    monkeypatch.setattr(faces, "available", lambda: True)
    calls = []

    def fake_faces_in(rgb):
        calls.append(rgb.shape)
        return [{"box": [10, 10, 30, 30], "score": 0.9, "kps": faces.TEMPLATE.tolist(),
                 "crop": np.zeros((112, 112, 3), np.uint8), "embedding": _face(CENTRES["ada"])}]
    monkeypatch.setattr(faces, "faces_in", fake_faces_in)
    got = people.run(store)
    assert got["photos"] == 3 and got["faces"] == 3 and len(calls) == 3
    again = people.run(store)
    assert again["photos"] == 0                         # incremental
    with store.conn() as c:
        box = json.loads(c.execute("SELECT box FROM faces LIMIT 1").fetchone()[0])
    assert all(0 <= x <= 1 for x in box)
    crops = [n for n in os.listdir(store.thumbs) if n.startswith("face_")]
    assert len(crops) == 3
    consent.set_paused(store, True)
    with store.conn() as c:
        c.execute("UPDATE photos SET faces_done = 0")
    assert people.run(store)["photos"] == 0             # paused: nothing read
    assert io
