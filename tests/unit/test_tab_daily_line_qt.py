"""The daily line on the computer, clicked: Shuffle changes the line and
Accept moves a suggested one into the lines (Gil, 2026-12-07). Invented tab,
the Flask test client, a stand-in model."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QFrame, QLabel, QPushButton  # noqa: E402

from assistant.playground import daily_line  # noqa: E402
from tests.unit.test_reading_foot_mark_qt import api, qapp, tabs  # noqa: E402,F401
from tests.unit.test_tab_daily_line import TAB  # noqa: E402
from tests.unit.test_tab_renderer_qt import click, panel_for  # noqa: E402


def _button(p, name) -> QPushButton:
    return next(b for b in p.findChildren(QPushButton, name) if b.isVisible())


def _open_more(p) -> None:
    """Suggest sits folded under Suggest new lines (Gil's pick B3)."""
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
    # the count is not said on the card (2026-12-08: "What is 93 lines in all... i dont understand")
    assert not [lab for lab in p.findChildren(QLabel, "pg_daily_count_label") if lab.isVisible()]
    _open_more(p)
    QTest.keyClicks(next(e for e in p.findChildren(QLineEdit, "pg_daily_prompt") if e.isVisible()), "on a train")
    _open_more(p)
    click(_button(p, "pg_daily_suggest"))
    qapp.processEvents()
    chip = next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.isVisible() and b.property("group") == "food")
    click(chip)
    qapp.processEvents()
    shown = [lab.text() for lab in p.findChildren(QLabel) if lab.isVisible()]
    assert "travel" in shown                                   # the genre is named; no count beside it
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
    assert fold.text().strip() == "Suggest new lines" and not fold.isChecked()
    assert not [b for b in p.findChildren(QPushButton, "pg_daily_suggest") if b.isVisible()]
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": "Best station snack?", "group": "food"},
                                                               {"text": "Window or aisle?", "group": "travel"}])
    api.post("/tabs/openers/blocks/today/query", json={"do": "suggest", "group": "", "count": 2})
    blocks._DAILY_KEPT.clear()                                      # a fresh window: nothing remembered
    p.reload()
    qapp.processEvents()
    fold = next(b for b in p.findChildren(QToolButton, "pg_daily_more") if b.isVisible())
    assert fold.isChecked() and "(2 waiting)" in fold.text()           # opens itself when drafts wait


