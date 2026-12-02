"""The Ranker tab as a shipped description (T9 end state), first slice: the
past searches as cards over what /ranker/history already keeps, each opened
back onto the screen, renamed or archived. Invented tables only, in the
scratch Ranker store conftest points at; the Flask test client.

The PARITY list is what the hand-built Ranker screen does (Mac
`calendar_ui/ranker_view.py`, phone `Features/Ranker/`), covered or missing."""
from __future__ import annotations

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, request_for


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _cards():
    s = catalog.builtin("ranker")
    assert s is not None, "ranker.json ships and validates"
    return next(b for b in s.blocks if b.type == "cards" and b.source == "ranker_searches")


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "the past searches, newest first, with their size": lambda: {"when", "rows"} <= set(_cards().show),
    "open a past search back onto the screen": lambda: "ranker.open" in _cards().actions,
    "rename or archive a past search": lambda: _cards().edit,
    "rank a table (.html / .csv / .tsv / .json) or pictures with a recipe": None,
    "the ranked table itself, sorted, its columns": None,
    "the number list: read from pictures, edited, the filter switch": None,
    "recipes: pick, save, delete": None,
    "delete a past search (after a Yes)": lambda: "ranker.delete" in _cards().actions,
    "start a new search": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 5


def test_the_actions_are_fixed_routes():
    assert request_for("ranker", "ranker.open", None, "h1")[:2] == ("POST", "/ranker/history/h1/open")
    m, p, b = request_for("ranker", "ranker.update", {"name": " Flats ", "archived": True, "rows": 9}, "h1")
    assert (m, p, b) == ("PATCH", "/ranker/history/h1", {"name": "Flats", "archived": True})
    with pytest.raises(ValueError):
        request_for("ranker", "ranker.update", {"name": "  "}, "h1")


def test_past_searches_are_listed_renamed_and_opened(api, tabs):
    table = {"columns": ["name", "score"], "rows": [["a", 1], ["b", 2]]}
    for hid, at in (("h1", 1000.0), ("h2", 2000.0)):
        api.put(f"/ranker/history/{hid}", json={"name": f"Search {hid}", "table": table, "saved_at": at})
    data = tabs.view("ranker")["data"]
    items = data["searches"]["items"]
    assert {i["title"] for i in items} == {"Search h1", "Search h2"} and items[0]["rows"] == 2
    assert data["searches_count"]["value"] == 2
    assert data["searches"]["edit"]["save"] == "ranker.update"
    tabs.act("ranker", "ranker.update", {"name": "Flats", "archived": True}, "h1")
    tabs.act("ranker", "ranker.open", None, "h2")
    by = {i["id"]: i for i in tabs.view("ranker")["data"]["searches"]["items"]}
    assert by["h2"]["state"] == "On screen"
    assert by["h1"]["title"] == "Flats" and by["h1"]["state"] == "Archived"
