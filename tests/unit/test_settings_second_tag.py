"""Settings ▸ Tasks: the second-tag switch and its threshold, with real clicks
(DEVQA Q100). Unticking it greys the threshold; saving writes both into the
`todo:` section of config.yaml through the comment-keeping writer."""
from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QCheckBox, QSpinBox  # noqa: E402

from assistant import config_store  # noqa: E402
from assistant.calendar_ui.settings_dialog import open_settings  # noqa: E402
from assistant.config import TodoConfig  # noqa: E402
from tests.unit.test_settings_observance import SAMPLE, _click, _drive, _Window, app  # noqa: E402, F401


def test_the_switch_greys_the_threshold_and_both_are_saved(app, tmp_path, monkeypatch):  # noqa: F811
    cfg = tmp_path / "config.yaml"
    cfg.write_text(SAMPLE + "\ntodo:\n  second_tag: true\n  second_tag_threshold: 0.6\n")
    real = config_store.set_values
    monkeypatch.setattr(config_store, "set_values",
                        lambda updates, path=str(cfg): real(updates, path))
    window = _Window()
    window._config.todo = TodoConfig(second_tag=True)
    failures: list = []
    seen: dict = {}

    def interact(dlg):
        cb = dlg.findChild(QCheckBox, "second_tag_cb")
        spin = dlg.findChild(QSpinBox, "second_tag_threshold_spin")
        assert cb is not None and spin is not None, "Settings ▸ Tasks is missing its controls"
        seen["initially"] = (cb.isChecked(), spin.value(), spin.isEnabled())
        spin.setValue(75)
        _click(cb)
        seen["after"] = (cb.isChecked(), spin.isEnabled())
        QTest.mouseClick(dlg.save_button, Qt.MouseButton.LeftButton)

    _drive(interact, failures)
    open_settings(window)
    if failures:
        raise failures[0]
    assert seen["initially"] == (True, 60, True)
    assert seen["after"] == (False, False)            # unticked: the threshold greys out
    out = cfg.read_text()
    assert "second_tag: false" in out and "second_tag_threshold: 0.75" in out
    assert window._config.todo.second_tag is False
