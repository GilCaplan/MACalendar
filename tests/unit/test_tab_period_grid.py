"""The period grid (T18 piece 3): rows of one record set against a month,
numbers kept in another set keyed by month and row, pre-filled from a default
or last month, computed columns and totals. Invented budget, Flask client."""
from __future__ import annotations

import pytest

from assistant.playground.client import TabClient
from assistant.playground.spec import TabSpec

TAB = {"name": "budget", "label": "Budget",
       "fields": [{"key": "name"}, {"key": "plan", "type": "number"}, {"key": "on", "type": "bool"}],
       "sets": {"months": [{"key": "period"}, {"key": "row"}, {"key": "expected", "type": "number"},
                           {"key": "actual", "type": "number"}, {"key": "note"}]},
       "blocks": [{"type": "period_grid", "id": "sheet", "set": "months", "label_field": "name",
                   "active_field": "on", "columns": ["expected", "actual"], "defaults": {"expected": "plan"},
                   "computed": [{"key": "left", "label": "Difference", "op": "minus", "of": ["expected", "actual"]}],
                   "colour": "left"}]}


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


def _grid(**kw):
    return {**TAB, "blocks": [{**TAB["blocks"][0], **kw}]}


@pytest.mark.parametrize("change, why", [
    ({"set": ""}, "record set of their own"),
    ({"label_field": "plan"}, "label_field"),
    ({"columns": ["note"]}, "column"),
    ({"defaults": {"actual": "name"}}, "default"),
    ({"computed": [{"key": "xx", "op": "minus", "of": ["expected", "later"]}]}, "columns before it"),
    ({"computed": [{"key": "xx", "op": "eval", "of": ["expected", "actual"]}]}, "op"),
    ({"colour": "actual"}, "colour"),
    ({"bars": ["expected"]}, "bars"),
    ({"bars": ["expected", "left"]}, "bars"),
])
def test_a_grid_names_only_what_its_sets_have(change, why):
    with pytest.raises(ValueError, match=why):
        TabSpec.model_validate(_grid(**change))


def test_a_month_prefilled_edited_computed_and_totalled(api, tabs):
    api.put("/tabs/budget", json=TAB)
    food = tabs.act("budget", "rows.add", {"name": "Food", "plan": 100, "on": True})["id"]
    tabs.act("budget", "rows.add", {"name": "Bus", "plan": 40, "on": True})
    tabs.act("budget", "rows.add", {"name": "Old", "plan": 5, "on": False})
    g = tabs.act("budget", "block.query", {"period": "2030-05"}, "sheet")
    assert [r["label"] for r in g["rows"]] == ["Food", "Bus"]                 # the inactive one is not drawn
    assert g["rows"][0]["values"] == {"expected": 100, "actual": None, "left": None}
    assert g["rows"][0]["filled"] == {"expected": True}
    tabs.act("budget", "rows.add", {"period": "2030-05", "row": food, "expected": 90, "actual": 120},
             record_set="months")
    g = tabs.act("budget", "block.query", {"period": "2030-05"}, "sheet")
    assert g["rows"][0]["values"] == {"expected": 90, "actual": 120, "left": -30}
    assert g["totals"] == {"expected": 130, "actual": 120, "left": 10}
    assert [c["label"] for c in g["columns"]] == ["Expected", "Actual", "Difference"]
    nxt = tabs.act("budget", "block.query", {"period": "2030-06"}, "sheet")
    assert nxt["rows"][0]["values"]["expected"] == 100                       # the default wins over last month
    assert api.post("/tabs/budget/blocks/sheet/query", json={"period": "2030-13"}).status_code == 400
    assert tabs.view("budget")["data"]["sheet"]["period"]                     # this month by default


def test_a_note_per_row_is_kept_in_the_months_record(api, tabs):
    api.put("/tabs/budget", json={**TAB, "blocks": [{**TAB["blocks"][0], "note": "note"}]})
    food = tabs.act("budget", "rows.add", {"name": "Food", "plan": 100, "on": True})["id"]
    tabs.act("budget", "rows.add", {"period": "2030-05", "row": food, "note": "guests twice"}, record_set="months")
    g = tabs.act("budget", "block.query", {"period": "2030-05"}, "sheet")
    assert g["note"] == "note" and g["rows"][0]["note"] == "guests twice"
    with pytest.raises(ValueError, match="note"):
        TabSpec.model_validate(_grid(note="actual"))


def test_bars_carry_the_budget_and_actual_columns(api, tabs):
    api.put("/tabs/budget", json=_grid(bars=["expected", "actual"]))
    tabs.act("budget", "rows.add", {"name": "Food", "plan": 100, "on": True})
    assert tabs.act("budget", "block.query", {"period": "2030-05"}, "sheet")["bars"] == ["expected", "actual"]
    api.put("/tabs/budget", json=TAB)
    assert tabs.act("budget", "block.query", {"period": "2030-05"}, "sheet")["bars"] == []
