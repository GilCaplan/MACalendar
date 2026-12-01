"""The per-day switches are rows in the calendar (DEVQA Q99 step 3).

"Keep engine events off this day" flips (DEVQA Q60) were a JSON file, so the
backup never had them and could book on a day the hub kept off. Pinned: a flip
is a row (no file); an old file is taken in once, in every shape it had, and
never written; a replica never takes its own in; the table replicates and the
import record does not.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json

import pytest

from assistant import observance as ob

SAT = dt.date(2026, 10, 3)       # Shabbat Chol HaMoed: kept off by default
TUE = dt.date(2026, 9, 29)       # chol hamoed: not kept off by default


@pytest.fixture(autouse=True)
def _own(tmp_path, monkeypatch, fresh_calendar):
    monkeypatch.setattr(ob, "EXCEPTIONS_PATH", str(tmp_path / "observance_exceptions.json"))
    monkeypatch.delenv("MACALENDAR_OBSERVANCE", raising=False)
    return fresh_calendar


def test_a_flip_is_a_row_not_a_file(_own, tmp_path):
    ob.set_day_override(TUE, True)
    ob.set_day_override(SAT, False)
    assert _own.day_override_rows() == {TUE.isoformat(): "keep_off", SAT.isoformat(): "allow"}
    assert not (tmp_path / "observance_exceptions.json").exists()
    ob.set_day_override(TUE, None)
    assert ob.day_overrides() == {SAT: ob.ALLOW}


@pytest.mark.parametrize("old,want", [
    ({"dates": ["2026-10-03"]}, {SAT: "allow"}),                       # Q59's shape
    ({"allow": [], "keep_off": ["2026-09-29"]}, {TUE: "keep_off"}),
    ({"allow": ["2026-09-29"], "block": ["2026-09-29"]}, {TUE: "keep_off"}),  # both ways: kept off
])
def test_an_old_file_is_taken_in_once_and_never_touched(_own, tmp_path, old, want):
    p = tmp_path / "observance_exceptions.json"
    p.write_text(json.dumps(old))
    before = hashlib.sha256(p.read_bytes()).hexdigest()
    assert ob.day_overrides() == want
    ob.set_day_override(dt.date(2026, 12, 1), True)
    assert dt.date(2026, 12, 1) in ob.day_overrides(), "not re-imported over"
    assert hashlib.sha256(p.read_bytes()).hexdigest() == before


def test_a_replica_never_takes_its_own_file_in(_own, tmp_path, monkeypatch):
    from types import SimpleNamespace

    import assistant.config as cfg
    monkeypatch.setattr(cfg, "load_config", lambda *a, **k: SimpleNamespace(
        sync=SimpleNamespace(hub="http://hub:8080")))
    (tmp_path / "observance_exceptions.json").write_text(json.dumps({"keep_off": ["2026-09-29"]}))
    assert ob.day_overrides() == {}


def test_the_rows_replicate_and_the_import_record_does_not(_own):
    from assistant.sync import changelog
    got = changelog.tables(changelog.connect(_own.path))
    assert "day_overrides" in got and "file_imports" not in got
