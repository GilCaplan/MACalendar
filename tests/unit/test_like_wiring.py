"""The three LIKE binds in the store treat the user's text as a literal
(item 64): search_todos, search_events and delete_tag used f"%{term}%" with
the term unescaped, so "50%" matched "500" and "a_b" matched "axb".
"""
from __future__ import annotations

import datetime
import json

import pytest


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "c.db"))
    from assistant.db import CalendarDB
    d = CalendarDB()
    now = datetime.datetime.now().isoformat()
    with d._conn() as conn:
        for title, tags in [("50% done", []), ("500 done", []), ("a_b list", []),
                            ("axb list", []), ("plain", ["a_b"]), ("other", ["axb"])]:
            conn.execute("INSERT INTO todos (title, created_at, tags) VALUES (?, ?, ?)",
                         (title, now, json.dumps(tags)))
    for title in ["50% off sale", "500 club", "a_b talk", "axb talk"]:
        d.create_event_from_dict({"title": title, "date": "2026-10-14",
                                  "start_time": "10:00", "end_time": "11:00"})
    return d


def _titles(rows):
    return sorted(r["title"] for r in rows)


def test_search_todos_percent_is_literal(db):
    assert _titles(db.search_todos("50%")) == ["50% done"]


def test_search_todos_underscore_is_literal(db):
    assert _titles(db.search_todos("a_b")) == ["a_b list"]


def test_search_events_percent_is_literal(db):
    assert _titles(db.search_events("50%")) == ["50% off sale"]


def test_search_events_underscore_is_literal(db):
    assert _titles(db.search_events("a_b")) == ["a_b talk"]


def test_empty_query_still_lists_everything(db):
    assert len(db.search_events("", limit=400)) == 4
    assert len(db.search_todos("")) == 6


def test_a_wildcard_flood_matches_nothing(db):
    assert db.search_events("%%%%") == []
    assert db.search_todos("____") == []


@pytest.mark.parametrize("bad", ["x" * 5000, "a\x00b"])
def test_an_unsearchable_term_returns_nothing_rather_than_raising(db, bad):
    assert db.search_events(bad) == []
    assert db.search_todos(bad) == []


def test_delete_tag_strips_only_that_tag(db):
    db.delete_tag("a_b")
    by_title = {r["title"]: r for r in db.search_todos("")}
    assert json.loads(by_title["plain"]["tags"]) == []
    assert json.loads(by_title["other"]["tags"]) == ["axb"]


def test_the_store_uses_the_helper():
    import inspect

    from assistant.db import events, todos
    for mod in (events, todos):
        src = inspect.getsource(mod)
        assert 'f"%{' not in src, mod.__name__
        assert "like_pattern" in src and "LIKE_ESCAPE" in src, mod.__name__
