"""Occasions are rows in the calendar (DEVQA Q99 step 2).

They were occasions.json beside the calendar, so a replica never had them.
Pinned: add/update/delete write rows (no file); an old FILE is taken in when it
appears or changes, once, and never written; a replica never takes its own in;
the table replicates and the import record does not.
"""
from __future__ import annotations

import hashlib
import json
import os

import pytest

from assistant.occasions import store


@pytest.fixture(autouse=True)
def _own(tmp_path, monkeypatch, fresh_calendar):
    monkeypatch.setattr(store, "PATH", tmp_path / "occasions.json")
    return fresh_calendar


def test_add_update_delete_are_rows_not_a_file(_own):
    got, why = store.add({"kind": "birthday", "title": "Avi", "month": 3, "day": 4})
    assert got and not why
    assert not os.path.exists(store.PATH)
    assert [r["title"] for r in _own.occasion_rows()] == ["Avi"]
    store.update(got["id"], {"title": "Avi B"})
    assert store.load()[0]["title"] == "Avi B"
    assert store.delete(got["id"]) and store.load() == []


def test_an_old_file_is_taken_in_once_and_never_touched(_own):
    store.PATH.write_text(json.dumps([{"id": "o-1", "kind": "birthday", "title": "Old",
                                       "calendar": "gregorian", "month": 1, "day": 2}]))
    before = hashlib.sha256(store.PATH.read_bytes()).hexdigest()
    assert [r["title"] for r in store.load()] == ["Old"]
    store.add({"kind": "birthday", "title": "New", "month": 5, "day": 6})
    assert sorted(r["title"] for r in store.load()) == ["New", "Old"]     # not re-imported over
    assert hashlib.sha256(store.PATH.read_bytes()).hexdigest() == before


def test_a_replica_never_takes_its_own_file_in(_own, monkeypatch):
    monkeypatch.setattr(store, "_is_replica", lambda: True)
    store.PATH.write_text(json.dumps([{"id": "o-9", "kind": "birthday", "title": "Stale",
                                       "month": 1, "day": 1}]))
    assert store.load() == []


def test_a_bad_row_never_lands(_own):
    _own.replace_occasions([{"id": "o-1", "kind": "birthday", "title": "ok", "month": 1, "day": 2},
                            {"id": "o-2", "kind": "birthday", "title": "bad", "month": "June"}])
    assert [r["id"] for r in _own.occasion_rows()] == ["o-1"]


def test_the_rows_replicate_and_the_import_record_does_not(_own):
    from assistant.sync import changelog
    got = changelog.tables(changelog.connect(_own.path))
    assert "occasions" in got and "file_imports" not in got
