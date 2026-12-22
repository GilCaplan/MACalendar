"""The chats panel on the PC (T35), clicked and typed into, with the real
server half behind it (`view.act` on a scratch store): what a click does is
what the server then holds."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit, QMenu, QWidget  # noqa: E402

from assistant.calendar_ui.playground import blocks, chats_panel  # noqa: E402
from assistant.features.ask import view  # noqa: E402
from assistant.features.ask.store import Store  # noqa: E402


@pytest.fixture
def made(tmp_path):
    app = QApplication.instance() or QApplication([])
    from PyQt6.QtCore import QSettings
    QSettings("MACalendar", "ask").setValue("chats_panel", "true")
    chats_panel.KEPT.update(folders=set(), shown=0, bin=False)
    st = Store(str(tmp_path / "ask.db"))
    sent = []

    def ask(action, values=None, rid=None, **kw):
        sent.append(dict(values or {}))
        from assistant.playground.client import request_for      # what goes over the wire, as the PC sends it
        _method, _path, body = request_for("ask", action, dict(values or {}), rid)
        return view.act(None, None, None, body, st=st, have=[])
    first = view.view(None, None, None, st=st, have=[])
    w = blocks.make({"type": "chat", "id": "chat"}, first, blocks.Ctx(tab={}, act=lambda *a: True, ask=ask,
                                                                       ask_later=lambda a, v, r, done: done(ask(a, v, r))))
    w.resize(1100, 700)
    w.show()
    yield w, st, sent, app
    w.timer.stop()
    w.close()
    w.deleteLater()
    app.processEvents()


def _chat(st, title, *said):
    cid = st.new_chat(title)
    for i, text in enumerate(said):
        st.add_turn(cid, "user" if i % 2 == 0 else "assistant", text)
    return cid


def _item(panel, words):
    it = next((x for x in _all(panel.tree) if x.text(0) == words), None)
    assert it is not None, f"{words!r} is not in the panel: {[x.text(0) for x in _all(panel.tree)]}"
    panel.tree.scrollToItem(it)
    return it


def _all(tree):
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    out = []
    while stack:
        it = stack.pop(0)
        out.append(it)
        stack += [it.child(i) for i in range(it.childCount())]
    return out


def _click(panel, it, button=Qt.MouseButton.LeftButton, double=False):
    rect = panel.tree.visualItemRect(it)
    at = rect.center()
    if double:                                         # as a mouse does it: a click, then the double-click
        QTest.mouseClick(panel.tree.viewport(), button, pos=at)
        QTest.mouseDClick(panel.tree.viewport(), button, pos=at)
    else:
        QTest.mouseClick(panel.tree.viewport(), button, pos=at)


def _menu_pick(monkeypatch, *path):
    """The next context menu: the action at `path` (menu words, then the item) is chosen."""
    chosen = []

    def exec_(menu, *a, **k):
        m = menu
        for words in path[:-1]:
            m = next(a.menu() for a in m.actions() if a.menu() is not None and a.text() == words)
        act = next(a for a in m.actions() if a.text() == path[-1])
        chosen.append(act.text())
        act.trigger()
        return act
    monkeypatch.setattr(QMenu, "exec", exec_)
    return chosen


def _reload(w, app):
    w.side.reload()
    app.processEvents()


def test_the_panel_shows_folders_and_chats_by_day_and_a_click_opens_one(made):
    w, st, sent, app = made
    a = _chat(st, "Budget", "How much?")
    b = _chat(st, "Trips", "Where to?")
    work = st.new_folder("Work")
    st.move([a], work)
    _reload(w, app)
    assert w.side.isVisible() and w.wants_rail
    words = [x.text(0) for x in _all(w.side.tree)]
    assert "FOLDERS" in words and "Work" in words and "TODAY" in words and "Trips" in words
    _click(w.side, _item(w.side, "Trips"))
    assert w.data["chat"] == b
    _click(w.side, _item(w.side, "Work"))              # a folder opens, and its chats are asked for
    app.processEvents()
    assert {"do": "list", "folder": work}.items() <= sent[-1].items() or any(s.get("folder") == work for s in sent)
    _click(w.side, _item(w.side, "Budget"))
    assert w.data["chat"] == a


def test_search_shows_the_words_lit_up_and_opens_the_chat_at_that_message(made):
    w, st, sent, app = made
    _chat(st, "Other", "Anything on Friday?")
    a = _chat(st, "Week", "What is on Tuesday?", "On Tuesday you have the dentist at 9.")
    _reload(w, app)
    w.side.search.setFocus()
    QTest.keyClicks(w.side.search, "dentist")
    w.side._wait.timeout.emit()
    app.processEvents()
    assert w.side.found.isVisible() and not w.side.tree.isVisible()
    assert w.side.found.count() == 1
    label = w.side.found.itemWidget(w.side.found.item(0))
    assert "dentist</span>" in label.text() and "Week" in label.text()
    rect = w.side.found.visualItemRect(w.side.found.item(0))
    QTest.mouseClick(w.side.found.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    assert w.data["chat"] == a
    w.side.search.clear()
    w.side._wait.timeout.emit()
    assert w.side.tree.isVisible()


def test_search_for_nothing_there_says_so(made):
    w, st, sent, app = made
    _chat(st, "x", "hello")
    _reload(w, app)
    QTest.keyClicks(w.side.search, "zebra")
    w.side._wait.timeout.emit()
    assert w.side.nothing.isVisible() and not w.side.found.isVisible()


def test_delete_goes_to_recently_deleted_and_undo_brings_it_back(made):
    w, st, sent, app = made
    a = _chat(st, "Budget", "How much?")
    _reload(w, app)
    _click(w.side, _item(w.side, "Budget"))
    w.side.tree.setFocus()
    QTest.keyClick(w.side.tree, Qt.Key.Key_Delete)
    assert st.chat(a)["deleted_at"] and w.side.undo_bar.isVisible()
    assert any(x.text(0).startswith("Recently deleted") for x in _all(w.side.tree))
    QTest.mouseClick(w.side.undo_button, Qt.MouseButton.LeftButton)
    assert st.chat(a)["deleted_at"] == "" and not w.side.undo_bar.isVisible()


def test_move_to_a_folder_from_the_right_click_menu(made, monkeypatch):
    w, st, sent, app = made
    a = _chat(st, "Budget", "How much?")
    st.new_folder("Work")
    _reload(w, app)
    chosen = _menu_pick(monkeypatch, "Move to", "Work")
    it = _item(w.side, "Budget")
    w.side._menu(w.side.tree.visualItemRect(it).center())
    assert chosen == ["Work"]
    assert st.chat(a)["folder"] == st.folders()[0]["id"]


def test_pin_from_the_menu_puts_it_under_pinned(made, monkeypatch):
    w, st, sent, app = made
    a = _chat(st, "Budget", "How much?")
    _reload(w, app)
    _menu_pick(monkeypatch, "Pin")
    w.side._menu(w.side.tree.visualItemRect(_item(w.side, "Budget")).center())
    assert st.chat(a)["pinned"] == 1
    assert "PINNED" in [x.text(0) for x in _all(w.side.tree)]


def test_a_new_folder_is_made_and_named_in_place(made):
    w, st, sent, app = made
    _chat(st, "x", "y")
    _reload(w, app)
    QTest.mouseClick(w.side.new_folder_button, Qt.MouseButton.LeftButton)
    assert [f["name"] for f in st.folders()] == ["New folder"]
    editor = QApplication.focusWidget()
    assert isinstance(editor, QLineEdit) and editor is not w.side.search
    editor.selectAll()
    QTest.keyClicks(editor, "Travel")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    app.processEvents()
    assert [f["name"] for f in st.folders()] == ["Travel"]


def test_a_chat_is_renamed_in_place(made):
    w, st, sent, app = made
    a = _chat(st, "Budget", "How much?")
    _reload(w, app)
    it = _item(w.side, "Budget")
    _click(w.side, it, double=True)
    editor = QApplication.focusWidget()
    assert isinstance(editor, QLineEdit)
    editor.selectAll()
    QTest.keyClicks(editor, "Money")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    app.processEvents()
    assert st.chat(a)["title"] == "Money"


def test_deleting_a_folder_from_the_menu_keeps_its_chats(made, monkeypatch):
    w, st, sent, app = made
    a = _chat(st, "Budget", "How much?")
    work = st.new_folder("Work")
    st.move([a], work)
    _reload(w, app)
    _menu_pick(monkeypatch, "Delete folder", "Yes, delete the folder (its chats stay)")
    w.side._menu(w.side.tree.visualItemRect(_item(w.side, "Work")).center())
    assert st.folders() == [] and st.chat(a)["folder"] == "" and st.chat(a)["deleted_at"] == ""


def test_a_branch_sits_under_the_chat_it_came_from(made):
    w, st, sent, app = made
    a = _chat(st, "Plan", "q", "an answer")
    b = st.fork(a, 10_000, "Plan, another way")
    st.add_turn(b, "user", "and then?")
    _reload(w, app)
    host = _item(w.side, "Plan")
    assert [host.child(i).text(0) for i in range(host.childCount())] == ["Plan, another way"]


def test_show_more_brings_the_older_chats(made):
    w, st, sent, app = made
    import sqlite3
    for i in range(view.PAGE + 3):
        cid = _chat(st, f"c{i:02d}", "hi")
        with sqlite3.connect(st.path) as c:              # each a minute newer than the last
            c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (f"2031-03-03T10:{i:02d}:00", cid))
    _reload(w, app)
    names = {x.text(0) for x in _all(w.side.tree)}
    assert "c00" not in names
    _click(w.side, _item(w.side, "Show more"))
    assert "c00" in {x.text(0) for x in _all(w.side.tree)}


def test_the_panel_hides_and_comes_back_and_says_when_the_sidebar_may_fold(made):
    w, st, sent, app = made
    QTest.mouseClick(w.side_button, Qt.MouseButton.LeftButton)
    assert not w.side.isVisible() and not w.wants_rail
    QTest.mouseClick(w.side_button, Qt.MouseButton.LeftButton)
    assert w.side.isVisible() and w.wants_rail


def test_the_sidebar_folds_to_a_strip_of_icons_and_opens_again():
    app = QApplication.instance() or QApplication([])
    from assistant.calendar_ui.sidebar import NavButton, Sidebar
    side = Sidebar()
    btn = side.add_nav("MACalendar", "calendar", "calendar")
    side.show()
    side.set_rail(True)
    assert side.width() == Sidebar.RAIL_W and not side._mini_cal.isVisible()
    assert btn.rail and btn.toolTip() == "MACalendar" and btn.text().strip() == "MACalendar"
    btn.grab()                                         # it paints, folded
    side.set_rail(False)
    assert side.width() == Sidebar.WIDE_W and side._mini_cal.isVisible() and not btn.rail
    assert isinstance(btn, NavButton)
    side.close()
    app.processEvents()



def _shown(parent, name):
    """The one on screen: a redrawn form's old widgets wait to be deleted."""
    return next(x for x in parent.findChildren(QWidget, name) if x.isVisible())


