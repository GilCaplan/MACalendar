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
def api(fresh_calendar, tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_RANKER", str(tmp_path / "ranker.json"))   # each test its own Ranker
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _cards(source="ranker_searches"):
    s = catalog.builtin("ranker")
    assert s is not None, "ranker.json ships and validates"
    return next(b for b in s.blocks if b.type == "cards" and b.source == source)


def _button(action):
    return any(b.type == "button" and b.action == action for b in catalog.builtin("ranker").blocks)


#: what the old screens do (second read, 2026-12-20: Mac ranker_view.py and the
#: phone's RankerView + RankerRecipeView, both read whole) -> a check that the
#: description covers it, or None (still missing)
PARITY = {
    "the past searches, newest first, with their size": lambda: {"when", "rows"} <= set(_cards().show),
    "open a past search back onto the screen": lambda: "ranker.open" in _cards().actions,
    "rename or archive a past search": lambda: _cards().edit,
    "delete a past search (after a Yes)": lambda: "ranker.delete" in _cards().actions,
    "start a new search (after a Yes; the table is filed in Past searches)": lambda: _button("ranker.new"),
    "the ranked table: rank, the key, the score, the columns shown": lambda: {"rank", "score", "detail"}
    <= set(_cards("ranker_result").show),
    "the number list: shown, edited, cleared, the filter switch": lambda: _cards("ranker_numbers").edit,
    "picture numbers with no row in the table": lambda: "missing" in _cards("ranker_numbers").show,
    "saved rankings: list them, use one, delete one (one always stays)": lambda: {
        "ranker_recipe.use", "ranker_recipe.delete"} <= set(_cards("ranker_recipes").actions),
    "load a table (.html / .csv / .tsv / .json): files, drag and drop, paste": None,
    "read the numbers in pictures (photo library, files, paste)": None,
    "a row's score split per ranked column (tap / tooltip)": None,
    "choose which columns the result shows (show all, key only)": None,
    "sort the result by any column (Mac)": None,
    "copy the visible rows, export them as CSV (Mac)": None,
    "edit a ranking: rank-by columns, higher or lower, weights; conditions; summed columns": None,
    "save a ranking under a name, and the Unsaved mark": None,
    "the ranking's notes (columns this table lacks)": None,
    # Q90: the phone ranks with no Mac at all; a described tab draws the hub's answers
    "rank on the phone with no Mac (DEVQA Q90)": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 10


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


def test_new_routes_are_fixed_and_checked():
    assert request_for("ranker", "ranker_recipe.use", None, "My pick")[:3] == (
        "POST", "/ranker/rank", {"preset": "My pick"})
    assert request_for("ranker", "ranker_recipe.delete", None, "My pick")[:2] == (
        "DELETE", "/ranker/presets/My%20pick")
    assert request_for("ranker", "ranker.new", {}, None)[:2] == ("POST", "/ranker/new")
    m, p, b = request_for("ranker", "ranker.numbers", {"numbers": "12, #7 9", "use_numbers": False}, "numbers")
    assert (m, p, b) == ("PUT", "/ranker/numbers", {"numbers": [12, 7, 9], "use_numbers": False})
    assert request_for("ranker", "ranker.numbers", {"numbers": ""}, "numbers")[2] == {"numbers": []}
    with pytest.raises(ValueError):
        request_for("ranker", "ranker.numbers", {"numbers": "12, twelve"}, "numbers")


def _table(api):
    rows = [{"Id": str(i), "Score": i * 10, "Size": 100 - i} for i in range(1, 6)]
    api.put("/ranker/table", json={"table": {"filename": "t.csv", "columns": [
        {"name": "Id", "label": "Id"}, {"name": "Score", "label": "Score"}, {"name": "Size", "label": "Size"}],
        "rows": rows}, "table_at": 5000.0})
    api.put("/ranker/presets/Best%20score", json={"key": "Id", "derived": [], "filters": [], "show": [],
                                                  "criteria": [{"column": "Score", "better": "higher", "weight": 1}]})


def test_the_ranked_table_numbers_and_rankings_work_through_the_description(api, tabs):
    _table(api)
    data = tabs.view("ranker")["data"]
    result = data["result"]["items"]
    assert [i["title"] for i in result] == ["5", "4", "3", "2", "1"] and result[0]["rank"] == 1
    assert "Score 50" in result[0]["detail"] and data["result_count"]["value"] == 5
    recipes = {i["id"]: i for i in data["recipes"]["items"]}
    assert recipes["Best score"]["state"] == "In use" and recipes["Best score"]["criteria"] == 1

    # the number list narrows the table; one number has no row; the switch keeps the list
    tabs.act("ranker", "ranker.numbers", {"numbers": "2, 4, 99", "use_numbers": True}, "numbers")
    data = tabs.view("ranker")["data"]
    assert [i["title"] for i in data["result"]["items"]] == ["4", "2"]
    nums = data["numbers"]["items"][0]
    assert nums["count"] == 3 and nums["missing"] == "99" and nums["use"] == "On"
    assert data["numbers"]["edit"]["save"] == "ranker.numbers"
    tabs.act("ranker", "ranker.numbers", {"numbers": "2, 4, 99", "use_numbers": False}, "numbers")
    data = tabs.view("ranker")["data"]
    assert len(data["result"]["items"]) == 5 and data["numbers"]["items"][0]["count"] == 3

    # another ranking used, then deleted: the one left is in use
    other = next(i["id"] for i in data["recipes"]["items"] if i["id"] != "Best score")
    tabs.act("ranker", "ranker_recipe.use", None, other)
    assert {i["id"]: i["state"] for i in tabs.view("ranker")["data"]["recipes"]["items"]}[other] == "In use"
    tabs.act("ranker", "ranker_recipe.delete", None, "Best score")
    assert [i["id"] for i in tabs.view("ranker")["data"]["recipes"]["items"]] == [other]

    # a new search files the table and clears the screen
    tabs.act("ranker", "ranker.new", {}, None)
    data = tabs.view("ranker")["data"]
    assert data["result"]["items"] == [] and data["searches_count"]["value"] == 1
    assert data["numbers"]["items"][0]["count"] == 0


def test_the_phone_routes_the_new_ranker_actions():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS" / "Features" / "Playground"
    models = (root / "PlaygroundModels.swift").read_text()
    blocks = (root / "PlaygroundBlocks.swift").read_text()
    assert '("POST", "/ranker/rank", ["preset": rowId ?? ""])' in models and '"/ranker/presets"' in models
    assert '("PUT", "/ranker/numbers", body)' in models and '("POST", "/ranker/new", [:])' in models
    assert '"use_numbers"' in models.split("enum PlayItemSettings")[1]
    assert 'if k == "numbers"' in models
    assert '"ranker.new": "Start a new search?' in blocks and 'case "ranker_recipe.use": return "Use"' in blocks
