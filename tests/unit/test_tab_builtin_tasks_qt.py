"""The described Tasks tab on the Mac, by real clicks: Up moves a task in its
list, and Clear all asks with the count before it deletes the done ones (No
keeps them). Invented tasks, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QTimer  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFrame, QLabel, QMessageBox, QPushButton, QToolButton  # noqa: E402

from assistant.calendar_ui.playground import blocks  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def click(w):
    # twice: the scroll area grows a tall tab one round after a redraw
    QApplication.processEvents()
    QApplication.processEvents()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def test_up_and_a_counted_clear_all(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    for title in ("First", "Second", "Third"):
        tabs.act("tasks", "todo.create", {"title": title})
    todos = api.get("/todos?list=all").get_json()
    for t in todos:
        tabs.act("tasks", "todo.update", {"list": "today"}, t["id"])
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    titles = lambda c: [w.text() for w in c.findChildren(QLabel) if w.text() in ("First", "Second", "Third")]  # noqa: E731
    assert titles(today) == ["First", "Second", "Third"]
    _act(today, "pg_card_todo.up", 1)                                   # under its ⋯ now (compact rows)
    today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    assert titles(today) == ["Second", "First", "Third"]

    for _ in range(2):
        today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
        click(today.findChildren(QToolButton, "pg_card_todo.toggle")[0])      # the row's tick
    done = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "done")
    clear = done.findChild(QPushButton, "pg_cards_clear")
    assert clear.text() == "Clear all (2)"
    seen = []

    def answer(which):
        def run():
            if getattr(done, "confirm_box", None) is None:
                QTimer.singleShot(20, run)
                return
            seen.append(done.confirm_box.text())
            click(done.confirm_box.button(which))
        QTimer.singleShot(0, run)
    answer(QMessageBox.StandardButton.No)
    click(clear)
    assert seen == ["Delete all 2 completed tasks?"]
    assert len(api.get("/todos?list=all&include_completed=true").get_json()) == 3
    answer(QMessageBox.StandardButton.Yes)
    click(clear)
    assert [t["title"] for t in api.get("/todos?list=all&include_completed=true").get_json()] == ["Third"]


def test_order_by_due_or_priority_and_clear_synced_asks_first(qapp, fresh_calendar, monkeypatch):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    for title, due, prio in (("Later", "2031-05-01", "low"), ("Undated", "", "high"), ("Soon", "2031-01-01", "")):
        tabs.act("tasks", "todo.create", {"title": title})
        tid = api.get("/todos?list=all").get_json()[-1]["id"]
        tabs.act("tasks", "todo.update", {"list": "today", "due_date": due or None, "priority": prio or "none"}, tid)
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    open_ = lambda: next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")  # noqa: E731
    titles = lambda: [w.text() for w in open_().findChildren(QLabel)  # noqa: E731
                      if w.text() in ("Later", "Undated", "Soon") and w.parent() is not None]
    assert titles() == ["Later", "Undated", "Soon"]
    _act(open_(), "pg_cards_sort_due_date")                             # Sort & filter, one small menu
    QApplication.processEvents()
    assert titles() == ["Soon", "Later", "Undated"]
    _act(open_(), "pg_cards_sort_priority")
    QApplication.processEvents()
    assert titles() == ["Undated", "Later", "Soon"]

    asked = []
    monkeypatch.setattr(blocks, "confirm", lambda _parent, text: asked.append(text) or False)
    click(p.findChild(QToolButton, "pg_fold_settings_head"))           # Settings is folded away
    QApplication.processEvents()
    clear = [b for b in p.findChildren(QPushButton, "pg_button") if b.text() == "Clear synced tasks"][0]
    click(clear)
    assert asked and asked[0].startswith("Remove the tasks the calendar sync added?")
    assert len(api.get("/todos?list=all").get_json()) == 3


def test_filter_by_one_tag_or_none(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    for title, tags in (("Tent", "Road trip, Outdoors"), ("Boots", "Outdoors"), ("Stamps", "")):
        tabs.act("tasks", "todo.create", {"title": title})
        tid = api.get("/todos?list=all").get_json()[-1]["id"]
        tabs.act("tasks", "todo.update", {"list": "today", "tags": tags}, tid)
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    open_ = lambda: next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")  # noqa: E731
    titles = lambda: sorted(w.text() for w in open_().findChildren(QLabel)  # noqa: E731
                            if w.text() in ("Tent", "Boots", "Stamps"))
    from PyQt6.QtGui import QAction
    chips = lambda: [a for a in open_().findChildren(QAction, "pg_cards_filter")]  # noqa: E731
    assert [a.text() for a in chips()] == ["All", "Outdoors", "Road trip", "None"]
    pick = lambda text: next(a for a in chips() if a.text() == text).trigger()  # noqa: E731
    pick("Road trip")
    assert titles() == ["Tent"]
    pick("Outdoors")
    assert titles() == ["Boots", "Tent"]
    pick("None")
    assert titles() == ["Stamps"]
    pick("All")
    assert titles() == ["Boots", "Stamps", "Tent"]


def test_sections_head_each_persons_tasks_only_when_there_is_more_than_one():
    items = [{"title": "a", "whose": "Mine"}, {"title": "b", "whose": "Dana"}, {"title": "c", "whose": "Mine"}]
    assert [(g, [i["title"] for i in m]) for g, m in blocks.sections_of(items, "whose")] == [
        ("Mine", ["a", "c"]), ("Dana", ["b"])]
    assert blocks.sections_of(items, "") == [("", items)]


def _act(cards, name, i=0):
    """One of a compact card's options under its ⋯ (or a Sort & filter entry)."""
    from PyQt6.QtGui import QAction
    QApplication.processEvents()
    cards.findChildren(QAction, name)[i].trigger()
    QApplication.processEvents()


