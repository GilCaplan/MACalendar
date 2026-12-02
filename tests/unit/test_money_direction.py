"""A timer or counter says which way its money runs: owed to me, or I owe.

Gil, 2026-11-01: "when I create a timer or count … especially if it's
money-wise. It should also be like I owe or I'm owed … for now, it's just I'm
owed." `direction` is 'owed_to_me' (the default, and what every existing row
meant) or 'i_owe'. It changes the words and keeps owed money out of
"earned"; the arithmetic is the same either way.
"""

from __future__ import annotations

import os
import sqlite3

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.db import DIRECTIONS, SCHEMA_VERSION, CalendarDB  # noqa: E402
from tests.unit._ios_sources import ios_source  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_DB", str(tmp_path / "cal.db"))
    import assistant.db as _db
    monkeypatch.setattr(_db, "_db_instance", None)
    from assistant.api.server import create_app
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.mark.parametrize("kind", ["timers", "counters"])
def test_the_api_takes_and_returns_a_direction(client, kind):
    plain = client.post(f"/{kind}", json={"title": "a"}).get_json()
    assert plain["direction"] == "owed_to_me"          # what it always meant

    mine = client.post(f"/{kind}", json={"title": "b", "direction": "i_owe"}).get_json()
    assert mine["direction"] == "i_owe"

    flipped = client.patch(f"/{kind}/{mine['id']}", json={"direction": "owed_to_me"}).get_json()
    assert flipped["direction"] == "owed_to_me"


@pytest.mark.parametrize("kind", ["timers", "counters"])
def test_a_misspelt_direction_is_refused_not_stored(client, kind):
    r = client.post(f"/{kind}", json={"title": "a", "direction": "they_owe"})
    assert r.status_code == 400
    cid = client.post(f"/{kind}", json={"title": "b"}).get_json()["id"]
    assert client.patch(f"/{kind}/{cid}", json={"direction": "nope"}).status_code == 400
    listed = client.get(f"/{kind}?archived=1").get_json()[kind]
    assert {x["direction"] for x in listed} == {"owed_to_me"}


def test_a_file_from_before_reads_as_owed_to_me(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE counters (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
                  "price_per_unit REAL NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT 'ILS', "
                  "color TEXT NOT NULL DEFAULT '#1a6fc4', created_at TEXT NOT NULL, "
                  "archived INTEGER NOT NULL DEFAULT 0)")
        c.execute("INSERT INTO counters (title, price_per_unit, created_at) VALUES ('Carpool', 7.5, '2026-10-01')")
    db = CalendarDB(str(path))
    (row,) = db.get_counters()
    assert (row["title"], row["direction"]) == ("Carpool", "owed_to_me")
    with sqlite3.connect(path) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION >= 2


VIEW = ios_source("TimerView.swift")
API = ios_source("APIClient.swift")
STORE = ios_source("LocalStore.swift")
