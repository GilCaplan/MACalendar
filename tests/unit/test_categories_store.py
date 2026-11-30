"""Event categories are rows in the calendar (DEVQA Q99).

They were a JSON file beside the calendar, so a replica never had them: a phone
on the backup saw the events but not the categories that colour them. Pinned
here: the rows round-trip through a validating model; a categories FILE is
taken in when it appears or changes, exactly once, and is never written; a
replica never takes one in (its rows come from the hub); the tables replicate,
the import record does not.
"""
from __future__ import annotations

import hashlib
import json
import os

import pytest

from assistant.actions.calendar import categories as cat


@pytest.fixture(autouse=True)
def _own(tmp_path, monkeypatch, fresh_calendar):
    monkeypatch.setattr(cat, "CATEGORIES_PATH", str(tmp_path / "categories.json"))
    cat._cache = None; cat._mtime = -1.0
    yield fresh_calendar
    cat._cache = None; cat._mtime = -1.0


def _write(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


def test_rows_round_trip_and_a_bad_entry_never_lands(_own):
    _own.save_category_doc({"categories": [
        {"name": "Volunteering", "color": "#112233", "keywords": ["Soup Kitchen"], "default_minutes": 90},
        {"name": "Broken", "color": "red"},                  # not #rrggbb: dropped
        {"name": "Too long", "default_minutes": 99999},      # out of bounds: dropped
        {"name": "  "},                                      # no name: dropped
    ], "removed": ["Travel"]})
    doc = _own.category_doc()
    assert doc == {"categories": [{"name": "Volunteering", "color": "#112233",
                                   "keywords": ["soup kitchen"], "default_minutes": 90}],
                   "removed": ["Travel"]}


def test_upsert_and_remove_write_rows_not_a_file(_own):
    cat.upsert("Volunteering", color="#112233", keywords=["soup kitchen"])
    assert cat.remove("Travel")
    assert not os.path.exists(cat.CATEGORIES_PATH)
    assert [c["name"] for c in _own.category_doc()["categories"]] == ["Volunteering"]
    assert cat.get("Travel") is None and cat.get("Volunteering")["color"] == "#112233"


def test_a_file_is_taken_in_once_and_never_touched(_own):
    _write(cat.CATEGORIES_PATH, {"categories": [{"name": "Work", "chain_gap_minutes": 5}],
                                 "removed": []})
    before = hashlib.sha256(open(cat.CATEGORIES_PATH, "rb").read()).hexdigest()
    mtime = os.stat(cat.CATEGORIES_PATH).st_mtime_ns
    assert cat.get("Work")["chain_gap_minutes"] == 5
    # what the app changes afterwards is not undone by the unchanged file
    cat.upsert("Work", chain_gap_minutes=20)
    cat._cache = None
    assert cat.get("Work")["chain_gap_minutes"] == 20
    assert hashlib.sha256(open(cat.CATEGORIES_PATH, "rb").read()).hexdigest() == before
    assert os.stat(cat.CATEGORIES_PATH).st_mtime_ns == mtime


def test_a_changed_file_is_taken_in_again(_own):
    _write(cat.CATEGORIES_PATH, {"categories": [{"name": "Work", "chain_gap_minutes": 5}]})
    assert cat.get("Work")["chain_gap_minutes"] == 5
    _write(cat.CATEGORIES_PATH, {"categories": [{"name": "Work", "chain_gap_minutes": 7}],
                                 "removed": ["Travel"]})
    os.utime(cat.CATEGORIES_PATH, ns=(1, 2))              # a different stamp, whatever the clock
    assert cat.get("Work")["chain_gap_minutes"] == 7 and cat.get("Travel") is None


def test_a_replica_never_takes_its_own_file_in(_own, monkeypatch):
    monkeypatch.setattr(cat, "_is_replica", lambda: True)
    _write(cat.CATEGORIES_PATH, {"categories": [{"name": "Stale", "color": "#000000"}]})
    assert cat.get("Stale") is None
    assert _own.category_doc()["categories"] == []


def test_the_rows_replicate_and_the_import_record_does_not(_own):
    from assistant.sync import changelog
    got = changelog.tables(changelog.connect(_own.path))
    assert "categories" in got and "category_removed" in got
    assert "category_imports" not in got
