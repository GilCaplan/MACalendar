"""A search term reaches LIKE as a literal, never as a pattern.

`todos.py` and `events.py` bind f"%{term}%" with the term unescaped, so a
search for "50%" or "a_b" matches rows it should not, and "%%%%..." is a
full-table scan pattern. `like_pattern` escapes the term and the query uses
`LIKE ? ESCAPE '\\'` (the ESCAPE clause is exported as LIKE_ESCAPE).
"""
from __future__ import annotations

import sqlite3

import pytest

from assistant.db.like import LIKE_ESCAPE, MAX_TERM, like_pattern


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE t (title TEXT)")
    c.executemany("INSERT INTO t VALUES (?)", [(s,) for s in [
        "50% off", "500 off", "a_b", "axb", "back\\slash", "backslash",
        "Plain", "plain text", "100%", "x"]])
    yield c
    c.close()


def _search(conn, term, mode="contains"):
    sql = f"SELECT title FROM t WHERE title LIKE ? {LIKE_ESCAPE} ORDER BY title"
    return [r[0] for r in conn.execute(sql, (like_pattern(term, mode),))]


def test_the_escape_clause():
    assert LIKE_ESCAPE == "ESCAPE '\\'"


def test_percent_is_literal(conn):
    assert _search(conn, "50%") == ["50% off"]


def test_underscore_is_literal(conn):
    assert _search(conn, "a_b") == ["a_b"]


def test_backslash_is_literal(conn):
    assert _search(conn, "k\\s") == ["back\\slash"]


def test_a_flood_of_wildcards_matches_only_itself(conn):
    assert _search(conn, "%%%%") == []
    assert _search(conn, "____") == []


def test_ordinary_contains_is_case_insensitive_like_sqlite(conn):
    assert _search(conn, "plain") == ["Plain", "plain text"]


def test_modes(conn):
    assert _search(conn, "plain", "prefix") == ["Plain", "plain text"]
    assert _search(conn, "text", "suffix") == ["plain text"]
    assert _search(conn, "x", "exact") == ["x"]
    assert _search(conn, "off", "prefix") == []


@pytest.mark.parametrize("term,mode,want", [
    ("abc", "contains", "%abc%"), ("abc", "prefix", "abc%"),
    ("abc", "suffix", "%abc"), ("abc", "exact", "abc"),
    ("5%_\\", "exact", "5\\%\\_\\\\"),
])
def test_pattern_text(term, mode, want):
    assert like_pattern(term, mode) == want


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        like_pattern("abc", "regex")


@pytest.mark.parametrize("bad", [None, 5, b"abc", ["a"]])
def test_non_string_is_refused(bad):
    with pytest.raises(TypeError):
        like_pattern(bad)


def test_null_bytes_are_refused():
    with pytest.raises(ValueError):
        like_pattern("a\x00b")


def test_length_is_capped():
    assert MAX_TERM == 200
    like_pattern("a" * MAX_TERM)
    with pytest.raises(ValueError):
        like_pattern("a" * (MAX_TERM + 1))


def test_an_error_does_not_echo_the_input():
    secret = "DROP TABLE t; --" + "z" * 300
    with pytest.raises(ValueError) as e:
        like_pattern(secret)
    assert "DROP" not in str(e.value)