def _detail(cards, name):
    """A card's detail, as a button or as its entry under More."""
    from PyQt6.QtGui import QAction
    btn = cards.findChild(QPushButton, name)
    if btn is not None:
        click(btn)
    else:
        QApplication.processEvents()
        cards.findChild(QAction, name).trigger()
    return cards.detail_dialog


def test_a_tasks_steps_and_files_by_clicking(qapp, fresh_calendar, tmp_path, monkeypatch):
    import io
    monkeypatch.setenv("MACALENDAR_TODO_FILES", str(tmp_path / "hub"))
    monkeypatch.setenv("MACALENDAR_ATTACHMENT_CACHE", str(tmp_path / "device"))
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}

    def raw(method, path, files):
        data = {k: (io.BytesIO(v[1]), v[0]) for k, v in (files or {}).items()} or None
        r = api.open(path, method=method, data=data, content_type="multipart/form-data" if data else None)
        return r.status_code, r.get_data()
    tabs = TabClient(transport=go, raw=raw)
    tabs.act("tasks", "todo.create", {"title": "Fix the bike"})
    tid = api.get("/todos?list=all").get_json()[0]["id"]
    api.post(f"/todos/{tid}/subtasks", json={"title": "Buy a tube"})
    picked = tmp_path / "manual.txt"
    picked.write_bytes(b"invented manual")
    opened = []
    monkeypatch.setattr(blocks, "pick_file", lambda parent: str(picked))
    monkeypatch.setattr(blocks, "open_file", opened.append)
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    cards = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    assert "0/1 done" in [w.text() for w in cards.findChildren(QLabel)]

    dlg = _detail(cards, "pg_card_detail_subtasks")
    # steps are a checklist now (2026-12-05): the tick, then "1 of 1 done" and the step crossed out
    from PyQt6.QtWidgets import QToolButton
    click([w for w in dlg.findChildren(QToolButton, "pg_step_tick") if w.isVisibleTo(dlg)][0])
    assert dlg.findChild(QLabel, "pg_steps_count").text() == "1 of 1 done"
    assert [w.font().strikeOut() for w in dlg.findChildren(QLabel, "pg_step_title") if w.isVisibleTo(dlg)] == [True]
    dlg.close()

    cards = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    dlg = _detail(cards, "pg_card_detail_files")
    click([w for w in dlg.findChildren(QPushButton, "pg_detail_add") if w.isVisibleTo(dlg)][0])
    assert [w.text() for w in dlg.findChildren(QLabel, "pg_detail_name") if w.isVisibleTo(dlg)] == ["manual.txt"]
    assert dlg.findChild(QLabel, "pg_detail_copies").text().startswith("Each file is fetched")
    click([w for w in dlg.findChildren(QPushButton, "pg_detail_attachment.open") if w.isVisibleTo(dlg)][0])
    assert len(opened) == 1 and open(opened[0], "rb").read() == b"invented manual"
    dlg.close()


