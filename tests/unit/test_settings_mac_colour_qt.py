"""Settings ▸ Tabs: MAC is drawn in one colour in every tab's name, picked by
clicking its swatch (Gil, 2026-12-22: "I want them all to be the same color
though", editable in Settings). The default is saved as nothing; "Default" puts
the swatch back. Real clicks; the colour dialog answers a fixed colour (it is
a modal the test cannot click into)."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QColorDialog, QPushButton  # noqa: E402

from assistant import config_store  # noqa: E402
from assistant.calendar_ui.settings_dialog import open_settings  # noqa: E402
from assistant.features import registry, settings  # noqa: E402
from tests.unit.test_settings_observance import SAMPLE, _drive, _Window, app  # noqa: E402, F401


def _run(tmp_path, monkeypatch, interact):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(SAMPLE)
    # The tab colours go where every feature switch goes: the config the
    # suite already points at, copied so this test's colours stay its own.
    feat = tmp_path / "features.yaml"
    feat.write_text("# hand-written — comments must survive a save\n"
                    + open(os.environ["MACALENDAR_CONFIG"]).read())
    monkeypatch.setenv("MACALENDAR_CONFIG", str(feat))
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg): real(updates, path))
    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor("#123456")))
    window = _Window()
    restyled: list = []
    window._restyle_view_buttons = lambda: restyled.append(True)
    failures: list = []
    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    return feat.read_text(), restyled


def test_clicking_the_swatch_saves_one_colour_and_repaints_the_sidebar(app, tmp_path, monkeypatch):  # noqa: F811
    def interact(dlg):
        sw = dlg.findChild(QPushButton, "mac_colour")
        assert sw is not None, "no MAC colour swatch"
        QTest.mouseClick(sw, Qt.MouseButton.LeftButton)
        assert sw.property("hex") == "#123456"
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)
    out, restyled = _run(tmp_path, monkeypatch, interact)
    assert "mac_colour:" in out and "#123456" in out
    assert "comments must survive" in out
    assert settings.mac_colour() == "#123456"
    assert {f.manifest()["colour"] for f in registry.all_features()} == {"#123456"}
    assert restyled, "the sidebar was not repainted after the save"


def test_default_puts_the_swatch_back_and_saves_nothing(app, tmp_path, monkeypatch):  # noqa: F811
    def interact(dlg):
        sw = dlg.findChild(QPushButton, "mac_colour")
        QTest.mouseClick(sw, Qt.MouseButton.LeftButton)
        QTest.mouseClick(dlg.findChild(QPushButton, "mac_colour_reset"), Qt.MouseButton.LeftButton)
        assert sw.property("hex") == settings.DEFAULT_MAC_COLOUR
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)
    out, restyled = _run(tmp_path, monkeypatch, interact)
    assert "#123456" not in out and "mac_colour" not in out
    assert settings.mac_colour() == settings.DEFAULT_MAC_COLOUR and not restyled
