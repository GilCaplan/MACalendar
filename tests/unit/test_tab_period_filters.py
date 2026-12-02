"""Period filters on stat and the grouped table (this month, this year): only
the records whose date falls in the period count. Invented tab."""
from __future__ import annotations

import datetime

import pytest

from assistant.playground.routes import in_period
from assistant.playground.spec import TabSpec

TODAY = datetime.date.today()
TAB = {"name": "costs", "label": "Costs",
       "fields": [{"key": "on", "type": "date"}, {"key": "kind"}, {"key": "amount", "type": "number"}],
       "blocks": [{"type": "stat", "id": "month", "label": "This month", "measure": "sum", "field": "amount",
                   "period": "this_month", "date_field": "on"},
                  {"type": "stat", "id": "year", "label": "This year", "measure": "sum", "field": "amount",
                   "period": "this_year", "date_field": "on"},
                  {"type": "table", "id": "kinds", "group_by": "kind", "sum": "amount",
                   "period": "this_month", "date_field": "on"}]}


def test_a_period_needs_a_date_field_of_the_tabs_own_records():
    with pytest.raises(ValueError, match="date_field"):
        TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], "date_field": "amount"}]})
    with pytest.raises(ValueError, match="own records"):
        TabSpec.model_validate({**TAB, "blocks": [{"type": "stat", "label": "x", "source": "todos",
                                                  "period": "this_year", "date_field": "on"}]})


def test_in_period_keeps_only_this_month_or_year():
    b = TabSpec.model_validate(TAB).blocks[0]
    rows = [{"data": {"on": "2030-05-03"}}, {"data": {"on": "2030-04-30"}}, {"data": {}}]
    assert in_period(rows, b, datetime.date(2030, 5, 20)) == rows[:1]
    b.period = "this_year"
    assert in_period(rows, b, datetime.date(2030, 5, 20)) == rows[:2]


def test_the_view_sums_by_period(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    api.put("/tabs/costs", json=TAB)
    last_year = TODAY.replace(year=TODAY.year - 1).isoformat()
    for on, kind, amount in ((TODAY.isoformat(), "food", 10), (TODAY.isoformat(), "bus", 5),
                             (last_year, "food", 100)):
        assert api.post("/tabs/costs/rows", json={"data": {"on": on, "kind": kind, "amount": amount}}).status_code == 201
    data = api.get("/tabs/costs/view").get_json()["data"]
    assert data["month"]["value"] == 15 and data["year"]["value"] == 15
    assert {g["key"]: g["sum"] for g in data["kinds"]["groups"]} == {"bus": 5, "food": 10}


def test_month_keys_and_year_to_date():
    spec = TabSpec.model_validate({**TAB, "fields": [{"key": "month"}, {"key": "amount", "type": "number"}],
                                   "blocks": [{"type": "stat", "label": "So far", "measure": "sum",
                                               "field": "amount", "period": "year_to_date",
                                               "date_field": "month"}]})
    b = spec.blocks[0]
    rows = [{"data": {"month": m}} for m in ("2030-01", "2030-05", "2030-06", "2029-12", "2030 plans", "")]
    assert [r["data"]["month"] for r in in_period(rows, b, datetime.date(2030, 5, 20))] == ["2030-01", "2030-05"]
    b.period = "this_year"
    assert len(in_period(rows, b, datetime.date(2030, 5, 20))) == 3
    b.period = "this_month"
    assert [r["data"]["month"] for r in in_period(rows, b, datetime.date(2030, 5, 20))] == ["2030-05"]
