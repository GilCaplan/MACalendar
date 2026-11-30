"""History lists what was done BY HAND or BY UPLOAD (TASKS 63d, DEVQA Q97).

A command is in the command memory already; an edit in the phone's editor, a
"+" create, a JSON upload or a change in the Mac's window never passes the
engine, so it is recorded at the door it came through: the API's own routes
(request hooks) and the Mac window's database facade (`MergedCalendar`).
Flask test client and scratch stores only.
"""
from __future__ import annotations

import itertools
import time

import pytest

from assistant import model_protocol
from assistant.api import server
from assistant.features.account import activity, history

_n = itertools.count()


def _title(stem: str) -> str:
    return f"{stem} {next(_n)}-{int(time.time() * 1000) % 100000}"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(activity, "this_machine", lambda: "Study PC")
    app = server.create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _mine(client, title, **params):
    """This test's History entries (the scratch store is shared), newest first."""
    got = client.get("/history", query_string=params)
    assert got.status_code == 200
    return [e for e in got.get_json()["entries"] if title in e["did"]]


def _headers(dev):
    return {"X-Device-Id": dev["device_id"], "X-Device-Token": dev["token"]}


# -- the API's own routes ----------------------------------------------------------

def test_a_create_by_hand_is_listed_with_the_device_that_made_it(client):
    phone = model_protocol.enroll("ios", "Kitchen phone")
    title = _title("Dentist")
    got = client.post("/events", json={"title": title, "date": "2026-12-01", "start_time": "15:00",
                            "end_time": "16:00"},
                      headers=_headers(phone))
    assert got.status_code in (200, 201)
    [entry] = _mine(client, title)
    assert entry["type"] == "manual" and entry["said"] == ""
    assert entry["did"] == f"Created event: {title}, 2026-12-01 15:00"
    assert entry["device"] == "Kitchen phone"
    assert entry["id"] < 0, "an activity id never collides with a command's"
    assert entry["changes"][0]["record_type"] == "event"


def test_a_device_that_cannot_prove_itself_is_not_given_a_name(client):
    phone = model_protocol.enroll("ios", "Kitchen phone")
    title = _title("Spoofed")
    client.post("/todos", json={"title": title},
                headers={"X-Device-Id": phone["device_id"], "X-Device-Token": "forged"})
    assert _mine(client, title)[0]["device"] == "Unverified device"


def test_this_computers_own_window_is_named_as_this_computer(client):
    title = _title("Local")
    client.post("/todos", json={"title": title})        # loopback, no device: this machine
    assert _mine(client, title)[0]["device"] == "Study PC"


def test_change_complete_reopen_and_delete_each_say_what_happened(client):
    title = _title("Milk")
    tid = client.post("/todos", json={"title": title}).get_json()["id"]
    client.patch(f"/todos/{tid}", json={"title": title + " 2%"})
    client.patch(f"/todos/{tid}/toggle")
    client.patch(f"/todos/{tid}/toggle")
    client.delete(f"/todos/{tid}")
    said = [e["did"] for e in reversed(_mine(client, title))]
    assert said == [f"Created to-do: {title}", f"Changed to-do: {title} 2%",
                    f"Completed to-do: {title} 2%", f"Reopened to-do: {title} 2%",
                    f"Deleted to-do: {title} 2%"]


def test_a_deleted_event_keeps_its_name(client):
    title = _title("Lunch")
    eid = client.post("/events", json={"title": title, "date": "2026-12-02", "start_time": "12:00",
                                       "end_time": "13:00"}).get_json()["id"]
    assert client.delete(f"/events/{eid}").status_code == 200
    assert _mine(client, title)[0]["did"] == f"Deleted event: {title}, 2026-12-02 12:00"


def test_part_of_a_series_says_which_part(client):
    title = _title("Standup")
    eid = client.post("/events", json={"title": title, "date": "2026-01-05", "start_time": "09:00",
                                       "end_time": "09:30", "recurrence": "weekly",
                                       "recurrence_end": "2026-02-02"}).get_json()["id"]
    got = client.patch(f"/events/{eid}/series", json={"scope": "range", "from": "2026-01-05",
                                                      "to": "2026-01-19", "location": "Room 2"})
    assert got.status_code == 200
    assert _mine(client, title)[0]["did"].endswith("(from 2026-01-05 to 2026-01-19)")
    client.delete(f"/events/{eid}/series", query_string={"scope": "all"})
    assert _mine(client, title)[0]["did"].startswith(f"Deleted event: {title}")
    assert _mine(client, title)[0]["did"].endswith("(the whole series)")


def test_a_resent_create_is_listed_once(client):
    title = _title("Resent")
    body = {"title": title, "client_token": f"tok-{title}"}
    first = client.post("/todos", json=body).get_json()
    again = client.post("/todos", json=body).get_json()
    assert again.get("duplicate") and again["id"] == first["id"]
    assert len(_mine(client, title)) == 1


def test_a_refused_write_records_nothing(client):
    title = _title("Missing")
    assert client.patch("/events/987654321", json={"title": title}).status_code == 404
    assert _mine(client, title) == []


def test_an_upload_lists_each_item_it_created(client):
    a, b = _title("Upload A"), _title("Upload B")
    got = client.post("/upload", json={"events": [{"title": a, "date": "2026-12-03", "start_time": "10:00",
                                                   "end_time": "11:00"}],
                                       "todos": [{"title": b}]})
    assert got.status_code == 200 and got.get_json()["created"] == 2
    assert [e["type"] for e in _mine(client, a) + _mine(client, b)] == ["upload", "upload"]
    assert _mine(client, a, type="upload") and not _mine(client, a, type="manual")