def test_the_tags_i_explains_and_an_event_brings_its_todo_into_view(qapp, fresh_calendar):
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    for i in range(30):
        tabs.act("tasks", "todo.create", {"title": f"Task {i:02d}"})
    last = max(t["id"] for t in api.get("/todos?list=all").get_json())
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(900, 500)
    p.show()
    p.reload()
    tags = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("source") == "tags")
    click(tags.findChild(QToolButton, "pg_cards_info"))
    assert tags.info_box.text().startswith("How a to-do gets its tag:")
    assert tags.info_box.textFormat() == Qt.TextFormat.PlainText
    tags.info_box.close()
    bar = p._scroll.verticalScrollBar()
    bar.setValue(0)
    assert p.reveal(last) is True and bar.value() > 0
    assert p.reveal(999999) is False


def test_task_rows_are_neutral_and_keep_their_priority_colours(qapp, fresh_calendar):
    """Gil asked for more colour on 2026-12-05 ('the background color which on the pc is orange')
    and, on 2026-12-24, approved critique #16: every row amber meant nothing stood out, so rows
    are neutral and colour is kept for what means something: priority, overdue, today."""
    from assistant.api.server import create_app
    from assistant.calendar_ui import styles
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    tabs.act("tasks", "todo.create", {"title": "Pay rent", "priority": "high"})
    tid = api.get("/todos?list=all").get_json()[0]["id"]
    tabs.act("tasks", "todo.update", {"list": "today"}, tid)
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(900, 900)
    p.show()
    p.reload()
    today = next(c for c in p.findChildren(blocks.Cards) if c.spec.get("id") == "open")
    card = today.findChildren(QFrame, "pg_card")[0]
    # neutral: a row wears colour only when it is overdue or due today (critique #16, 2026-12-24)
    h = styles.BLUE.lstrip("#")
    assert f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},0.1)" not in card.styleSheet()
    assert blocks.DUE_OVERDUE not in card.styleSheet() and blocks.DUE_TODAY not in card.styleSheet()
    chip = today.findChildren(QLabel, "pg_card_priority")[0]
    assert blocks.PRIORITY_TONES["high"] in chip.styleSheet()


def test_ideas_is_a_third_switch_option_and_surprise_me_shows_its_pick(qapp, fresh_calendar):
    """Gil, 2026-12-06: a list for when there is time, and something to pick one."""
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    tabs = TabClient(transport=go)
    tabs.act("tasks", "todo.create", {"title": "Try pottery", "list_name": "ideas"})
    tabs.act("tasks", "todo_list.create", {"title": "Movies", "dated": True, "surprise": False})
    p = TabPanel("tasks", "Tasks", tabs, sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    switch = [b.text() for b in p.findChildren(QPushButton) if b.objectName().startswith("pg_switch_lists_")]
    assert switch == ["Today · 0", "General · 0", "Ideas · 1", "Movies · 0"]
    click(p.findChild(QPushButton, "pg_switch_lists_2"))
    surprise = next(b for b in p.findChildren(QPushButton) if b.text() == "Surprise me")
    assert surprise.isVisible()
    click(surprise)
    assert any(w.text() == "How about: Try pottery?" for w in p.findChildren(QLabel) if w.isVisible())


def test_surprise_me_on_an_empty_list_says_so(qapp, fresh_calendar):
    """Gil, 2026-12-21: the button "doesn't seem to work" on an empty Ideas list:
    the server said it was empty and nobody showed the words."""
    from assistant.api.server import create_app
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    p = TabPanel("tasks", "Tasks", TabClient(transport=go), sync=True)
    p.resize(1600, 1000)
    p.show()
    p.reload()
    click(p.findChild(QPushButton, "pg_switch_lists_2"))
    click(next(b for b in p.findChildren(QPushButton) if b.text() == "Surprise me"))
    assert any(w.text() == "Ideas is empty. Add a few first." for w in p.findChildren(QLabel) if w.isVisible())
