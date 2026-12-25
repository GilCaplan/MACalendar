"""The log of changes, the weekly look at the data, and what no training row may hold."""
import json
import os
import pathlib
import subprocess

import pytest

from assistant import checkpoint
from assistant.db import CalendarDB, health
from assistant.engine import sealed
from assistant.sync import changelog, hub

EV = {"title": "Pottery", "date": "2031-03-03", "start_time": "09:00", "end_time": "10:00"}


@pytest.fixture
def db(tmp_path):
    return CalendarDB(str(tmp_path / "calendar.db"))


def test_the_log_keeps_one_of_each_kind_and_a_device_that_is_behind_still_hears(db):
    conn = changelog.connect(db.path)
    changelog.install(conn)
    i = db.create_event_from_dict(EV)
    (behind,) = conn.execute(f"SELECT MAX(seq) FROM {changelog.LOG}").fetchone()
    for n in range(50):
        db.update_event(i, location=f"Room {n}")
    assert hub.trim(conn) == 49
    got = hub.pull(conn, behind, "laptop", changelog.mark(conn))
    assert not got["snapshot"] and [c["row"]["location"] for c in got["changes"] if c["t"] == "events"] == ["Room 49"]
    conn.close()


def test_every_id_column_follows_the_row_it_points_at(db):
    """Only counted ids are ever renumbered; a text one is the same on every device."""
    conn = changelog.connect(db.path)
    known = {k for kids in changelog.FKS.values() for k in kids}
    new = [(t, r["name"]) for t in changelog.tables(conn) for r in conn.execute(f"PRAGMA table_info({t})")
           if r["type"] == "INTEGER" and r["name"].endswith("_id") and (t, r["name"]) not in known]
    conn.close()
    assert not new, f"add these to changelog.FKS: {new}"


def test_what_does_not_add_up_is_counted(db):
    assert health.problems(db.path) == []
    db.create_event_from_dict(EV)
    db.create_event_from_dict(EV)
    conn = changelog.connect(db.path)
    conn.execute("UPDATE events SET start_time = '30:00' WHERE id = 1")
    conn.execute("INSERT INTO subtasks (todo_id, title, created_at) VALUES (77, 'x', '')")
    conn.execute("UPDATE events SET start_time = '09:00', date = '2031-02-30' WHERE id = 2")
    conn.close()
    said = " / ".join(health.problems(db.path))
    assert "1 of subtasks point at one of todos that is gone" in said and "2 of events have a date" in said


def test_old_runs_go_and_new_ones_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoint, "CHECKPOINT_DIR", tmp_path)
    for name, stamp in (("old", 0), ("new", None)):
        p = tmp_path / f"{name}.jsonl"
        p.write_text("{}\n")
        if stamp is not None:
            os.utime(p, (stamp, stamp))
    assert checkpoint.prune() == 1 and [p.name for p in tmp_path.iterdir()] == ["new.jsonl"]


def test_no_training_row_is_a_sentence_it_is_tested_on():
    root = pathlib.Path(__file__).resolve().parents[2]
    for name in subprocess.check_output(["git", "ls-files", "*.jsonl"], cwd=root, text=True).split():
        rows = [json.loads(line) for line in (root / name).open(encoding="utf-8") if line.startswith("{")]
        rows = [r for r in rows if isinstance(r, dict) and r.get("split") and isinstance(r.get("text"), str)]
        assert len(sealed.unsealed(rows)) == len(rows), name
