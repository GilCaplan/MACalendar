"""The time chart (T18 piece 4): sums of number fields by month over the last
N months, as bars or lines; a record's month from a date or a YYYY-MM text.
Invented records, the Flask client; the Mac widget painted offscreen."""
from __future__ import annotations

import datetime
import os

import pytest

from assistant.playground.spec import TabSpec

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TAB = {"name": "money", "label": "Money", "fields": [{"key": "name"}],
       "sets": {"months": [{"key": "period"}, {"key": "row"}, {"key": "expected", "type": "number"},
                           {"key": "actual", "type": "number"}]},
       "blocks": [{"type": "time_chart", "id": "trend", "set": "months", "period_field": "period",
                   "series": ["expected", "actual"], "months": 3, "style": "lines", "label": "By month"}]}


def test_a_chart_draws_number_fields_of_its_set():
    with pytest.raises(ValueError, match="series"):
        TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], "series": ["row"]}]})
    with pytest.raises(ValueError, match="one to four"):
        TabSpec.model_validate({**TAB, "blocks": [{**TAB["blocks"][0], "series": []}]})


def test_sums_by_month_oldest_first(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    api.put("/tabs/money", json=TAB)
    this = datetime.date.today().isoformat()[:7]
    y, m = int(this[:4]), int(this[5:7])
    last = f"{y - (m == 1):04d}-{(m - 2) % 12 + 1:02d}"
    for period, e, a in ((this, 10, 12), (this, 5, 1), (last, 7, 9), ("1999-01", 99, 99)):
        api.post("/tabs/money/rows?set=months", json={"data": {"period": period, "row": "r", "expected": e,
                                                                "actual": a}})
    data = api.get("/tabs/money/view").get_json()["data"]["trend"]
    assert data["months"][-2:] == [last, this] and len(data["months"]) == 3
    assert [(s["label"], s["values"][-2:]) for s in data["series"]] == [("Expected", [7, 15]), ("Actual", [9, 13])]
    assert data["style"] == "lines"

    from PyQt6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held while painting
    from assistant.calendar_ui.playground import blocks
    w = blocks.make(TAB["blocks"][0], data, blocks.Ctx(tab=TAB, act=lambda *a, **k: True))
    w.resize(400, 240)
    w.grab()                                                   # paints without error
    assert [lab.text() for lab in w.findChildren(QLabel, "pg_chart_key")] == ["Expected", "Actual"]
