"""More than one record set per tab (T18's first piece): `sets` beside
`fields`, each block reading and writing one set, rows of each set kept apart,
and every set deleted with its tab. Invented tabs, the Flask test client."""
from __future__ import annotations

import pytest

from assistant.playground.client import TabClient, request_for
from assistant.playground.spec import TabSpec

TAB = {"name": "pantry", "label": "Pantry",
       "fields": [{"key": "item", "required": True}],
       "sets": {"buys": [{"key": "what"}, {"key": "cost", "type": "number"}]},
       "blocks": [{"type": "list", "id": "items", "show": ["item"]},
                  {"type": "form", "id": "add_buy", "set": "buys"},
                  {"type": "list", "id": "buys", "set": "buys", "show": ["what", "cost"],
                   "actions": ["rows.delete"]},
                  {"type": "stat", "id": "spent", "label": "Spent", "set": "buys", "measure": "sum",
                   "field": "cost"}]}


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


def test_a_block_names_fields_of_its_own_set():
    TabSpec.model_validate(TAB)
    bad = {**TAB, "blocks": [{"type": "list", "show": ["cost"]}]}          # cost is in buys, not fields
    with pytest.raises(ValueError, match="block 1 .*does not have"):
        TabSpec.model_validate(bad)
    with pytest.raises(ValueError, match="record set this tab does not have"):
        TabSpec.model_validate({**TAB, "blocks": [{"type": "list", "set": "nope"}]})
    with pytest.raises(ValueError, match="record set's name"):
        TabSpec.model_validate({**TAB, "sets": {"Bad Name": []}})


def test_each_set_keeps_its_own_rows_and_the_tab_deletes_them_all(api, tabs, fresh_calendar):
    api.put("/tabs/pantry", json=TAB)
    tabs.act("pantry", "rows.add", {"item": "Rice"})
    tabs.act("pantry", "rows.add", {"what": "Rice", "cost": 12.5}, record_set="buys")
    tabs.act("pantry", "rows.add", {"what": "Oil", "cost": 30}, record_set="buys")
    data = tabs.view("pantry")["data"]
    assert [r["data"] for r in data["items"]["items"]] == [{"item": "Rice"}]
    assert [r["data"]["what"] for r in data["buys"]["items"]] == ["Rice", "Oil"]
    assert data["spent"]["value"] == 42.5
    # a record is checked against ITS set's fields
    assert api.post("/tabs/pantry/rows?set=buys", json={"data": {"cost": "lots"}}).status_code == 400
    assert api.post("/tabs/pantry/rows?set=other", json={"data": {}}).status_code == 400
    oil = data["buys"]["items"][1]["id"]
    assert api.delete(f"/tabs/pantry/rows/{oil}").status_code == 404           # not in the first set
    tabs.act("pantry", "rows.delete", None, oil, record_set="buys")
    assert len(tabs.view("pantry")["data"]["buys"]["items"]) == 1
    api.delete("/tabs/pantry")
    db = fresh_calendar if hasattr(fresh_calendar, "tab_rows") else None
    from assistant.db import get_db
    assert (db or get_db()).tab_rows("pantry:buys") == []


def test_the_set_rides_on_the_rows_route_only():
    assert request_for("pantry", "rows.add", {"what": "x"}, None, "buys")[1] == "/tabs/pantry/rows?set=buys"
    assert request_for("pantry", "rows.delete", None, "r-1", "a b")[1] == "/tabs/pantry/rows/r-1?set=a%20b"
    assert request_for("pantry", "todo.create", {"title": "x"}, None, "buys")[1] == "/todos"