def test_a_suggest_lands_on_the_tab_redrawn_while_it_wrote_and_only_one_runs(api, tabs, qapp,  # noqa: F811
                                                                             monkeypatch):
    """The 24B model takes 5-30s. A redraw meanwhile (an Accept, a reload)
    drew a fresh Suggest that could be pressed again, and the answer went to
    the block that was gone (a deleted widget, in a Qt slot)."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QLineEdit

    from assistant.calendar_ui.playground import blocks
    blocks._DAILY_KEPT.clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    api.post("/tabs/openers/rows", json={"data": {"line": "Next trip?", "kind": "travel"}})
    monkeypatch.setattr(daily_line, "_ask_model", lambda *a: [{"text": "Best station snack?", "group": "food"}])
    p = panel_for(TAB, api, tabs)
    waiting = []
    monkeypatch.setattr(p, "ask_later", lambda action, values, row_id, done: waiting.append((action, values,
                                                                                              row_id, done)))
    p.reload()
    qapp.processEvents()
    _open_more(p)
    click(_button(p, "pg_daily_suggest"))
    assert len(waiting) == 1
    p.reload()                                               # the tab drawn again while the model writes
    qapp.processEvents()
    qapp.processEvents()
    again = _button(p, "pg_daily_suggest")
    assert not again.isEnabled() and again.text() == "Writing..."
    box = next(e for e in p.findChildren(QLineEdit, "pg_daily_prompt") if e.isVisible())
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert len(waiting) == 1                                 # Enter does not start a second one
    action, values, row_id, done = waiting[0]
    done(p.ask(action, values, row_id))
    qapp.processEvents()
    drafts = [lab.text() for lab in p.findChildren(QLabel, "pg_daily_draft") if lab.isVisible()]
    assert drafts == ["Best station snack?"]
    assert _button(p, "pg_daily_suggest").isEnabled()
    shown = [lab.text() for lab in p.findChildren(QLabel, "pg_daily_short") if lab.isVisible()]
    assert shown == ["Only 1 of 5 were new enough to keep. Suggest again for more."]
    from assistant.calendar_ui import styles
    accept = _button(p, "pg_daily_accept").styleSheet()     # filled as on the phone, its words readable on it
    assert f"background: {styles.BLUE}" in accept and f"color: {styles.on_color(styles.BLUE)}" in accept
    click(_button(p, "pg_daily_reject"))
    qapp.processEvents()
    assert not [lab for lab in p.findChildren(QLabel, "pg_daily_short") if lab.isVisible()]


def test_an_empty_genre_opens_more_lines_and_the_accent_buttons_stay_readable(api, tabs, qapp):  # noqa: F811
    """"Press Suggest" pointed at a button folded away under More lines; and
    Shuffle and the picked chip wrote white on the accent, unreadable on a
    light one (teal, amber)."""
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QToolButton

    from assistant.calendar_ui import styles
    from assistant.calendar_ui.playground import blocks
    blocks._DAILY_KEPT.clear()
    QSettings("MACalendar", "daily_line").clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    api.post("/tabs/openers/rows", json={"data": {"line": "Next trip?", "kind": "travel"}})
    p = panel_for(TAB, api, tabs)
    qapp.processEvents()
    fold = next(b for b in p.findChildren(QToolButton, "pg_daily_more") if b.isVisible())
    assert not fold.isChecked()                              # Any has a line: folded
    click(next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.property("group") == "food"))
    qapp.processEvents()
    assert "Open Suggest new lines below" in _line(p)
    assert _button(p, "pg_daily_suggest").isVisible()
    on = styles.on_color(styles.BLUE)
    assert f"color: {on}" in p.findChildren(QPushButton, "pg_daily_shuffle")[-1].styleSheet()
    assert "color: white" not in _button(p, "pg_daily_chip").styleSheet()
    QSettings("MACalendar", "daily_line").clear()


def test_a_number_box_is_framed_like_the_other_inputs():
    """Dark mode drew the Suggest count with no visible edge (Gil's pick N6a)."""
    from assistant.calendar_ui import styles
    for dark in (False, True):
        sheet = styles.get_app_style(dark)
        assert "QComboBox, QSpinBox, QDoubleSpinBox {" in sheet
    styles.get_app_style(True)                                      # leave the module as the app sets it


def test_follow_ups_the_hint_and_the_form_following_the_genre_by_clicking(api, tabs, qapp, monkeypatch):  # noqa: F811
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QComboBox, QLineEdit

    from assistant.calendar_ui.playground import blocks
    QSettings("MACalendar", "daily_line").clear()
    blocks._DAILY_KEPT.clear()
    blocks._PICKED.clear()
    form = {"type": "form", "id": "add", "action": "rows.add", "fields": ["line", "kind"], "follow": "today"}
    tab = {**TAB, "blocks": [{**TAB["blocks"][0], "hint": "Who with, or what for?"}, form]}
    assert api.put("/tabs/openers", json=tab).status_code in (200, 201)
    for text, kind in (("Best meal this year?", "food"), ("Next trip?", "travel")):
        api.post("/tabs/openers/rows", json={"data": {"line": text, "kind": kind}})
    monkeypatch.setattr(daily_line, "_ask_follow_ups", lambda about, line, n: ["Who with?", "Why that one?", "Would you go back?"])
    p = panel_for(tab, api, tabs)
    qapp.processEvents()
    genre = next(c for c in p.findChildren(QComboBox, "pg_input_kind") if c.isVisible())
    assert genre.currentText() == ""                                # Any: no genre to start on
    chip = next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.isVisible() and b.property("group") == "travel")
    click(chip)
    qapp.processEvents()
    assert genre.currentText() == "travel"                          # follows the chip
    _open_more(p)
    assert next(e for e in p.findChildren(QLineEdit, "pg_daily_prompt") if e.isVisible()).placeholderText() == \
        "Who with, or what for?"
    click(_button(p, "pg_daily_follow"))
    qapp.processEvents()
    ups = [lab.text() for lab in p.findChildren(QLabel, "pg_daily_follow_up") if lab.isVisible()]
    assert ups == ["Who with?", "Why that one?", "Would you go back?"]       # the bullet hangs beside each
    assert not [b for b in p.findChildren(QPushButton, "pg_daily_follow") if b.isVisible()]


