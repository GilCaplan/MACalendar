"""History on the Mac (TASKS 63b): grouped by day, filtered, expandable, and
plain text throughout. Widgets held by reference; the API is faked."""
from __future__ import annotations

import datetime as _dt
import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from assistant.calendar_ui import history_view  # noqa: E402

NOW = _dt.datetime.now().astimezone()
ENTRIES = [
    {"id": 3, "at": NOW.isoformat(), "type": "voice", "device": "Kitchen phone",
     "said": "lunch with Dana friday", "did": "Added lunch", "ok": True, "changes": [],
     "fixed": {"by": "Study PC", "phone_said": "lunch with Dana friday",
               "hub_said": "lunch with Dana friday",
               "differences": {"fields": {"time": ["12:00", "13:00"]}}}},
    {"id": 2, "at": NOW.isoformat(), "type": "text", "device": "Study PC",
     "said": "<b>bold</b> <img src=x>", "did": "Added a task", "ok": True,
     "changes": [{"record_type": "todo", "record_id": 9, "action": "create_todo"}], "fixed": None},
    {"id": 1, "at": (NOW - _dt.timedelta(days=1)).isoformat(), "type": "prompt",
     "device": "iPhone", "said": "what's on today", "did": "", "ok": False, "changes": [],
     "fixed": None},
]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(qapp):
    v = history_view.HistoryView(fetch=lambda: ENTRIES)
    v.show()
    v.reload_now()
    yield v
    v.close()
    v.deleteLater()


def _heads(v):
    out = []
    for i in range(v.tree.topLevelItemCount()):
        day = v.tree.topLevelItem(i)
        out += [(day.text(0), day.child(j).text(0)) for j in range(day.childCount())]
    return out


def _pick(combo, value):
    combo.setFocus()
    while combo.currentData() != value:
        QTest.keyClick(combo, Qt.Key.Key_Down)


def test_grouped_by_day_newest_first_with_device_and_kind(view):
    heads = _heads(view)
    assert [d for d, _ in heads] == ["Today", "Today", "Yesterday"]
    assert "Spoken on Kitchen phone: lunch with Dana friday" in heads[0][1]
    assert "[fixed by Study PC]" in heads[0][1]
    assert "Typed on Study PC" in heads[1][1]
    assert "(did not work)" in heads[2][1]


def test_expanding_shows_what_it_did_and_the_hubs_fix(view):
    entry = view.tree.topLevelItem(0).child(0)
    lines = [entry.child(i).text(0) for i in range(entry.childCount())]
    assert "Did: Added lunch" in lines
    assert "time: 12:00 became 13:00" in lines


def test_the_filter_narrows_the_list(view):
    _pick(view.filter_combo, "text")
    assert [h for _, h in _heads(view)] == [_heads(view)[0][1]] and "Typed" in _heads(view)[0][1]
    _pick(view.filter_combo, "fixed")
    assert len(_heads(view)) == 1 and "fixed by" in _heads(view)[0][1]


def test_markup_in_what_was_said_stays_text(view):
    typed = view.tree.topLevelItem(0).child(1)
    assert "<b>bold</b> <img src=x>" in typed.text(0)      # shown literally, not rendered


def test_nothing_to_show_says_so(qapp):
    v = history_view.HistoryView(fetch=lambda: [])
    v.reload_now()
    assert not v.empty.isHidden() and v.tree.topLevelItemCount() == 0
    v.deleteLater()


def test_an_unreachable_server_is_an_empty_history(monkeypatch):
    def boom(*_a, **_k):
        raise OSError("refused")
    monkeypatch.setattr(history_view.urllib.request, "urlopen", boom)
    assert history_view.fetch_history(8080, {}) == []


def test_device_list_escapes_names_and_labels(qapp, monkeypatch):
    """A device names itself when it enrols, and the signed-in list is rich
    text: markup in a name or label must show as text, never render."""
    from PyQt6.QtWidgets import QVBoxLayout, QWidget

    from assistant.calendar_ui import account_panel
    monkeypatch.setattr(account_panel.sessions, "list_for",
                        lambda: [{"user_id": "u1", "label": "<img src=x>phone", "last_seen": 0}])
    monkeypatch.setattr(account_panel.registry, "get", lambda uid: {"display_name": "<b>Eve</b>"})
    host = QWidget()
    lay = QVBoxLayout(host)
    account_panel.AccountPanel._devices(None, lay, {"muted": "#888", "text": "#000"})
    shown = lay.itemAt(0).widget().text()
    assert "&lt;img src=x&gt;phone" in shown and "&lt;b&gt;Eve&lt;/b&gt;" in shown
    assert "<img" not in shown
    host.deleteLater()


BY_HAND = [
    {"id": -2, "at": NOW.isoformat(), "type": "manual", "device": "Studio Mac", "said": "",
     "did": "Created event: Swim, 2026-12-04 07:00", "ok": True,
     "changes": [{"record_type": "event", "record_id": 4, "action": "created"}], "fixed": None},
    {"id": -1, "at": NOW.isoformat(), "type": "upload", "device": "Kitchen phone", "said": "",
     "did": "Created to-do: <i>Goggles</i>", "ok": True, "changes": [], "fixed": None},
    ENTRIES[0],
]


def test_done_by_hand_or_uploaded_reads_as_what_was_done(qapp):
    """TASKS 63d: nothing was said, so the heading is what was done."""
    v = history_view.HistoryView(fetch=lambda: BY_HAND)
    v.show()
    v.reload_now()
    heads = [h for _, h in _heads(v)]
    assert "By hand on Studio Mac: Created event: Swim, 2026-12-04 07:00" in heads[0]
    assert "Uploaded on Kitchen phone: Created to-do: <i>Goggles</i>" in heads[1]   # literal text
    first = v.tree.topLevelItem(0).child(0)
    assert not [first.child(i).text(0) for i in range(first.childCount())
                if first.child(i).text(0).startswith("Did:")], "the heading already says it"
    _pick(v.filter_combo, "manual")
    assert [h for _, h in _heads(v)] == [heads[0]]
    _pick(v.filter_combo, "upload")
    assert [h for _, h in _heads(v)] == [heads[1]]
    v.close()
    v.deleteLater()


def test_a_real_fix_lists_the_fields_that_differed_and_never_crashes(qapp):
    """The offline reconcile stores `differences.fields` as a LIST of field
    names (offline/reconcile.py); read as a dict it crashed the calendar window
    on start once such an entry reached History (2026-12-02)."""
    real = [{**ENTRIES[0], "fixed": {"by": "Study PC", "phone_said": "lunch friday",
                                     "hub_said": "lunch friday at one",
                                     "differences": {"fields": ["start", "title"],
                                                     "phone_only": [], "mac_only": []}}}]
    v = history_view.HistoryView(fetch=lambda: real)
    v.show()
    v.reload_now()
    texts = []
    top = v.tree.topLevelItem(0)
    stack = [top]
    while stack:
        it = stack.pop()
        texts.append(it.text(0))
        stack += [it.child(i) for i in range(it.childCount())]
    assert "Differed in: start, title" in texts
