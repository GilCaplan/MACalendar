"""A task's files (Gil, 2026-12-02): kept on the hub under a name the hub made,
listed the same to every device, and either copied to every device or fetched
when opened (`todo.attachment_copies`). Invented files in scratch folders, the
Flask test client, never the live API."""
from __future__ import annotations

import io
import os

import pytest

from assistant.features.tasks import attachments
from assistant.playground.client import TabClient, TabError, attachment_row, request_for


@pytest.fixture
def api(fresh_calendar, tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_TODO_FILES", str(tmp_path / "hub"))
    monkeypatch.setenv("MACALENDAR_ATTACHMENT_CACHE", str(tmp_path / "device"))
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}

    def raw(method, path, files):
        data = {k: (io.BytesIO(v[1]), v[0]) for k, v in (files or {}).items()} or None
        r = api.open(path, method=method, data=data, content_type="multipart/form-data" if data else None)
        return r.status_code, r.get_data()
    return TabClient(transport=go, raw=raw)


def _task(api, title="Hang the shelf"):
    return api.post("/todos", json={"title": title, "client_token": title}).get_json()["id"]


def _up(api, tid, name, data):
    return api.post(f"/todos/{tid}/attachments", data={"file": (io.BytesIO(data), name)},
                    content_type="multipart/form-data")


def test_a_file_is_kept_on_the_hub_listed_fetched_and_deleted(api, tmp_path):
    tid = _task(api)
    r = _up(api, tid, "plan.pdf", b"%PDF-invented")
    assert r.status_code == 201
    entry = r.get_json()
    assert entry["name"] == "plan.pdf" and entry["size"] == 13 and attachments.is_id(entry["id"])
    # stored under the id the hub made, never the name sent
    assert os.listdir(tmp_path / "hub" / str(tid)) == [entry["id"]]
    got = api.get(f"/todos/{tid}/attachments").get_json()
    assert got["files"] == [entry] and got["copies"] == "on_demand"
    dl = api.get(f"/todos/{tid}/attachments/{entry['id']}")
    assert dl.get_data() == b"%PDF-invented" and dl.mimetype == "application/octet-stream"
    assert "attachment" in dl.headers["Content-Disposition"] and dl.headers["X-Content-Type-Options"] == "nosniff"
    assert api.delete(f"/todos/{tid}/attachments/{entry['id']}").status_code == 200
    assert api.get(f"/todos/{tid}/attachments").get_json()["files"] == []
    assert os.listdir(tmp_path / "hub" / str(tid)) == []


def test_names_are_cleaned_and_requests_never_reach_a_path(api, tmp_path):
    tid, other = _task(api), _task(api, "Other task")
    entry = _up(api, tid, "../../etc/pass\x00wd", b"x").get_json()
    assert entry["name"] == "pass" or "/" not in entry["name"]
    assert attachments.safe_name("..\\..\\a‮b.txt") == "ab.txt"
    assert attachments.safe_name("...") == "file"
    assert len(attachments.safe_name("n" * 300 + ".jpeg")) == attachments.MAX_NAME
    assert attachments.safe_name("n" * 300 + ".jpeg").endswith(".jpeg")
    for bad in ("..", "x" * 32, entry["id"].upper(), "%2e%2e"):
        assert api.get(f"/todos/{tid}/attachments/{bad}").status_code == 404
    # a file is reached only through its own task
    assert api.get(f"/todos/{other}/attachments/{entry['id']}").status_code == 404
    assert api.delete(f"/todos/{other}/attachments/{entry['id']}").status_code == 404
    # a PATCH cannot write the file list
    api.patch(f"/todos/{tid}", json={"attachments": '[{"id": "' + "a" * 32 + '", "name": "x"}]'})
    assert [f["id"] for f in api.get(f"/todos/{tid}/attachments").get_json()["files"]] == [entry["id"]]


def test_caps_on_size_count_and_empty(api, monkeypatch):
    tid = _task(api)
    monkeypatch.setattr(attachments, "MAX_FILE_BYTES", 10)
    monkeypatch.setattr(attachments, "MAX_FILES_PER_TASK", 2)
    assert _up(api, tid, "big.bin", b"x" * 11).status_code == 413
    assert _up(api, tid, "empty.bin", b"").status_code == 400
    assert api.post(f"/todos/{tid}/attachments", data={}, content_type="multipart/form-data").status_code == 400
    assert api.post("/todos/99999/attachments", data={"file": (io.BytesIO(b"x"), "a")},
                    content_type="multipart/form-data").status_code == 404
    for i in range(2):
        assert _up(api, tid, f"{i}.txt", b"ok").status_code == 201
    r = _up(api, tid, "third.txt", b"ok")
    assert r.status_code == 400 and "third" not in r.get_data(as_text=True)