def test_the_list_searches_filters_and_shows_top_k_by_clicking(api, tabs, qapp, monkeypatch):  # noqa: F811
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QComboBox, QLineEdit, QSpinBox

    from assistant.calendar_ui.playground import blocks
    blocks._LIST_KEPT.clear()
    lst = {"type": "list", "id": "all", "source": "rows", "show": ["line", "kind"], "search": True,
           "filter": "kind", "top": 2, "actions": ["rows.delete"]}
    tab = {**TAB, "blocks": [lst]}
    assert api.put("/tabs/openers", json=tab).status_code in (200, 201)
    for text, kind in (("Best meal this year?", "food"), ("A meal you cooked?", "food"),
                       ("Next trip?", "travel"), ("A trip you'd repeat?", "travel")):
        api.post("/tabs/openers/rows", json={"data": {"line": text, "kind": kind}})
    p = panel_for(tab, api, tabs)
    qapp.processEvents()

    def rows():
        return [w for w in p.findChildren(QFrame, "pg_row") if w.isVisible()]

    def count():
        return next(lab for lab in p.findChildren(QLabel, "pg_list_count") if lab.isVisible()).text()
    assert len(rows()) == 2 and count() == "Showing 2 of 4"
    QTest.keyClicks(next(e for e in p.findChildren(QLineEdit, "pg_list_search") if e.isVisible()), "trip")
    qapp.processEvents()
    assert len(rows()) == 2 and count() == "Showing 2 of 2 (of 4 in all)"
    combo = next(c for c in p.findChildren(QComboBox, "pg_list_filter") if c.isVisible())
    combo.setCurrentIndex(1)                                        # food
    qapp.processEvents()
    assert count() == "Nothing matches."
    next(e for e in p.findChildren(QLineEdit, "pg_list_search") if e.isVisible()).clear()
    next(s for s in p.findChildren(QSpinBox, "pg_list_top") if s.isVisible()).setValue(5)
    qapp.processEvents()
    assert len(rows()) == 2 and count() == "Showing 2 of 2 (of 4 in all)"
    asked = []
    monkeypatch.setattr(blocks, "confirm", lambda parent, text: asked.append(text) or False)
    click(next(b for b in p.findChildren(QPushButton, "pg_delete") if b.isVisible()))
    assert asked and asked[0].startswith("Delete \u201c") and len(rows()) == 2   # No keeps it


def test_or_try_by_clicking_use(api, tabs, qapp):  # noqa: F811
    from PyQt6.QtCore import QSettings

    from assistant.calendar_ui.playground import blocks
    QSettings("MACalendar", "daily_line").clear()
    blocks._DAILY_KEPT.clear()
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    for text in ("Best meal this year?", "A dish you can cook?", "Street food you miss?", "Spiciest thing?"):
        api.post("/tabs/openers/rows", json={"data": {"line": text, "kind": "food"}})
    p = panel_for(TAB, api, tabs)
    qapp.processEvents()
    offered = [lab.text() for lab in p.findChildren(QLabel, "pg_daily_other_text") if lab.isVisible()]
    assert len(offered) == 3 and _line(p) not in offered
    click(_button(p, "pg_daily_use"))
    qapp.processEvents()
    assert _line(p) == offered[0]


def test_the_card_reads_on_a_narrow_window_and_in_a_thin_genre(api, tabs, qapp):  # noqa: F811
    """Checked on Gil's own tab drawn at 400px and in light mode (2026-12-08):
    the card's top row (genre, count, two icons) would not shrink and pushed the
    page sideways; a genre of one line showed a dimmed Shuffle that read as
    broken, and an empty one was labelled TODAY; Use was accent text on a white
    page; More lines was a size smaller than the tab's own folding heading."""
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QScrollArea, QToolButton

    from assistant.calendar_ui import styles
    from assistant.calendar_ui.playground import blocks
    QSettings("MACalendar", "daily_line").clear()
    blocks._DAILY_KEPT.clear()
    kinds = ["Food & places", "travel"]                  # a long genre, as Gil's are
    kind = {"key": "kind", "type": "choice", "choices": kinds}
    tab = {**TAB, "fields": [TAB["fields"][0], kind], "sets": {"drafts": [TAB["fields"][0], kind]},
           "blocks": [*TAB["blocks"], {"type": "heading", "id": "mine", "text": "Mine", "fold": "closed"}]}
    assert api.put("/tabs/openers", json=tab).status_code in (200, 201)
    for text in ("What is the best thing that happened to you this week, big or small?", "A dish you can cook?"):
        api.post("/tabs/openers/rows", json={"data": {"line": text, "kind": "Food & places"}})
    api.post("/tabs/openers/rows", json={"data": {"line": "Next trip?", "kind": "travel"}})
    p = panel_for(tab, api, tabs)
    p.resize(370, 800)
    qapp.processEvents()
    qapp.processEvents()
    assert p.findChild(QScrollArea).horizontalScrollBar().maximum() == 0
    more = next(b for b in p.findChildren(QToolButton, "pg_daily_more") if b.isVisible())
    mine = next(b for b in p.findChildren(QToolButton, "pg_fold_mine") if b.isVisible())
    assert more.styleSheet() == mine.styleSheet() and "font-size: 13px" in mine.styleSheet()   # one fold style
    click(next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.property("group") == "travel"))
    qapp.processEvents()
    shown = [lab.text() for lab in p.findChildren(QLabel) if lab.isVisible()]
    assert "TRAVEL" in shown and not any("line" in t and t[0].isdigit() for t in shown)
    assert not [b for b in p.findChildren(QPushButton, "pg_daily_shuffle") if b.isVisible()]   # nothing to shuffle to
    click(next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.property("group") == "Food & places"))
    qapp.processEvents()
    assert _button(p, "pg_daily_shuffle").isVisible()
    was = styles.BLUE
    styles.set_accent("#2dd4bf")                      # a light accent, on the light page panel_for draws
    try:
        light = panel_for(tab, api, tabs)
        qapp.processEvents()
        use = next(b for b in light.findChildren(QPushButton, "pg_daily_use") if b.isVisible())
        assert "color: #2dd4bf;" not in use.styleSheet()        # darkened to be read
    finally:
        styles.set_accent(was)
    api.delete("/tabs/openers/rows/" + next(r["id"] for r in api.get("/tabs/openers/rows").get_json()["rows"]
                                             if r["data"]["kind"] == "travel"))
    p.reload()
    qapp.processEvents()
    click(next(b for b in p.findChildren(QPushButton, "pg_daily_chip") if b.property("group") == "travel"))
    qapp.processEvents()
    shown = [lab.text() for lab in p.findChildren(QLabel) if lab.isVisible()]
    assert "TRAVEL" in shown and "TODAY" not in shown          # an empty genre names itself
    QSettings("MACalendar", "daily_line").clear()


