"""Unit tests for CommandMemory history, device tracking, and input tagging."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest

from assistant.intent.memory import INPUTS, CommandMemory


def test_migration_adds_device_and_input_to_old_schema(tmp_path) -> None:
    db_path = tmp_path / "old_memory.db"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE examples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                source TEXT NOT NULL DEFAULT 'mac',
                raw_transcript TEXT NOT NULL DEFAULT '',
                transcript TEXT NOT NULL,
                parse_path TEXT NOT NULL DEFAULT '',
                actions_json TEXT NOT NULL DEFAULT '[]',
                result TEXT NOT NULL DEFAULT '',
                success INTEGER NOT NULL DEFAULT 1,
                feedback TEXT NOT NULL DEFAULT 'none',
                correction_json TEXT,
                notes TEXT NOT NULL DEFAULT '',
                llm_ms INTEGER NOT NULL DEFAULT 0,
                total_ms INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE example_records (
                example_id INTEGER NOT NULL,
                record_type TEXT NOT NULL,
                record_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                PRIMARY KEY (example_id, record_type, record_id)
            );
            INSERT INTO examples (ts, source, transcript, result)
            VALUES (1000.0, 'mac', 'book dentist', 'Booked Dentist');
            """
        )

    mem = CommandMemory(path=str(db_path))
    with sqlite3.connect(db_path) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(examples)")}
    assert {"confidence", "device", "input"} <= cols

    rows = mem.history(0.0)
    assert len(rows) == 1
    assert rows[0]["device"] == ""
    assert rows[0]["input"] == ""


def test_record_stores_device_and_set_input_validates(tmp_path) -> None:
    assert INPUTS == ("voice", "text")
    mem = CommandMemory(path=str(tmp_path / "mem.db"))
    ex1 = mem.record(transcript="add milk", source="ios", device="dev-phone-1")
    ex2 = mem.record(transcript="add bread")

    assert mem.set_input(ex1, "voice") is True
    assert mem.set_input(ex2, "text") is True
    assert mem.set_input(999999, "voice") is False

    for bad in ("", "keyboard", "cli", "VOICE", None):
        with pytest.raises(ValueError):
            mem.set_input(ex1, bad)  # type: ignore[arg-type]

    items = {item["id"]: item for item in mem.history(0.0)}
    assert items[ex1]["device"] == "dev-phone-1"
    assert items[ex1]["input"] == "voice"
    assert items[ex2]["device"] == ""
    assert items[ex2]["input"] == "text"


def test_history_excludes_test_orders_newest_first_and_includes_records(tmp_path) -> None:
    mem = CommandMemory(path=str(tmp_path / "mem.db"))
    t0 = time.time() - 100
    old_id = mem.record(transcript="too old", result="old")
    first_id = mem.record(
        transcript="move lunch",
        source="mac",
        device="mac-1",
        result="Moved Lunch",
        records=[("event", 42, "update_event", 0)],
        before={("event", 42): {"id": 42, "title": "Lunch", "date": "2026-10-14"}},
    )
    mem.record(transcript="test probe", source="test", result="ignored")
    second_id = mem.record(
        transcript="add task",
        source="ios",
        device="ios-2",
        result="Added Task",
        success=False,
    )
    mem.set_input(first_id, "voice")
    mem.set_input(second_id, "text")

    with sqlite3.connect(mem._path) as conn:
        conn.execute("UPDATE examples SET ts = ? WHERE id = ?", (t0 - 50, old_id))
        conn.execute("UPDATE examples SET ts = ? WHERE id = ?", (t0 + 10, first_id))
        conn.execute("UPDATE examples SET ts = ? WHERE id = ?", (t0 + 20, second_id))

    rows = mem.history(t0)
    assert [r["id"] for r in rows] == [second_id, first_id]

    newest, older = rows[0], rows[1]
    assert set(newest) == {
        "id", "ts", "source", "device", "input",
        "transcript", "result", "success", "feedback", "records",
    }
    assert newest["success"] is False
    assert newest["records"] == []

    assert older["success"] is True
    assert older["device"] == "mac-1"
    assert older["input"] == "voice"
    assert len(older["records"]) == 1
    rec = older["records"][0]
    assert set(rec) == {"record_type", "record_id", "action", "before_json"}
    assert rec["record_type"] == "event"
    assert rec["record_id"] == 42
    assert rec["action"] == "update_event"
    assert json.loads(rec["before_json"])["title"] == "Lunch"


def test_history_clamps_limit_to_1_through_500(tmp_path) -> None:
    mem = CommandMemory(path=str(tmp_path / "mem.db"))
    with sqlite3.connect(mem._path) as conn:
        conn.executemany(
            "INSERT INTO examples (ts, source, transcript) VALUES (?, 'mac', ?)",
            [(100.0 + i, f"cmd {i}") for i in range(505)],
        )

    assert len(mem.history(0.0, limit=0)) == 1
    assert len(mem.history(0.0, limit=-10)) == 1
    res = mem.history(0.0, limit=1000)
    assert len(res) == 500
    assert res[0]["transcript"] == "cmd 504"
