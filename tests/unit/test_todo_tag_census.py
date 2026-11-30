"""The tag census prints aggregates and nothing a person wrote (TASKS 72a).

The repository is public: a title, or the name of a tag the user made, must
never reach its output. Scratch calendar only.
"""
from __future__ import annotations

import json

from scripts import todo_tag_census


def test_it_counts_and_never_prints_a_title_or_a_custom_tag(tmp_path, capsys):
    from assistant.db import CalendarDB
    db = CalendarDB(path=str(tmp_path / "c.db"))
    db.create_tag("Zqxprivateclass")
    db.create_todo("buy zqxsecretitem milk", tags=["Groceries"])
    db.create_todo("zqxsecretitem two", tags=["Zqxprivateclass", "Errands"])
    db.create_todo("zqxsecretitem three", tags=[])
    assert todo_tag_census.main(["--db", str(tmp_path / "c.db")]) == 0
    out = capsys.readouterr().out
    assert "zqxsecret" not in out.lower() and "zqxprivate" not in out.lower()
    got = json.loads(out)
    assert got["todos"] == 3 and got["tags_per_todo"] == {"0": 1, "1": 1, "2": 1}
    assert got["uses"]["Groceries"] == 1 and got["uses"]["(custom)"] == 1
    assert got["pairs"] == {"(custom) + Errands": 1}


def test_it_opens_the_file_read_only(tmp_path):
    import os

    from assistant.db import CalendarDB
    path = str(tmp_path / "c.db")
    CalendarDB(path=path).create_todo("x", tags=[])
    os.chmod(path, 0o444)
    try:
        assert todo_tag_census.census(path)["todos"] == 1
    finally:
        os.chmod(path, 0o644)
