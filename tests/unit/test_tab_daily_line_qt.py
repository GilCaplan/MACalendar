"""The daily line on the computer, clicked: Shuffle changes the line and
Accept moves a suggested one into the lines (Gil, 2026-12-07). Invented tab,
the Flask test client, a stand-in model."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QLabel, QPushButton  # noqa: E402

from assistant.playground import daily_line  # noqa: E402
from tests.unit.test_reading_foot_mark_qt import api, qapp, tabs  # noqa: E402,F401
from tests.unit.test_tab_daily_line import TAB  # noqa: E402
from tests.unit.test_tab_renderer_qt import click, panel_for  # noqa: E402


def _button(p, name) -> QPushButton:
    return next(b for b in p.findChildren(QPushButton, name) if b.isVisible())


def _open_more(p) -> None:
    """Suggest sits folded under More lines (Gil's pick B3)."""
    from PyQt6.QtWidgets import QToolButton
    fold = next(b for b in p.findChildren(QToolButton, "pg_daily_more") if b.isVisible())
    if not fold.isChecked():
        click(fold)


def _line(p) -> str:
    return next(lab for lab in p.findChildren(QLabel, "pg_daily_text") if lab.isVisible()).text()


def test_shuffle_and_accept_by_clicking(api, tabs, qapp, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QSettings
    QSettings("MACalendar", "daily_line").clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    for text in ("Best meal this year?", "A dish you can cook?", "Street food you miss?"):
        api.post("/tabs/openers/rows", json={"data": {"line": text, "kind": "food"}})
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": "Favourite breakfast?", "group": "food"}])
    p = panel_for(TAB, api, tabs)
    p.resize(700, 800)
    p.show()
    qapp.processEvents()
    first = _line(p)
    click(_button(p, "pg_daily_shuffle"))
    qapp.processEvents()
    assert _line(p) != first
    _open_more(p)
    click(_button(p, "pg_daily_suggest"))
    qapp.processEvents()
    drafts = [lab.text() for lab in p.findChildren(QLabel, "pg_daily_draft") if lab.isVisible()]
    assert drafts and drafts[0].startswith("Favourite breakfast?")
    click(_button(p, "pg_daily_accept"))
    qapp.processEvents()
    assert not [lab for lab in p.findChildren(QLabel, "pg_daily_draft") if lab.isVisible()]
    assert api.get("/tabs/openers/view").get_json()["data"]["today"]["counts"]["food"] == 4


def test_genre_chips_narrow_the_line_and_a_narrow_window_needs_no_sideways_scroll(api, tabs, qapp):  # noqa: F811
    from PyQt6.QtCore import QSettings
    QSettings("MACalendar", "daily_line").clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    api.post("/tabs/openers/rows", json={"data": {"line": "Best meal this year?", "kind": "food"}})
    api.post("/tabs/openers/rows", json={"data": {"line": "Next trip?", "kind": "travel"}})
    p = panel_for(TAB, api, tabs)
    p.resize(360, 800)
    qapp.processEvents()
    chips = {b.text(): b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.isVisible()}
    assert set(chips) == {"Any", "food", "travel"} and chips["Any"].isChecked()
    click(chips["travel"])
    qapp.processEvents()
    assert _line(p) == "Next trip?"
    block = next(w for w in p.findChildren(QLabel, "pg_daily_text") if w.isVisible()).parent().parent()
    assert block.minimumSizeHint().width() <= 360


def test_a_genre_with_an_ampersand_reads_as_written(api, tabs, qapp):  # noqa: F811
    tab = {**TAB, "name": "amp", "fields": [TAB["fields"][0], {"key": "kind", "type": "choice",
                                                                "choices": ["Food & places", "travel"]}],
           "sets": {"drafts": [TAB["fields"][0], {"key": "kind", "type": "choice",
                                                  "choices": ["Food & places", "travel"]}]}}
    assert api.put("/tabs/amp", json=tab).status_code in (200, 201)
    p = panel_for(tab, api, tabs)
    qapp.processEvents()
    chip = next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.property("group") == "Food & places")
    assert chip.text() == "Food && places"                          # drawn as "Food & places"


def test_edit_and_remove_the_line_by_clicking(api, tabs, qapp, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QInputDialog

    from assistant.calendar_ui.playground import blocks
    QSettings("MACalendar", "daily_line").clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    for text in ("Best meal this year?", "Next trip?"):
        api.post("/tabs/openers/rows", json={"data": {"line": text, "kind": "food"}})
    p = panel_for(TAB, api, tabs)
    qapp.processEvents()
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Reworded by hand?", True)))
    click(_button(p, "pg_daily_edit"))
    qapp.processEvents()
    assert _line(p) == "Reworded by hand?"
    asked = []
    monkeypatch.setattr(blocks, "confirm", lambda parent, text: asked.append(text) or True)
    click(_button(p, "pg_daily_remove"))
    qapp.processEvents()
    assert asked and "Reworded by hand?" in asked[0]
    assert api.get("/tabs/openers/view").get_json()["data"]["today"]["counts"][""] == 1


def test_a_suggestion_says_its_genre_under_another_chip_and_accepting_redraws_the_list(api, tabs, qapp,  # noqa: F811
                                                                                        monkeypatch):
    """Made under Any, a travel suggestion showed with no genre under the food
    chip, as if it were food; and an accepted line was missing from the tab's
    list of every line until the tab was opened again."""
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QLineEdit
    QSettings("MACalendar", "daily_line").clear()
    tab = {**TAB, "name": "openers2", "blocks": [*TAB["blocks"], {"type": "list", "id": "all", "source": "rows",
                                                                   "show": ["line"]}]}
    assert api.put("/tabs/openers2", json=tab).status_code in (200, 201)
    for text in ("Best meal this year?", "A dish you can cook?"):
        api.post("/tabs/openers2/rows", json={"data": {"line": text, "kind": "food"}})
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": "Which train ride would you take again?",
                                                               "group": "travel"}])
    p = panel_for(tab, api, tabs)
    p.resize(700, 900)
    qapp.processEvents()
    assert "2 lines in all genres" in [lab.text() for lab in p.findChildren(QLabel) if lab.isVisible()]
    _open_more(p)
    QTest.keyClicks(next(e for e in p.findChildren(QLineEdit, "pg_daily_prompt") if e.isVisible()), "on a train")
    _open_more(p)
    click(_button(p, "pg_daily_suggest"))
    qapp.processEvents()
    chip = next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.isVisible() and b.property("group") == "food")
    click(chip)
    qapp.processEvents()
    shown = [lab.text() for lab in p.findChildren(QLabel) if lab.isVisible()]
    assert "travel" in shown and "2 lines in food" in shown
    assert next(e for e in p.findChildren(QLineEdit, "pg_daily_prompt") if e.isVisible()).text() == "on a train"
    assert not [b for b in p.findChildren(QPushButton, "pg_daily_accept_all") if b.isVisible()]   # just one
    click(_button(p, "pg_daily_accept"))
    qapp.processEvents()
    qapp.processEvents()
    listed = [lab.text() for lab in p.findChildren(QLabel) if lab.isVisible()]
    assert "Which train ride would you take again?" in listed       # the list block drew it too