def test_the_card_keeps_a_reading_width_on_a_wide_window(api, tabs, qapp):  # noqa: F811
    from assistant.calendar_ui.playground import blocks
    assert api.put("/tabs/openers", json=TAB).status_code in (200, 201)
    api.post("/tabs/openers/rows", json={"data": {"line": "Next trip?", "kind": "travel"}})
    p = panel_for(TAB, api, tabs)
    p.resize(1400, 800)
    qapp.processEvents()
    card = next(w for w in p.findChildren(QFrame, "pg_daily_card") if w.isVisible())
    assert blocks.DAILY_MAX_W - 40 <= card.width() <= blocks.DAILY_MAX_W              # fills up to the cap
    assert card.mapTo(p, card.rect().topLeft()).x() < 60                               # left, not centred
    text = next(w for w in p.findChildren(QLabel, "pg_daily_text") if w.isVisible())
    assert text.height() >= text.heightForWidth(text.width())                          # the line is not cut


def test_follow_ups_are_offered_not_ordered():
    """Gil, 2026-12-08: 'Remove the "then ask" or make it more generic cause its too direct'."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    for f in ("assistant/calendar_ui/playground/blocks.py",
              "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift"):
        src = (root / f).read_text()
        assert "THEN ASK" not in src and "TO KEEP IT GOING" in src, f



def test_show_k_is_typed_and_all_shows_every_line(api, tabs, qapp):  # noqa: F811
    """Gil, 2026-12-08: 'have the 20 editable so i can type what number and toggle between that and all'."""
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QSpinBox

    from assistant.calendar_ui.playground import blocks
    blocks._LIST_KEPT.clear()
    lst = {"type": "list", "id": "all", "source": "rows", "show": ["line"], "top": 2, "search": True}
    tab = {**TAB, "blocks": [lst]}
    assert api.put("/tabs/openers", json=tab).status_code in (200, 201)
    for i in range(5):
        api.post("/tabs/openers/rows", json={"data": {"line": f"Line {i}?", "kind": "food"}})
    p = panel_for(tab, api, tabs)
    qapp.processEvents()

    def rows():
        return [w for w in p.findChildren(QFrame, "pg_row") if w.isVisible()]
    k = next(w for w in p.findChildren(QSpinBox, "pg_list_top") if w.isVisible())
    k.lineEdit().selectAll()
    QTest.keyClicks(k.lineEdit(), "3")
    qapp.processEvents()
    assert len(rows()) == 3
    every = next(w for w in p.findChildren(QPushButton, "pg_list_all") if w.isVisible())
    click(every)
    qapp.processEvents()
    assert len(rows()) == 5 and not next(w for w in p.findChildren(QSpinBox, "pg_list_top") if w.isVisible()).isEnabled()
    click(next(w for w in p.findChildren(QPushButton, "pg_list_all") if w.isVisible()))
    qapp.processEvents()
    assert len(rows()) == 3                                         # back to the number typed



def test_a_number_box_draws_its_arrows_in_both_themes():
    """Framed for dark mode, the number boxes lost their arrows: once a QSpinBox is
    styled, Qt draws them only from an image (2026-12-08 UI check)."""
    import os

    from assistant.calendar_ui import styles
    for dark in (False, True):
        sheet = styles.get_app_style(dark)
        for name in ("up", "down"):
            path = sheet.split(f"QSpinBox::{name}-arrow")[1].split('url("')[1].split('")')[0]
            assert os.path.exists(path) and "<polyline" in open(path).read()
    styles.get_app_style(True)