def test_test_devices_are_left_out(client):
    bench = model_protocol.enroll("test", "bench")
    title = _title("Bench")
    client.post("/todos", json={"title": title}, headers=_headers(bench))
    assert _mine(client, title) == []


def test_commands_are_not_recorded_twice():
    """The engine's writes are the command memory's: no route of the engine's
    is a door this module records."""
    assert not [rule for _, rule in activity.ROUTES if rule.startswith("/voice")]


def test_the_hooks_run_after_the_request_is_bound_to_its_person():
    from assistant.users import routes as users_routes
    app = server.create_app()
    funcs = app.before_request_funcs[None]
    assert funcs.index(users_routes.bind_request_user) < funcs.index(activity.before)


# -- the store -----------------------------------------------------------------------

def test_the_table_travels_with_the_calendar_and_its_ids_follow_a_remap(tmp_path):
    from assistant.db import CalendarDB
    from assistant.sync import changelog
    db = CalendarDB(path=str(tmp_path / "c.db"))
    assert "activity" in changelog.tables(changelog.connect(db.path))
    assert ("activity", "event_id") in changelog.FKS["events"]
    assert ("activity", "todo_id") in changelog.FKS["todos"]


def test_what_is_one_plain_line(tmp_path):
    row = {"title": "Bad‮title\nwith\x00junk", "date": "2026-12-01", "start_time": "09:00"}
    assert activity.describe("event", row) == "Bad title with junk, 2026-12-01 09:00"
    assert len(activity.describe("todo", {"title": "x" * 500})) == activity.WHAT_MAX


def test_old_rows_are_pruned(tmp_path, monkeypatch):
    from assistant.db import CalendarDB
    db = CalendarDB(path=str(tmp_path / "c.db"))
    db.add_activity(kind="manual", action="created", record_type="todo", what="old",
                    at=time.time() - 400 * 86400)
    monkeypatch.setattr(activity, "_pruned", {})
    activity.record(db, kind="manual", action="created", record_type="todo", what="new")
    assert [r["what"] for r in db.get_activity()] == ["new"]


def test_a_failure_to_record_never_reaches_the_write(tmp_path):
    class Broken:
        def add_activity(self, **_):
            raise OSError("disk full")
    activity.record(Broken(), kind="manual", action="created", record_type="todo", what="x")


def test_history_merges_newest_first_and_filters(client):
    title = _title("Merge")
    client.post("/todos", json={"title": title})
    kinds = {e["type"] for e in history.entries(days=1, limit=500)}
    assert "manual" in kinds
    assert all(e["type"] == "manual" for e in history.entries(days=1, limit=500, kind="manual"))
    ats = [e["at"] for e in history.entries(days=1, limit=500)]
    assert ats == sorted(ats, reverse=True)


# -- the Mac window's own writes ---------------------------------------------------------

def test_the_mac_windows_writes_are_listed_by_this_computers_name(tmp_path, monkeypatch):
    from assistant.calendar_ui.merged_db import MergedCalendar
    from assistant.db import CalendarDB
    monkeypatch.setattr(activity, "this_machine", lambda: "Studio Mac")
    db = CalendarDB(path=str(tmp_path / "c.db"))
    win = MergedCalendar(db)
    eid = win.create_event_from_dict({"title": "Swim", "date": "2026-12-04", "start_time": "07:00",
                                      "end_time": "08:00"})
    win.update_event(eid, title="Swim laps")
    tid = win.create_todo("Goggles")
    win.update_todo(tid, completed=1, completed_at="2026-12-04T08:00:00")
    win.delete_event(eid)
    rows = list(reversed(db.get_activity()))
    assert [(r["action"], r["what"]) for r in rows] == [
        ("created", "Swim, 2026-12-04 07:00"), ("changed", "Swim laps, 2026-12-04 07:00"),
        ("created", "Goggles"), ("completed", "Goggles"), ("deleted", "Swim laps, 2026-12-04 07:00")]
    assert {r["machine"] for r in rows} == {"Studio Mac"} and {r["source"] for r in rows} == {"mac"}


def test_a_series_range_delete_in_the_window_says_the_span(tmp_path, monkeypatch):
    from assistant.calendar_ui.merged_db import MergedCalendar
    from assistant.db import CalendarDB
    monkeypatch.setattr(activity, "this_machine", lambda: "Studio Mac")
    db = CalendarDB(path=str(tmp_path / "c.db"))
    first = db.create_event_from_dict({"title": "Choir", "date": "2026-01-05", "start_time": "19:00",
                                       "end_time": "20:00", "recurrence": "weekly",
                                       "recurrence_end": "2026-02-02"})
    MergedCalendar(db).delete_series_range(first, "2026-01-12", "2026-01-19")
    assert db.get_activity()[0]["what"] == "Choir, 2026-01-05 19:00 (from 2026-01-12 to 2026-01-19)"


def test_reads_are_not_recorded(tmp_path):
    from assistant.calendar_ui.merged_db import MergedCalendar
    from assistant.db import CalendarDB
    db = CalendarDB(path=str(tmp_path / "c.db"))
    win = MergedCalendar(db)
    import datetime as dt
    win.get_events_for_day(dt.date(2026, 12, 1))
    win.get_todos()
    assert db.get_activity() == []


def test_a_phone_enrolled_with_another_server_is_an_iphone_not_a_suspect(client):
    """On the backup the phone's token is the hub's: it is not a spoof, and
    it is never given the name it claims either."""
    title = _title("Backup")
    client.post("/todos", json={"title": title},
                headers={"X-Device-Id": "ios-never-enrolled-here", "X-Device-Token": "hubs"})
    assert _mine(client, title)[0]["device"] == "iPhone"
