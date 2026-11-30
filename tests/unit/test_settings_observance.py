"""The settings dialog's observance checkbox, driven with real clicks.

Per this repo's hard-won rule, a UI test that never sends a mouse event tests
nothing — so the checkbox is toggled with QTest.mouseClick on the widget and
the save happens by clicking the actual "Save Config" button, using the same
QTimer-drives-the-modal pattern as test_transcript_edit_dialog.py.

What must hold: unchecking "Skip Shabbat && yom tov in series (observance)"
and saving writes `enabled: false` into config.yaml's `observance:` section
through assistant/config_store — which means the file's comments (including
the inline one on the rewritten line) survive, and neighbouring keys are left
alone.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QWidget,
)

from assistant import config_store  # noqa: E402
from assistant.calendar_ui.settings_dialog import open_settings  # noqa: E402
from assistant.config import (  # noqa: E402
    AudioConfig,
    HebrewCalendarConfig,
    NLUConfig,
    UIConfig,
)
from tests.unit._settings_driver import drive_settings  # noqa: E402

SAMPLE = """\
# hand-written config — comments must survive a save
theme: "dark"   # startup theme

observance:
  # where sundown is computed for
  latitude: 31.7683
  enabled: true   # skip Shabbat & yom tov in series
"""


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# ── the least window that open_settings(self) needs ──────────────────


class _Tts:
    mute, voice, rate = False, "Samantha", 200


class _Pipeline:
    """No `_confirmer` — the real Pipeline has not had one since e3ea4f6, and
    a double that invents it is what let the dialog ship reading it (SIGABRT on
    open). See test_settings_real_shapes.py."""

    def __init__(self):
        self._tts = _Tts()


class _Observance:
    enabled = True


class _Config:
    def __init__(self):
        self.theme = "dark"
        self.ui = UIConfig()
        self.audio = AudioConfig()
        self.nlu = NLUConfig()
        self.hebrew_calendar = HebrewCalendarConfig()
        self.observance = _Observance()


class _Btn:
    def setVisible(self, _visible):
        pass


class _Window(QWidget):
    def __init__(self):
        super().__init__()
        self._pipeline = _Pipeline()
        self._config = _Config()
        self._dark = True
        self._view_mode = "month"
        self._view_btn_coursework = _Btn()
        self._view_btn_workout = _Btn()
        self._view_btn_timer = _Btn()

    def show_toast(self, *_):
        pass

    def refresh_calendar(self):
        pass

    def _apply_ui_config(self):
        pass

    def _apply_theme(self, _dark):
        pass

    def _set_view(self, _mode):
        pass


def _drive(interact, failures):
    """The real dialog, handed over by `open_settings` (`_settings_driver`)."""
    drive_settings(interact, failures)


def _click(widget):
    """Left-click over the widget's leading edge (a checkbox's indicator)."""
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier,
                     QPoint(8, widget.height() // 2))


# ── the tests ────────────────────────────────────────────────────────


def test_unchecking_and_saving_writes_enabled_false(app, tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(SAMPLE)
    # The dialog saves through config_store.set_values with its default path
    # (the repo's real config.yaml); aim the same comment-preserving writer
    # at the scratch file instead.
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg): real(updates, path))

    window = _Window()
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        cb = dlg.findChild(QCheckBox, "observance_enabled_cb")
        assert cb is not None, "observance checkbox missing from the dialog"
        seen["initially"] = cb.isChecked()
        _click(cb)
        seen["after_click"] = cb.isChecked()
        save = dlg.save_button
        QTest.mouseClick(save, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert seen["initially"] is True          # reflects observance.enabled
    assert seen["after_click"] is False       # the click really toggled it

    out = cfg.read_text()
    section = out.split("observance:")[1]
    assert "enabled: false" in section
    assert "latitude: 31.7683" in section     # neighbouring key untouched
    # Comments survive — the whole point of config_store — including the
    # inline one on the very line that was rewritten.
    assert "# hand-written config — comments must survive a save" in out
    assert "# where sundown is computed for" in out
    assert "enabled: false   # skip Shabbat & yom tov in series" in out


def test_checkbox_reflects_a_disabled_config(app):
    window = _Window()
    window._config.observance = type("O", (), {"enabled": False})()
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        cb = dlg.findChild(QCheckBox, "observance_enabled_cb")
        assert cb is not None, "observance checkbox missing from the dialog"
        seen["initially"] = cb.isChecked()
        dlg.reject()                          # look, don't save

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]

    assert seen["initially"] is False


def test_colour_each_day_by_kind_toggles_and_saves(app, tmp_path, monkeypatch):
    """TASKS 78: the tint switch, clicked and saved, writes tint_days; the
    legend names every coloured kind."""
    from assistant import observance as ob
    cfg = tmp_path / "config.yaml"
    cfg.write_text(SAMPLE + "\nhebrew_calendar:\n  tint_days: true\n")
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg): real(updates, path))
    window = _Window()
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        from PyQt6.QtWidgets import QLabel
        cb = dlg.findChild(QCheckBox, "tint_days_cb")
        assert cb is not None, "the tint switch is missing"
        seen["initially"] = cb.isChecked()
        seen["legend"] = [k for k, _ in ob.DISPLAY_KINDS
                          if dlg.findChild(QLabel, f"day_kind_legend_{k}") is not None]
        _click(cb)
        seen["after_click"] = cb.isChecked()
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    assert seen["initially"] is True and seen["after_click"] is False
    assert seen["legend"] == [k for k, _ in ob.DISPLAY_KINDS]
    assert "tint_days: false" in cfg.read_text()
    assert window._config.hebrew_calendar.tint_days is False