def test_an_old_mac_path_in_the_list_is_kept_but_never_served(api):
    from assistant.api.server import get_db
    tid = _task(api)
    get_db().update_todo(tid, attachments='["old mac folder/notes.txt"]')
    _up(api, tid, "new.txt", b"new")
    assert [f["name"] for f in api.get(f"/todos/{tid}/attachments").get_json()["files"]] == ["new.txt"]
    assert "old mac folder/notes.txt" in get_db().get_todo(tid)["attachments"]


def test_deleting_a_task_takes_its_files(api, tmp_path):
    tid = _task(api)
    _up(api, tid, "a.txt", b"a")
    api.delete(f"/todos/{tid}")
    assert not (tmp_path / "hub" / str(tid)).exists()


def test_the_tab_adds_opens_and_deletes_a_file(api, tabs, tmp_path):
    tid = _task(api)
    picked = tmp_path / "picked" / "receipt.png"
    picked.parent.mkdir()
    picked.write_bytes(b"\x89PNG invented")
    tabs.act("tasks", "attachment.add", {"file": str(picked)}, tid)
    got = tabs.act("tasks", "block.query", {"item": tid, "detail": "files"}, "general")
    assert [(r["name"], r["size"]) for r in got["rows"]] == [("receipt.png", "13 B")]
    assert got["row_actions"] == ["attachment.open", "attachment.delete"] and got["copies"] == "on_demand"
    row = got["rows"][0]
    path = tabs.act("tasks", "attachment.open", {"file": row["file"], "copies": got["copies"]}, row["id"])["open_path"]
    assert open(path, "rb").read() == b"\x89PNG invented" and path.startswith(str(tmp_path / "device"))
    data = tabs.view("tasks")["data"]
    item = next(i for i in data["open"]["items"] + data["general"]["items"] if i["id"] == tid)
    assert item["files"] == "1 file" and item["attachments"][0]["name"] == "receipt.png"
    tabs.act("tasks", "attachment.delete", None, row["id"])
    assert tabs.act("tasks", "block.query", {"item": tid, "detail": "files"}, "general")["rows"] == []
    with pytest.raises(TabError):
        tabs.act("tasks", "attachment.add", {"file": str(tmp_path / "missing.png")}, tid)


def test_every_device_keeps_a_copy_and_drops_what_the_hub_no_longer_lists(api, tabs, tmp_path):
    from assistant.config import load_config
    tid = _task(api)
    a = _up(api, tid, "a.txt", b"aaa").get_json()
    b = _up(api, tid, "b.txt", b"bb").get_json()
    view = tabs.view("tasks")
    assert tabs.keep_copies(view) == 0                       # on demand: nothing fetched ahead
    tabs.act("tasks", "todo.attachment_copies", {"mode": "every_device"})
    assert load_config().todo.attachment_copies == "every_device"
    assert tabs.keep_copies(tabs.view("tasks")) == 2
    assert tabs.keep_copies(tabs.view("tasks")) == 0         # already whole
    assert attachments.have_copy(str(tid), a) and attachments.have_copy(str(tid), b)
    api.delete(f"/todos/{tid}/attachments/{b['id']}")
    tabs.keep_copies(tabs.view("tasks"))
    assert attachments.have_copy(str(tid), a) and not attachments.have_copy(str(tid), b)
    # opening reads the kept copy, without asking the hub
    tabs._raw = lambda *a_: (_ for _ in ()).throw(AssertionError("asked the hub"))
    path = tabs.act("tasks", "attachment.open", {"file": a, "copies": "every_device"}, f"{tid}.{a['id']}")
    assert open(path["open_path"], "rb").read() == b"aaa"
    tabs.act("tasks", "todo.attachment_copies", {"mode": "on_demand"})


def test_requests_for_files_are_checked():
    fid = "0123456789abcdef" * 2
    assert attachment_row(f"4.{fid}") == ("4", fid)
    assert request_for("tasks", "attachment.delete", None, f"4.{fid}") == ("DELETE", f"/todos/4/attachments/{fid}",
                                                                           None)
    assert request_for("tasks", "todo.attachment_copies", {"mode": "every_device"}) == (
        "PATCH", "/config", {"todo": {"attachment_copies": "every_device"}})
    for action, values, rid in (("attachment.delete", None, "4"), ("attachment.delete", None, f"../{fid}"),
                                ("todo.attachment_copies", {"mode": "sometimes"}, None),
                                ("attachment.add", {}, "4"), ("attachment.open", {}, f"4.{fid}")):
        with pytest.raises(ValueError):
            request_for("tasks", action, values, rid)


def test_an_unknown_mode_reads_as_on_demand():
    class C:
        class todo:
            attachment_copies = "always"
    assert attachments.mode(C) == "on_demand"