def test_chats_as_files_is_switched_and_placed_from_settings(made):
    w, st, sent, app = made
    w.toggle_settings()
    for _ in range(4):
        app.processEvents()
    keep = _shown(w.settings, "pg_chat_files_on")
    assert keep.isChecked()
    QTest.mouseClick(keep, Qt.MouseButton.LeftButton)
    for _ in range(4):
        app.processEvents()
    assert st.settings().get("files_on") is False
    keep = _shown(w.settings, "pg_chat_files_on")
    assert not keep.isChecked()
    QTest.mouseClick(keep, Qt.MouseButton.LeftButton)
    for _ in range(4):
        app.processEvents()
    place = _shown(w.settings, "pg_chat_files_at")
    target = os.path.join(os.path.dirname(os.path.realpath(os.environ["MACALENDAR_ASK_FILES"])), "picked")
    place.setFocus()
    QTest.keyClicks(place, target)
    QTest.keyClick(place, Qt.Key.Key_Return)
    for _ in range(4):
        app.processEvents()
    assert st.settings().get("files_at") == target


def test_the_window_folds_its_sidebar_while_a_panel_asks_and_opens_it_after():
    app = QApplication.instance() or QApplication([])
    from assistant.calendar_ui.feature_panel import FeaturePanel
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config

    class Side(FeaturePanel):
        feature_name = "zz_side"
        wants_rail = True

    win = CalendarWindow(config=load_config().model_copy(deep=True))
    try:
        panel = Side()
        win._stack.addWidget(panel)
        win._panels["zz_side"] = panel
        win._set_view("zz_side")
        assert win._sidebar.rail and win._sidebar.width() == win._sidebar.RAIL_W
        win._set_view("month")
        assert not win._sidebar.rail and win._sidebar.width() == win._sidebar.WIDE_W
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
