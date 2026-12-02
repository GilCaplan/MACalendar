"""The flags block (T18 piece d): what stands out in a period grid's months:
rows over budget two months or more running, the biggest overspends, the last
three months against the three before. Invented budget, the Flask client;
the Mac widget drawn offscreen."""
from __future__ import annotations

import datetime
import os

import pytest

from assistant.playground.spec import TabSpec
from tests.unit.test_tab_period_grid import TAB as GRID_TAB

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FLAGS = {"type": "flags", "id": "watch", "grid": "sheet", "budget": "expected", "actual": "actual",
         "months": 12, "top": 2}
TAB = {**GRID_TAB, "blocks": [*GRID_TAB["blocks"], FLAGS]}


def _shift(period: str, n: int) -> str:
    y, m = int(period[:4]), int(period[5:7])
    k = y * 12 + (m - 1) + n
    return f"{k // 12:04d}-{k % 12 + 1:02d}"


@pytest.mark.parametrize("change, why", [
    ({"grid": "nope"}, "grid names"),
    ({"budget": "actual"}, "two of that grid"),
    ({"actual": "note"}, "two of that grid"),
    ({"checks": ["eval"]}, "checks"),
])
def test_flags_name_a_grid_and_two_of_its_columns(change, why):
    with pytest.raises(ValueError, match=why):
        TabSpec.model_validate({**TAB, "blocks": [GRID_TAB["blocks"][0], {**FLAGS, **change}]})


def test_flags_over_a_years_months(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    api.put("/tabs/budget", json=TAB)

    def add(data, set_=""):
        return api.post("/tabs/budget/rows" + (f"?set={set_}" if set_ else ""), json={"data": data}).get_json()
    food = add({"name": "Food", "plan": 100, "on": True})["id"]
    bus = add({"name": "Bus", "plan": 50, "on": True})["id"]
    add({"name": "Gone", "plan": 10, "on": False})
    this = datetime.date.today().isoformat()[:7]
    last = _shift(this, -1)                         # the latest month with an actual: this one is not filled
    # Food: over in the last three months (the default budget where none stored), under before
    for n, actual in enumerate((130, 120, 110, 90, 80, 95)):
        add({"period": _shift(last, -n), "row": food, "actual": actual}, "months")
    # Bus: over once (biggest), else under; stored budgets
    for n, (exp, actual) in enumerate(((50, 40), (50, 40), (50, 200), (50, 45), (50, 45), (50, 45))):
        add({"period": _shift(last, -n), "row": bus, "expected": exp, "actual": actual}, "months")
    d = api.get("/tabs/budget/view").get_json()["data"]["watch"]
    assert d["latest"] == last
    by = {s["key"]: s for s in d["sections"]}
    assert [s["key"] for s in d["sections"]] == ["over_running", "biggest_over", "trend"]
    assert [(x["label"], x["detail"], x["amount"]) for x in by["over_running"]["lines"]] == [
        ("Food", "over budget 3 months running", 60)]
    assert [(x["label"], x["detail"], x["amount"]) for x in by["biggest_over"]["lines"]] == [
        ("Bus", _shift(last, -2), 150), ("Food", last, 30)]
    total = by["trend"]["lines"][0]
    # last 3: food 360 + bus 280 = 640; the 3 before: food 265 + bus 135 = 400
    assert (total["label"], total["amount"], total["tone"]) == ("Total", 240, "over")
    assert "640 against 400" in total["detail"] and "+60%" in total["detail"]
    assert [x["label"] for x in by["trend"]["lines"][1:]] == ["Bus", "Food"]       # by the size of the move

    from PyQt6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held while drawing
    from assistant.calendar_ui.playground import blocks
    w = blocks.make(FLAGS, d, blocks.Ctx(tab=TAB, act=lambda *a, **k: True))
    texts = [lab.text() for lab in w.findChildren(QLabel, "pg_flag_over_running")]
    assert texts == ["Food: over budget 3 months running"]
    amounts = w.findChildren(QLabel, "pg_flag_amount")
    assert amounts[0].text() == "60" and blocks.OVER in amounts[0].styleSheet()


def test_no_actuals_flags_nothing(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    api.put("/tabs/budget", json=TAB)
    assert api.get("/tabs/budget/view").get_json()["data"]["watch"] == {"latest": None, "sections": [], "currency": ""}