def test_more_lines_is_folded_until_suggestions_wait(api, tabs, qapp, monkeypatch):  # noqa: F811
    from PyQt6.QtWidgets import QToolButton

    from assistant.calendar_ui.playground import blocks
    blocks._DAILY_KEPT.clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    api.post("/tabs/openers/rows", json={"data": {"line": "Next trip?", "kind": "travel"}})
    p = panel_for(TAB, api, tabs)
    qapp.processEvents()
    fold = next(b for b in p.findChildren(QToolButton, "pg_daily_more") if b.isVisible())
    assert fold.text().strip() == "More lines" and not fold.isChecked()
    assert not [b for b in p.findChildren(QPushButton, "pg_daily_suggest") if b.isVisible()]
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": "Best station snack?", "group": "food"},
                                                               {"text": "Window or aisle?", "group": "travel"}])
    api.post("/tabs/openers/blocks/today/query", json={"do": "suggest", "group": "", "count": 2})
    blocks._DAILY_KEPT.clear()                                      # a fresh window: nothing remembered
    p.reload()
    qapp.processEvents()
    fold = next(b for b in p.findChildren(QToolButton, "pg_daily_more") if b.isVisible())
    assert fold.isChecked() and "(2 waiting)" in fold.text()           # opens itself when drafts wait
