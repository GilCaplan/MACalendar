"""The toolbar, less crowded (Gil, 2026-12-06): the account and the light /
dark switch are in More (the account a submenu, opened on hover); the four
views each show their whole word; type, upload and the mic sit in one pill
the height of the views, the mic a circle inside it."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QPushButton  # noqa: E402

from tests.unit.test_toolbar_overlap import _hosted_toolbar  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def signed_in(tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    from assistant import users
    from assistant.users import registry
    uid = registry.create_user("gil", "admin-pass", role="admin", display_name="Gil")
    users.set_process_default(uid)
    yield
    users.set_process_default(None)


def test_the_account_and_the_theme_are_in_more_not_on_the_bar(qapp, signed_in):
    win, host, bar = _hosted_toolbar(qapp)
    try:
        assert not win._user_chip.isVisible() and not win._theme_btn.isVisible()
        texts = [a.text() for a in win._more_menu.actions()]
        assert "Dark mode" in texts                       # light now: offers dark
        acct = win._user_chip.menu_
        assert acct.menuAction() in win._more_menu.actions() and acct.title() == "Account: Gil"
        assert [a.text() for a in acct.actions() if a.text()] == ["Account && Sharing…", "Switch user…",
                                                                    "Sign out"]
        called = []
        win._on_toggle_theme = lambda: called.append(1)      # the action calls the window's switch
        win._theme_act.triggered.disconnect()
        win._theme_act.triggered.connect(lambda: win._on_toggle_theme())
        win._theme_act.trigger()
        assert called == [1]
    finally:
        host.close()


def test_no_account_entry_without_users(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "none.json"))
    from assistant import users
    users.set_process_default(None)
    win, host, bar = _hosted_toolbar(qapp)
    try:
        assert not win._user_chip.menu_.menuAction().isVisible()
    finally:
        host.close()


def test_each_view_shows_its_whole_word(qapp):
    from PyQt6.QtGui import QFontMetrics
    win, host, bar = _hosted_toolbar(qapp)
    try:
        for mode in ("month", "week", "day", "agenda"):
            b = getattr(win, f"_view_btn_{mode}")
            f = b.font()
            f.setBold(True)
            assert b.width() >= QFontMetrics(f).horizontalAdvance(b.text()) + 20, mode
    finally:
        host.close()


def test_the_input_pill_is_the_height_of_the_views_and_holds_its_buttons(qapp):
    win, host, bar = _hosted_toolbar(qapp)
    try:
        qapp.processEvents()
        assert abs(win._input_group.height() - win._seg_group.height()) <= 2
        g = win._input_group.rect()
        for b in win._input_group.findChildren(QPushButton):
            if b.isVisible():
                r = b.geometry()
                assert r.top() >= 2 and r.bottom() <= g.bottom() - 2, b.toolTip()
                assert r.right() <= g.right() - 3, b.toolTip()
    finally:
        host.close()
