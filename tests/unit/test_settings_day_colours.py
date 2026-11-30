"""Settings ▸ Hebrew Calendar: each kind of day's colour is chosen by clicking
its swatch (Gil, 2026-11-30: "make it configurable what colors gets each
one"). Only a colour that differs from the built-in is saved; "Default
colours" puts every swatch back. Real clicks; the colour dialog answers a
fixed colour (it is a modal the test cannot click into)."""
from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QColorDialog, QPushButton  # noqa: E402

from assistant import config_store  # noqa: E402
from assistant import observance as ob  # noqa: E402
from assistant.calendar_ui.settings_dialog import open_settings  # noqa: E402
from tests.unit.test_settings_observance import SAMPLE, _drive, _Window, app  # noqa: E402, F401


def _run(tmp_path, monkeypatch, interact):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(SAMPLE + "\nhebrew_calendar:\n  tint_days: true\n")
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg): real(updates, path))
    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor("#123456")))
    window = _Window()
    failures: list = []
    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    return cfg.read_text(), window


def test_clicking_a_swatch_picks_and_saves_only_what_changed(app, tmp_path, monkeypatch):  # noqa: F811
    def interact(dlg):
        sw = dlg.findChild(QPushButton, "day_colour_chag")
        assert sw is not None, "no swatch for chag"
        QTest.mouseClick(sw, Qt.MouseButton.LeftButton)
        assert sw.property("hex") == "#123456"
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)
    out, window = _run(tmp_path, monkeypatch, interact)
    assert window._config.hebrew_calendar.day_colors == {"chag": "#123456"}
    assert "#123456" in out and ob.DEFAULT_DAY_COLORS["shabbat"] not in out


def test_default_colours_puts_every_swatch_back(app, tmp_path, monkeypatch):  # noqa: F811
    def interact(dlg):
        QTest.mouseClick(dlg.findChild(QPushButton, "day_colour_festive"), Qt.MouseButton.LeftButton)
        QTest.mouseClick(dlg.findChild(QPushButton, "day_colours_reset"), Qt.MouseButton.LeftButton)
        assert dlg.findChild(QPushButton, "day_colour_festive").property("hex") == \
            ob.DEFAULT_DAY_COLORS["festive"]
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)
    _out, window = _run(tmp_path, monkeypatch, interact)
    assert window._config.hebrew_calendar.day_colors == {}
