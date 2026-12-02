"""Photo Finder 9h.2: consent, sources and the privacy controls.

Synthetic folders under tmp_path and invented names only; nothing here reads
a real photo or the real store.
"""
from __future__ import annotations

import os
import stat
import time

import pytest
from flask import Flask

from assistant.photos import consent, routes
from assistant.photos.store import PhotoStore


@pytest.fixture
def store_path(tmp_path, monkeypatch):
    path = tmp_path / "store" / "photos.db"
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(path))
    return path


@pytest.fixture
def client(store_path):
    app = Flask(__name__)
    routes.register(app)
    return app.test_client()


@pytest.fixture
def pics(tmp_path):
    d = tmp_path / "pics"
    d.mkdir()
    (d / "a.jpg").write_bytes(b"not really")
    return d


def test_the_store_is_owner_only(store_path):
    s = PhotoStore()
    assert stat.S_IMODE(os.stat(s.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(s.thumbs_dir()).st_mode) == 0o700


def test_nothing_is_allowed_before_consent(store_path, pics):
    s = PhotoStore()
    assert consent.allowed(s, str(pics / "a.jpg")) is None


def test_a_folder_needs_an_explicit_yes(store_path, pics):
    s = PhotoStore()
    for answer in (None, False, "yes", 1):
        with pytest.raises(consent.ConsentError):
            consent.add_folder(s, str(pics), consent=answer)
    assert s.sources() == []


def test_a_granted_folder_allows_its_files_and_nothing_outside(store_path, pics, tmp_path):
    s = PhotoStore()
    consent.add_folder(s, str(pics), consent=True)
    assert consent.allowed(s, str(pics / "a.jpg"))["path"] == os.path.realpath(pics)
    outside = tmp_path / "other.jpg"
    outside.write_bytes(b"x")
    assert consent.allowed(s, str(outside)) is None
    # a sibling whose name starts the same is not inside
    sib = tmp_path / "pics2"
    sib.mkdir()
    assert consent.allowed(s, str(sib / "a.jpg")) is None
    # a link inside the folder pointing outside it is not allowed
    os.symlink(outside, pics / "link.jpg")
    assert consent.allowed(s, str(pics / "link.jpg")) is None


def test_pause_stops_every_read(store_path, pics):
    s = PhotoStore()
    consent.add_folder(s, str(pics), consent=True)
    consent.set_paused(s, True)
    assert consent.allowed(s, str(pics / "a.jpg")) is None
    consent.set_paused(s, False)
    assert consent.allowed(s, str(pics / "a.jpg")) is not None


@pytest.mark.parametrize("bad", ["/", "", "\x00", "relative/does/not/exist"])
def test_refused_folders(store_path, bad):
    with pytest.raises(consent.ConsentError):
        consent.add_folder(PhotoStore(), bad, consent=True)


def test_the_home_folder_and_the_assistant_data_are_refused(store_path, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(consent.ConsentError):
        consent.add_folder(PhotoStore(), str(tmp_path), consent=True)
    from assistant.users import paths
    with pytest.raises(consent.ConsentError):
        consent.add_folder(PhotoStore(), paths.root(), consent=True)


def test_errors_never_echo_the_input(client):
    probe = "<script>DROP TABLE photos</script>"
    for body in ({"kind": "folder", "path": probe, "consent": True},
                 {"kind": probe}, {"kind": "phone", "access": probe, "device": "d"}):
        r = client.post("/photos/sources", json=body)
        assert r.status_code == 400
        assert probe not in r.get_data(as_text=True)
    r = client.patch("/photos/settings", json={probe: 1})
    assert r.status_code == 400 and probe not in r.get_data(as_text=True)


def test_phone_access_levels_and_recheck(store_path):
    s = PhotoStore()
    first = consent.set_phone(s, "limited", device="phone-1")
    assert consent.phone_source(s, "phone-1")["access"] == "limited"
    again = consent.set_phone(s, "denied", device="phone-1")
    assert again["id"] == first["id"] and consent.phone_source(s, "phone-1") is None
    with pytest.raises(consent.ConsentError):
        consent.set_phone(s, "everything", device="phone-1")


def test_routes_round_trip(client, pics):
    r = client.post("/photos/sources", json={"kind": "folder", "path": str(pics), "consent": True})
    assert r.status_code == 201
    sid = r.get_json()["id"]
    view = client.get("/photos").get_json()
    assert [s["id"] for s in view["sources"]] == [sid]
    assert view["settings"]["k"] == 20 and view["settings"]["session_length"] == 10
    assert client.delete(f"/photos/sources/{sid}").status_code == 200
    assert client.get("/photos").get_json()["sources"] == []
    assert client.delete("/photos/sources/nope").status_code == 404


def test_settings_bounds_and_floor(client):
    assert client.patch("/photos/settings", json={"k": 30, "paused": True}).get_json()["k"] == 30
    assert client.get("/photos").get_json()["paused"] is True
    # auto-tagging may be made more careful, never less
    assert client.patch("/photos/settings", json={"min_examples": 4}).status_code == 400
    assert client.patch("/photos/settings", json={"min_examples": 8}).get_json()["min_examples"] == 8
    assert client.patch("/photos/settings", json={"k": True}).status_code == 400


def _seed(s: PhotoStore, source_id: str):
    with s.conn() as c:
        c.execute("INSERT INTO photos (id, source_id, rel_path, thumb, indexed_at) VALUES (?,?,?,?,?)",
                  ("p1", source_id, "a.jpg", "p1.jpg", time.time()))
        c.execute("INSERT INTO people (id, name, created_at) VALUES (?,?,?)", ("u1", "Ada Example", 0))
        c.execute("INSERT INTO people (id, name, created_at) VALUES (?,?,?)", ("u2", "Bo Sample", 0))
        for fid, pid, src in (("f1", "u1", "user"), ("f2", "u1", "auto"), ("f3", "u2", "user")):
            c.execute("INSERT INTO faces (id, photo_id, box, score, embedding, person_id, label_source)"
                      " VALUES (?,?,?,?,?,?,?)", (fid, "p1", "[0,0,1,1]", 0.9, b"\x00" * 8, pid, src))
        c.execute("INSERT INTO person_model (person_id, centroid, examples, fitted_at) VALUES (?,?,?,?)",
                  ("u1", b"\x00" * 8, 1, 0))
    (open(os.path.join(s.thumbs_dir(), "p1.jpg"), "wb")).close()


def test_forget_a_person_removes_their_tags_examples_and_model(client, pics):
    sid = client.post("/photos/sources", json={"kind": "folder", "path": str(pics),
                                               "consent": True}).get_json()["id"]
    s = PhotoStore()
    _seed(s, sid)
    assert client.delete("/photos/people/u1").status_code == 200
    with s.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM faces WHERE person_id = 'u1'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM people WHERE id = 'u1'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM person_model").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 1   # the other person stays
    assert client.delete("/photos/people/u1").status_code == 404


def test_delete_the_whole_index(client, pics):
    sid = client.post("/photos/sources", json={"kind": "folder", "path": str(pics),
                                               "consent": True}).get_json()["id"]
    s = PhotoStore()
    _seed(s, sid)
    assert client.delete("/photos/index", json={}).status_code == 400
    r = client.delete("/photos/index", json={"confirm": True}).get_json()
    assert r["counts"] == {"photos": 0, "faces": 0, "people": 0, "skipped": 0}
    assert r["paused"] is True                       # not rebuilt behind the user's back
    assert not os.listdir(s.thumbs_dir())
    assert [x["id"] for x in s.sources()] == [sid]   # consent is a separate choice
    assert stat.S_IMODE(os.stat(s.path).st_mode) == 0o600
    client.delete("/photos/index", json={"confirm": True, "forget_sources": True})
    assert PhotoStore().sources() == []


def test_removing_a_source_removes_what_was_indexed_from_it(client, pics):
    sid = client.post("/photos/sources", json={"kind": "folder", "path": str(pics),
                                               "consent": True}).get_json()["id"]
    s = PhotoStore()
    _seed(s, sid)
    client.delete(f"/photos/sources/{sid}")
    assert s.counts()["photos"] == 0 and s.counts()["faces"] == 0
    assert not os.path.exists(os.path.join(s.thumbs_dir(), "p1.jpg"))
