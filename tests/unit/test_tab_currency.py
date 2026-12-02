"""A tab's currency (T18 piece e): one setting on the tab, shown after money
amounts by the stat, the period grid and the flags. Invented budget, the
Flask client; the Mac widgets drawn offscreen."""
from __future__ import annotations

import os

import pytest

from assistant.playground.spec import TabSpec
from tests.unit.test_tab_flags import TAB as FLAGS_TAB

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

TAB = {**FLAGS_TAB, "settings": {"currency": "eur"},
       "blocks": [*FLAGS_TAB["blocks"], {"type": "stat", "id": "plan", "label": "Planned", "measure": "sum",
                                         "field": "plan"}]}


@pytest.mark.parametrize("bad", ["euro", "E1R", "<b>"])
def test_a_currency_is_a_three_letter_code(bad):
    with pytest.raises(ValueError, match="three-letter"):
        TabSpec.model_validate({**TAB, "settings": {"currency": bad}})
    assert TabSpec.model_validate(TAB).settings.currency == "EUR"
    assert TabSpec.model_validate({k: v for k, v in TAB.items() if k != "settings"}).settings.currency == ""


def test_money_blocks_carry_it_and_the_mac_shows_it(fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()
    api.put("/tabs/budget", json=TAB)
    api.post("/tabs/budget/rows", json={"data": {"name": "Food", "plan": 100, "on": True}})
    data = api.get("/tabs/budget/view").get_json()["data"]
    assert data["sheet"]["currency"] == data["watch"]["currency"] == data["plan"]["currency"] == "EUR"
    got = api.post("/tabs/budget/blocks/sheet/query", json={"period": "2030-05"}).get_json()
    assert got["currency"] == "EUR"

    from PyQt6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held while drawing
    from assistant.calendar_ui.playground import blocks
    ctx = blocks.Ctx(tab=TAB, act=lambda *a, **k: True)
    stat = blocks.make(TAB["blocks"][-1], data["plan"], ctx)
    assert stat.findChild(QLabel, "pg_stat_value").text() == "100 EUR"
    grid = blocks.make(TAB["blocks"][0], data["sheet"], ctx.for_set("months"))
    assert grid.findChild(QLabel, "pg_grid_currency").text() == "Amounts in EUR"
    flags = blocks.make(TAB["blocks"][1], {"sections": [{"key": "biggest_over", "title": "t", "lines": [
        {"label": "Food", "detail": "2030-05", "amount": 30, "tone": "over"}]}], "currency": "EUR"}, ctx)
    assert flags.findChild(QLabel, "pg_flag_amount").text() == "30 EUR"
    assert blocks.money(5, "") == "5"
