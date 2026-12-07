"""A picture search shows its steps while it runs (Gil, 2026-12-05: "show
user progress of search at each step"; "live progress ok"). The search runs
as a job on the hub; both apps ask how far it got. Invented photos; the face
model is stood in for."""
from __future__ import annotations

import io
import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from flask import Flask  # noqa: E402

from assistant.photos import face_search, jobs, routes  # noqa: E402
from assistant.photos.store import PhotoStore  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_PHOTOS", str(tmp_path / "photos.db"))
    monkeypatch.setenv("MACALENDAR_LLM_DISABLED", "1")
    s = PhotoStore()
    with s.conn() as c:
        c.execute("INSERT INTO sources (id, kind, path, access, granted_at) VALUES ('s','folder','/x','granted',0)")
        for pid in ("p1", "p2"):
            c.execute("INSERT INTO photos (id, source_id, rel_path, taken_at, date_source, thumb, indexed_at)"
                      " VALUES (?,?,?,?,?,?,?)", (pid, "s", pid + ".jpg", "2025-07-14T10:00:00", "exif",
                                                  pid + ".jpg", time.time()))
            c.execute("INSERT INTO faces (id, photo_id, box, score, embedding) VALUES (?,?,?,?,?)",
                      ("f" + pid, pid, "[0,0,1,1]", 0.9, np.ones(4, np.float32).tobytes()))
    gate = {"slow": 0.0}

    def query_face(data, points=None):
        time.sleep(gate["slow"])
        return np.ones((1, 4), np.float32)
    monkeypatch.setattr(face_search, "query_face", query_face)
    monkeypatch.setattr(face_search, "query_hash", lambda data: None)
    a = Flask(__name__)
    routes.register(a)
    a.gate = gate
    return a


def _start(c, **form):
    return c.post("/photos/search/face", content_type="multipart/form-data",
                  data={"image": (io.BytesIO(b"x"), "q.jpg"), "k": "10", **form})


def test_a_search_as_a_job_reports_its_steps_then_its_answer(app):
    c = app.test_client()
    app.gate["slow"] = 0.4
    r = _start(c, job="1")
    assert r.status_code == 202
    jid = r.get_json()["job"]
    for _ in range(40):                                   # the first step, while the face is still being read
        seen = c.get(f"/photos/search/jobs/{jid}").get_json()
        if seen["steps"]:
            break
        time.sleep(0.01)
    assert seen["done"] is False and seen["steps"] == ["Finding the face in your picture..."]
    for _ in range(50):
        seen = c.get(f"/photos/search/jobs/{jid}").get_json()
        if seen["done"]:
            break
        time.sleep(0.05)
    assert seen["done"] and seen["status"] == 200 and len(seen["result"]["photos"]) == 2
    assert seen["steps"][-1] == "Compared it with 2 faces. Putting the best first..."
    assert "2 the same person, 0 possibly." in seen["result"]["steps"]
    assert c.get("/photos/search/jobs/nosuch").status_code == 404


def test_without_job_it_answers_as_before(app):
    r = _start(app.test_client())
    assert r.status_code == 200 and len(r.get_json()["photos"]) == 2


def test_a_job_is_read_only_by_who_started_it(app, monkeypatch):
    from assistant import users
    jid = jobs.start(lambda emit: (200, {}))
    monkeypatch.setattr(users, "current", lambda: "someone-else")
    assert jobs.get(jid) is None


def test_the_pc_draws_the_steps_while_the_search_runs(qapp_or_none=None):
    from PyQt6.QtWidgets import QApplication
    qapp = QApplication.instance() or QApplication([])
    from assistant.calendar_ui.playground import blocks
    polls = [{"steps": ["Finding the face in your picture..."], "done": False},
             {"steps": ["Finding the face in your picture...", "Found it. Comparing it with every face..."],
              "done": False},
             {"steps": ["a", "b", "c"], "done": True, "status": 200,
              "result": {"photos": [], "steps": ["Your words: nothing to narrow by, so all your photos were searched."]}}]
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None, ask=lambda *a, **k: None,
                     search_face=lambda image, name, **kw: {"job": "j1"} if kw.get("job") else {},
                     search_job=lambda jid: polls.pop(0))
    view = blocks.PhotoSearch({"type": "photo_search", "id": "s"}, {"k": 5}, ctx)
    view.show()
    view.picture = (b"x", "q.jpg", False, None)
    view.search()
    assert view.note.text() == "Searching..."
    view._poll_once("j1")
    assert view.steps.text() == "Finding the face in your picture..."
    view._poll_once("j1")
    assert view.steps.text().endswith("Found it. Comparing it with every face...")
    view._poll_once("j1")
    assert not view._poll.isActive()
    assert view.steps.text().startswith("1. Your words")
    qapp.processEvents()


def test_the_phone_follows_the_job():
    import pathlib
    ios = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS"
    blocks_src = (ios / "Features/Playground/PlaygroundBlocks.swift").read_text(encoding="utf-8")
    api = (ios / "API/APIClient.swift").read_text(encoding="utf-8")
    assert 'if job { fields.append(("job", "1")) }' in api
    assert "request: request,\n" in blocks_src and "showAll: showAll, job: true" in blocks_src   # options follow (2026-12-06)
    assert 'let path = "/photos/search/jobs/"' in blocks_src and "steps = got[\"steps\"].array.map" in blocks_src
