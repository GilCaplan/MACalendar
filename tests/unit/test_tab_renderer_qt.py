"""The Mac draws any valid tab description (T9b/c): each block a native
widget, typed into and clicked like a person would; a block it does not know
is a small note, never a crash; untrusted text is shown, never rendered; and
custom tabs get a sidebar row after the built-in ones. Invented tabs only,
served by the Flask test client, never the live API."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.host import CustomTabs  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402

READING_LOG = {
    "name": "reading_log", "label": "Reading log", "icon": "book.open",
    "fields": [{"key": "title", "type": "text", "required": True},
               {"key": "pages", "type": "number"},
               {"key": "rating", "type": "choice", "choices": ["ok", "good", "great"]}],
    "blocks": [{"type": "heading", "text": "What I read"},
               {"type": "text", "text": "One line per book."},
               {"type": "form", "id": "add", "fields": ["title", "pages"]},
               {"type": "list", "id": "all", "show": ["title", "pages", "rating"],
                "actions": ["rows.update", "rows.delete"]},
               {"type": "stat", "id": "total", "label": "Pages", "measure": "sum", "field": "pages"},
               {"type": "stat", "id": "books", "label": "Books", "measure": "count"}]}
CHORES = {"name": "chores", "label": "Chores",
          "blocks": [{"type": "form", "id": "new", "action": "todo.create", "submit": "Add chore"},
                     {"type": "list", "id": "open", "source": "todos", "actions": ["todo.toggle"]},
                     {"type": "button", "label": "Water the plants", "action": "todo.create",
                      "values": {"title": "Water the plants"}}]}


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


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


def panel_for(spec, api, tabs) -> TabPanel:
    assert api.put(f"/tabs/{spec['name']}", json=spec).status_code == 200
    p = TabPanel(spec["name"], spec["label"], tabs, sync=True)
    p.resize(600, 800)
    p.show()                                  # laid out, so a click lands where a person's would
    p.reload()
    return p


def texts(p) -> list[str]:
    return [lab.text() for lab in p.findChildren(QLabel) if lab.text()]


def click(w):
    # a redraw's layout lands before the click: the scroll area grows a tall tab
    # one round after the redraw, and until then its buttons may have no height
    QApplication.processEvents()
    QApplication.processEvents()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def test_every_block_is_drawn_and_a_form_adds_a_record(qapp, api, tabs):
    p = panel_for(READING_LOG, api, tabs)
    assert {"What I read", "One line per book.", "Nothing here yet.", "Pages", "Books"} <= set(texts(p))
    QTest.keyClicks(p.findChild(QLineEdit, "pg_input_title"), "A novel")
    QTest.keyClicks(p.findChild(QLineEdit, "pg_input_pages"), "320")
    click(p.findChild(QPushButton, "pg_submit"))
    assert "A novel · 320" in texts(p)
    assert [lab.text() for lab in p.findChildren(QLabel, "pg_stat_value")] == ["320", "1"]
    assert p.findChild(QLineEdit, "pg_input_title").text() == ""          # cleared for the next one


def test_a_refusal_is_shown_and_the_inputs_are_kept(qapp, api, tabs):
    p = panel_for(READING_LOG, api, tabs)
    QTest.keyClicks(p.findChild(QLineEdit, "pg_input_pages"), "many")
    click(p.findChild(QPushButton, "pg_submit"))
    note = p.findChild(QLabel, "pg_note")
    assert not note.isHidden() and "required" in note.text()
    assert p.findChild(QLineEdit, "pg_input_pages").text() == "many"


def test_a_row_is_edited_and_deleted_from_its_own_buttons(qapp, api, tabs):
    api.put("/tabs/reading_log", json=READING_LOG)
    api.post("/tabs/reading_log/rows", json={"data": {"title": "A play", "pages": 90}})
    p = panel_for(READING_LOG, api, tabs)

    def fill():
        dlg = next(w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        box = dlg.findChild(QLineEdit, "pg_edit_pages")
        box.clear()
        QTest.keyClicks(box, "95")
        click(dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save))

    edit = p.findChild(QPushButton, "pg_edit")
    QApplication.processEvents()
    QTimer.singleShot(0, fill)                # runs inside the dialog's own loop
    QTest.mouseClick(edit, Qt.MouseButton.LeftButton)
    assert "A play · 95" in texts(p)
    from assistant.calendar_ui.playground import blocks
    asked = []
    no, yes = (lambda parent, text: asked.append(text) or False), (lambda parent, text: True)
    blocks.confirm, real = no, blocks.confirm             # a delete asks first; No keeps it
    try:
        click(p.findChild(QPushButton, "pg_delete"))
        assert asked == ["Delete \u201cA play · 95\u201d?"] and "A play · 95" in texts(p)
        blocks.confirm = yes
        click(p.findChild(QPushButton, "pg_delete"))
    finally:
        blocks.confirm = real
    assert "Nothing here yet." in texts(p)
    assert api.get("/tabs/reading_log/rows").get_json()["rows"] == []


def test_to_dos_are_created_and_ticked_off_through_their_own_routes(qapp, api, tabs):
    p = panel_for(CHORES, api, tabs)
    QTest.keyClicks(p.findChild(QLineEdit, "pg_input_title"), "Sweep the porch")
    click(p.findChild(QPushButton, "pg_submit"))
    click(p.findChild(QPushButton, "pg_button"))
    assert {"Sweep the porch", "Water the plants"} <= set(texts(p))
    box = p.findChildren(QCheckBox, "pg_toggle")[0]
    click(box)
    done = [t for t in api.get("/todos?list=all&include_completed=true").get_json() if t.get("completed")]
    assert len(done) == 1


def test_an_unknown_block_is_a_note_and_the_rest_still_draws(qapp):
    view = {"tab": {"name": "x", "label": "X", "fields": [],
                    "blocks": [{"type": "hologram"}, {"type": "heading", "text": "Still here"}]},
            "data": {}}
    p = TabPanel("x", "X", TabClient(transport=lambda *a: (200, view)), sync=True)
    p.reload()
    assert p.findChild(QLabel, "pg_unknown") is not None
    assert "hologram" not in " ".join(texts(p)) and "Still here" in texts(p)


def test_untrusted_text_is_shown_as_text_never_rendered(qapp, api, tabs):
    p = panel_for({**READING_LOG, "blocks": [{"type": "heading", "text": "<b>bold</b><img src=x>"}]}, api, tabs)
    lab = next(lab for lab in p.findChildren(QLabel) if "<b>" in lab.text())
    assert lab.textFormat() == Qt.TextFormat.PlainText


class _Sidebar(QWidget):
    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)

    def add_nav(self, label, glyph):
        btn = QPushButton("  " + label)
        btn.setProperty("glyph", glyph)
        self.lay.addWidget(btn)
        return btn


class _Window(QWidget):
    """What CustomTabs uses of the calendar window."""

    def __init__(self):
        super().__init__()
        self._panels = {"tasks": QWidget()}
        self._stack = QStackedWidget()
        self._sidebar = _Sidebar()
        self._view_mode = "month"

    def _set_view(self, mode):
        self._view_mode = mode
        if mode in self._panels:
            self._stack.setCurrentWidget(self._panels[mode])

    def _arrange_nav(self):
        pass

    def _restyle_view_buttons(self):
        pass


def test_custom_tabs_get_a_row_after_the_built_ins_and_follow_the_list(qapp, api, tabs):
    api.put("/tabs/reading_log", json=READING_LOG)
    w = _Window()
    host = CustomTabs(w, tabs, sync=True)
    host.refresh()
    btn = w._view_btn_reading_log
    assert btn.text().strip() == "Reading log" and btn.property("glyph") == "book_open"
    assert host.modes() == [("Reading log", "reading_log")]
    click(btn)
    assert w._view_mode == "reading_log" and w._stack.currentWidget() is w._panels["reading_log"]

    api.put("/tabs/reading_log", json={**READING_LOG, "label": "Books read", "icon": "no.such.icon"})
    host.refresh()
    assert btn.text().strip() == "Books read" and btn.property("glyph") == "list"
    api.delete("/tabs/reading_log")
    host.refresh()
    assert "reading_log" not in w._panels and w._view_mode == "month" and host.modes() == []


def test_the_registry_is_one_class_per_block():
    from assistant.playground.spec import BLOCK_TYPES
    named = set(BLOCK_TYPES)
    assert named <= set(blocks.BLOCKS)


def test_the_reading_blocks_draw_and_a_day_is_marked_by_clicking_it(qapp, api, tabs):
    from PyQt6.QtWidgets import QToolButton

    from tests.unit.test_tab_blocks_reading import PHRASES, SPENDING, TODAY, WALKS
    p = panel_for(WALKS, api, tabs)
    assert not p.findChild(QPushButton, f"pg_day_{TODAY.isoformat()}").isVisibleTo(p)   # one line until opened
    click(p.findChild(QToolButton, "pg_marks_toggle"))
    today = p.findChild(QPushButton, f"pg_day_{TODAY.isoformat()}")
    assert today.isVisibleTo(p) and today.text() == (TODAY.strftime("%b ") if TODAY.day == 1 else "") + str(TODAY.day)
    click(today)
    assert p.findChild(QLabel, "pg_streak").text() == "Walked · 1 day in a row"
    click(p.findChild(QToolButton, "pg_marks_toggle"))                  # a redraw starts closed: open it
    click(p.findChild(QPushButton, f"pg_day_{TODAY.isoformat()}"))     # and off again
    assert api.get("/tabs/walks/rows").get_json()["rows"] == []

    api.put("/tabs/spending", json=SPENDING)
    for kind, amount in (("food", 12), ("fuel", 40)):
        api.post("/tabs/spending/rows", json={"data": {"kind": kind, "amount": amount}})
    p = panel_for(SPENDING, api, tabs)
    assert [lab.text() for lab in p.findChildren(QLabel, "pg_cell")] == ["food", "1", "12", "fuel", "1", "40"]
    assert [b.width() for b in p.findChildren(QWidget, "pg_bar")] == [48, 160]

    api.put("/tabs/phrasebook", json=PHRASES)
    api.post("/tabs/phrasebook/rows", json={"data": {"here": "good morning", "there": "<b>bonjour</b>"}})
    p = panel_for({**PHRASES, "blocks": [{**PHRASES["blocks"][0], "start": ""}]}, api, tabs)
    pair = [lab for lab in p.findChildren(QLabel, "pg_pair_text")]
    assert [lab.text() for lab in pair] == ["good morning", "<b>bonjour</b>"]
    assert pair[1].textFormat() == Qt.TextFormat.PlainText


def test_a_built_ins_description_is_a_second_row_behind_the_flag(qapp, api, tabs, monkeypatch):
    import types

    # The twin mechanism, shown on Tasks (the richest description). Tasks itself
    # retired its hand-built screen, so it is pinned un-retired for this test.
    from assistant.playground import catalog
    monkeypatch.setattr(catalog, "RETIRED", catalog.RETIRED - {"tasks"})
    w = _Window()
    w._config = types.SimpleNamespace(playground=types.SimpleNamespace(builtin_descriptions=False))
    host = CustomTabs(w, tabs, sync=True)
    host.refresh()
    assert host.modes() == []
    w._config.playground.builtin_descriptions = True
    host.refresh()
    assert ("MACTasks (described)", "tasks~described") in host.modes()
    assert "tasks" in w._panels and w._panels["tasks"] is not w._panels["tasks~described"]   # the old one stays
    p = w._panels["tasks~described"]
    w._stack.setCurrentWidget(p)
    w._stack.resize(600, 800)
    w._stack.show()
    assert not p.findChild(QPushButton, "pg_edit_tab").isHidden()        # opens read only, to duplicate
    from PyQt6.QtWidgets import QDialog, QToolButton

    from assistant.calendar_ui.playground import blocks as _b
    add = next(x for x in p.findChildren(_b.Create))                     # Add task, then its form
    orig = _b.CreateDialog.exec

    def fill(dlg):
        QTest.keyClicks(dlg.inputs["title"], "Return the library book")
        return QDialog.DialogCode.Accepted
    _b.CreateDialog.exec = fill
    try:
        add.open(add.data["options"][0])
    finally:
        _b.CreateDialog.exec = orig
    qapp.processEvents()
    tick = next(b for b in p.findChildren(QToolButton, "pg_card_todo.toggle") if not b.isHidden())
    assert tick.text() == "" and tick.accessibleName() == "Not done"    # a compact row's tick: a drawn ring
    click(tick)
    done = api.get("/todos?list=all&include_completed=true").get_json()
    assert [(t["title"], bool(t["completed"])) for t in done] == [("Return the library book", True)]


def test_marked_days_sit_under_their_weekday_and_the_i_explains(qapp, api, tabs):
    import datetime

    from PyQt6.QtWidgets import QGridLayout, QToolButton

    from tests.unit.test_tab_blocks_reading import TODAY, WALKS
    p = panel_for(WALKS, api, tabs)
    assert "Tap a day" in p.findChild(QToolButton, "pg_marks_info").toolTip()
    grid = next(g for g in p.findChildren(QGridLayout) if g.indexOf(p.findChild(QPushButton, f"pg_day_{TODAY}")) >= 0)
    heads = [grid.itemAtPosition(0, c).widget().text() for c in range(7)]
    assert heads == ["S", "M", "T", "W", "T", "F", "S"]                 # the week starts on Sunday here
    for k in range(10):
        day = TODAY - datetime.timedelta(days=k)
        at = grid.getItemPosition(grid.indexOf(p.findChild(QPushButton, f"pg_day_{day}")))
        assert at[1] == (day.weekday() + 1) % 7, (day, at)              # Sunday column 0


def test_a_reading_tab_ends_with_back_to_top(qapp, api, tabs):
    from assistant.calendar_ui.playground.panel import is_long
    from tests.unit.test_tab_blocks_reading import PHRASES, WALKS
    assert is_long(PHRASES) and not is_long(WALKS)
    eight = {"blocks": [{"type": "heading", "text": str(i)} for i in range(8)]}    # the Plans tab's size
    assert not is_long(eight) and is_long({"blocks": eight["blocks"] * 2})
    p = panel_for(PHRASES, api, tabs)
    btn = p.findChild(QPushButton, "pg_back_to_top")
    p._scroll.verticalScrollBar().setMaximum(500)
    p._scroll.verticalScrollBar().setValue(300)
    click(btn)
    assert p._scroll.verticalScrollBar().value() == 0


def test_a_readings_zoom_is_continuous_on_one_language_or_both_and_stacks_them(qapp, api, tabs, monkeypatch):
    """Gil, 2026-12-02/03: zoom on a continuous scale like a magnifier, on one
    language or both with both still shown, laid out so they never run into
    each other. The choice is kept in memory here, never in real settings."""
    from PyQt6.QtWidgets import QSlider, QToolButton

    from assistant.calendar_ui.playground import blocks
    from tests.unit.test_tab_blocks_reading import PHRASES, TODAY
    kept = {"zoom": 1.0, "zoom_on": "both", "show": "both", "layout": "auto"}
    monkeypatch.setattr(blocks, "reading_prefs", lambda: dict(kept))
    monkeypatch.setattr(blocks, "save_reading_prefs", lambda p: kept.update(p))
    today_first = {**PHRASES, "blocks": [{**PHRASES["blocks"][0], "start": TODAY.isoformat(), "per_day": 1}]}
    api.put("/tabs/phrasebook", json=today_first)
    api.post("/tabs/phrasebook/rows", json={"data": {"here": "good morning", "there": "בוקר טוב"}})
    p = panel_for(today_first, api, tabs)
    p.resize(900, 600)
    p.show()
    qapp.processEvents()
    pair = next(x for x in p.findChildren(blocks.TextPair) if not x.isHidden())

    def texts():
        qapp.processEvents()
        return [lab for lab in pair.findChildren(QLabel, "pg_pair_text")
                if not lab.isHidden() and not lab.parentWidget().isHidden()]

    def size(lab):
        return float(lab.styleSheet().split("font-size:")[1].split("px")[0])
    assert [t.text() for t in texts()] == ["good morning", "בוקר טוב"]
    assert p.findChild(QToolButton, "pg_pair_size").text() == "Zoom"
    slider = pair.findChild(QSlider, "pg_pair_zoom")
    slider.setValue(137)                                                    # any point on the scale
    assert kept["zoom"] == 1.37 and size(texts()[0]) == size(texts()[1]) > 0
    pair._acts["zoom_on:right"].trigger()                                   # Hebrew only grows; both stay
    en, he = texts()
    assert size(he) > size(en) and len(texts()) == 2
    assert he.alignment() & Qt.AlignmentFlag.AlignRight
    pair._acts["show:left"].trigger()
    assert [t.text() for t in texts()] == ["good morning"]
    pair._acts["show:both"].trigger()
    assert not pair.stacked()                                               # wide window, modest zoom
    slider.setValue(180)
    assert pair.stacked()                                                   # large: one above the other
    pair._acts["layout:side"].trigger()
    assert not pair.stacked()


def test_a_tab_reads_itself_the_first_time_it_is_shown(qapp, api, tabs):
    """After a restart a retired built-in (Tasks, Timer) waited for the calendar
    file to change before it was read, and showed empty (Gil, 2026-12-02)."""
    from assistant.calendar_ui.playground.panel import TabPanel
    api.put("/tabs/walks", json={"name": "walks", "label": "Walks", "fields": [{"key": "on", "type": "date"}],
                                 "blocks": [{"type": "heading", "id": "h", "text": "Walked"}]})
    p = TabPanel("walks", "Walks", tabs, sync=True)
    assert p._view is None
    p.show()                                   # nobody called reload: showing it reads it
    assert p._view is not None and p._view["tab"]["name"] == "walks"


def test_a_reading_day_opens_its_section_and_the_plan_is_changed_in_its_dialog(qapp, fresh_calendar, tmp_path, monkeypatch):
    """Gil, 2026-12-03: a missed day is opened from the marks, read and marked
    (late, amber); the plan (books, chapter, start) is changed in the app."""
    import datetime

    from PyQt6.QtWidgets import QDialog, QToolButton

    from assistant.api.server import create_app
    from assistant.calendar_ui.playground import blocks
    from assistant.calendar_ui.playground.panel import TabPanel
    from assistant.playground import reading
    root = tmp_path / "texts"
    for lang, words in (("en", ("one", "two")), ("xx", ("uno", "dos"))):
        d = root / lang / "G"
        d.mkdir(parents=True)
        (d / "Sample Book.md").write_text(f"[Sample Book 1:1] {words[0]}\n[Sample Book 2:1] {words[1]}\n")
        (d / "Next Book.md").write_text("[Next Book 1:1] next\n")
    monkeypatch.setattr(reading, "corpus_root", lambda config=None: root)
    api = create_app().test_client()
    today = reading.reading_day(datetime.datetime.now(), 6)
    start = today - datetime.timedelta(days=1)
    tab = {"name": "daily", "label": "Daily", "fields": [{"key": "day", "type": "date"}], "blocks": [
        {"type": "day_marks", "id": "done", "field": "day", "reads": "read", "open": True},
        {"type": "text_pair", "id": "read", "source": "corpus", "work": "Sample Book", "left": "en", "right": "xx",
         "start": start.isoformat(), "marks": "day"}]}
    assert api.put("/tabs/daily", json=tab).status_code == 200

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    p = TabPanel("daily", "Daily", TabClient(transport=go), sync=True)
    p.resize(900, 700)
    p.show()
    p.reload()
    qapp.processEvents()
    marks = next(x for x in p.findChildren(blocks.DayMarks) if not x.isHidden())
    seen = {}

    def read_it(dlg):
        seen["texts"] = [lab.text() for lab in dlg.findChildren(QLabel, "pg_day_text")]
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, "exec", lambda self: read_it(self))
    marks._open(next(d for d in marks.data["days"] if d["date"] == start.isoformat()))
    assert seen["texts"] == ["one", "uno"]
    days = {d["date"]: d for d in api.get("/tabs/daily/view").get_json()["data"]["done"]["days"]}
    assert days[start.isoformat()]["done"] and days[start.isoformat()]["late"]
    qapp.processEvents()
    marks = next(x for x in p.findChildren(blocks.DayMarks) if not x.isHidden())
    late = marks.findChild(QPushButton, f"pg_day_{start.isoformat()}")
    assert blocks.LATE in late.styleSheet()

    pair = next(x for x in p.findChildren(blocks.TextPair) if not x.isHidden())
    assert pair.findChild(QToolButton, "pg_pair_plan") is not None

    def plan_it(dlg):
        dlg.query.setText("next")
        dlg._find()
        dlg._add(dlg.found.item(0).data(Qt.ItemDataRole.UserRole))
        dlg.parts.setCurrentItem(dlg.parts.topLevelItem(1))
        dlg._move(-1)                                          # Next Book first
        dlg.when.setCurrentIndex(dlg.when.findData("tomorrow"))
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(blocks.ReadingPlanDialog, "exec", lambda self: plan_it(self))
    pair.edit_plan()
    plan = api.get("/tabs/daily/reading/read").get_json()
    assert [w["name"] for w in plan["works"]] == ["Next Book", "Sample Book"]
    from assistant.playground import reading as _reading
    tomorrow = _reading.reading_day(datetime.datetime.now(), 6) + datetime.timedelta(days=1)
    assert plan["start"] == tomorrow.isoformat()          # the READING's tomorrow (turnover 06:00)


def test_reading_text_goes_to_four_times_and_grows_on_a_wide_window(qapp):
    """Gil: 'the text doesn't go big enough, especially on bigger screens'."""
    from assistant.calendar_ui.playground import blocks
    assert blocks.ZOOM_MAX == 4.0
    ctx = blocks.Ctx(tab={}, act=lambda *a, **k: None)
    pair = blocks.TextPair({"type": "text_pair", "id": "r", "left": "en", "right": "he"}, {"items": []}, ctx)
    narrow, wide = pair.base_px(800), pair.base_px(1600)
    assert wide > narrow and wide <= narrow * blocks.TextPair.WIDE_MAX
