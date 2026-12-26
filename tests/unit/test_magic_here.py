"""Magic words on a computer without Swift (the PC): the same list and the same
reading as the phone, and a player that plays over the window and goes away."""
from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from assistant import magic_words
from assistant.magic import words
from scripts.gen_magic_words import OUT, SWIFT, catalog
from tests.unit.test_easter_egg import CASES, PACKS


def test_the_list_is_the_phones():
    assert json.loads(OUT.read_text(encoding="utf-8")) == catalog(SWIFT.read_text(encoding="utf-8")), \
        "EggCatalog.swift changed: python scripts/gen_magic_words.py"
    assert len(words.catalog()["things"]) > 45


@pytest.mark.parametrize("said", list(CASES))
def test_words_summon_what_they_do_on_the_phone(said):
    assert words.summoned(said, plural=1) == CASES[said]


@pytest.mark.parametrize("said", list(PACKS))
def test_plurals_bring_as_many_as_on_the_phone(said):
    assert words.summoned(said)[0] == PACKS[said][0]


def test_every_figure_has_its_drawing_and_every_effect_its_code():
    from assistant.calendar_ui import magic_player as mp
    speeds = json.loads((mp.SPRITES / "speeds.json").read_text())
    for t in words.catalog()["things"]:
        if t["effect"]:
            assert hasattr(mp.Show, "_" + t["id"]), t["id"]
        else:
            assert (mp.SPRITES / f"{t['id']}.webp").exists() and speeds[t["id"]] > 0, \
                f"{t['id']} has no drawing: MACalendar-iOS/Tools/egg_sprites.swift makes them"


@pytest.fixture
def window():
    from PyQt6.QtWidgets import QApplication, QMainWindow
    app = QApplication.instance() or QApplication([])
    w = QMainWindow()
    w.resize(900, 640)
    w.setStyleSheet("QMainWindow { background: #000000; }")
    w.show()
    yield w
    w.close()
    app.processEvents()


def test_every_one_draws_something_all_through_and_leaves(window):
    from PyQt6.QtGui import QImage

    from assistant.calendar_ui.magic_player import SECONDS, Show
    for t in words.catalog()["things"]:
        now = [0.0]
        show = Show(window, [t["id"]], clock=lambda: now[0])  # noqa: B023
        show.timer.stop()
        seen = 0
        for at in (0.18, 0.35, 0.5, 0.62, 0.8):
            now[0] = SECONDS * at
            img = QImage(show.size(), QImage.Format.Format_ARGB32)
            img.fill(0)
            show.render(img, flags=show.RenderFlag(0))
            bits = img.constBits().asstring(img.sizeInBytes())
            seen += bits.count(0) < len(bits) - 4000
        assert seen >= 3, t["id"]
        gone = []
        show.done.connect(lambda: gone.append(1))  # noqa: B023
        now[0] = SECONDS + 0.1
        show._tick()
        assert gone, t["id"]


def test_a_bare_word_plays_and_is_not_sent_and_a_command_that_names_one_is(monkeypatch, tmp_path):
    class Stage:
        class asked:
            played: list = []

            @classmethod
            def emit(cls, ids):
                cls.played.append(ids)
    monkeypatch.setenv("MACALENDAR_MAGIC_WORDS", str(tmp_path))
    assert not magic_words.heard("dragon", bare=True)        # nothing to play it with (the API): sent as it is
    monkeypatch.setattr(magic_words, "_stage", Stage)
    assert magic_words.heard("dragon!", bare=True)
    assert not magic_words.heard("walk the dog at 5", bare=True)
    assert magic_words.heard("walk the dog at 5", bare=False)
    assert Stage.asked.played == [["dragon"], ["dog"]]
    magic_words.switch_here(False)
    assert not magic_words.heard("dragon!", bare=True) and not magic_words.on_here()


def test_the_layer_lets_clicks_through(window):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton

    from assistant.calendar_ui.magic_player import Stage
    pressed = []
    b = QPushButton("Under it", window)
    b.setGeometry(300, 200, 200, 100)
    b.clicked.connect(lambda _=False: pressed.append(1))
    b.show()
    stage = Stage()
    stage.asked.emit(["snow"])
    assert stage.now is not None and stage.now.isVisible()
    QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, pos=b.geometry().center())
    assert pressed
    stage.now.timer.stop()
    stage.now.deleteLater()


def test_saturday_night_says_shavua_tov_once(window, monkeypatch, tmp_path):
    import datetime as dt

    from assistant import clock
    from assistant.calendar_ui.magic_player import Stage
    at = [dt.datetime(2026, 12, 26, 12, 0)]
    monkeypatch.setattr(clock, "now", lambda: at[0])
    monkeypatch.setattr(clock, "today", lambda: at[0].date())
    monkeypatch.setenv("MACALENDAR_MAGIC_WORDS", str(tmp_path))
    from PyQt6.QtWidgets import QApplication
    monkeypatch.setattr(QApplication, "activeWindow", staticmethod(lambda: window))
    stage = Stage()
    monkeypatch.setattr(magic_words, "_stage", stage)
    out = magic_words.shabbat_ends().astimezone().replace(tzinfo=None)      # this computer's own clock
    at[0] = out - dt.timedelta(minutes=1)
    magic_words.festival_tick()
    assert stage.now is None                                  # still Shabbat
    at[0] = out + dt.timedelta(minutes=1)
    with monkeypatch.context() as m:
        m.setattr(magic_words, "_jewish_calendar", lambda: False)
        magic_words.festival_tick()
    assert stage.now is None                                  # the Jewish calendar is switched off
    magic_words.festival_tick()
    show = stage.now
    assert show.text == "Shavua Tov!"
    show.timer.stop()
    stage.now = None
    magic_words.festival_tick()
    assert stage.now is None                                  # once
    show.deleteLater()
    at[0] = dt.datetime(2027, 4, 24, 12, 0)                   # chol hamoed: Shabbat still ends
    assert magic_words.shabbat_ends()
    at[0] = dt.datetime(2026, 12, 27, 20, 0)
    assert magic_words.shabbat_ends() is None
