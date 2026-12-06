"""The accent chosen in Settings reaches every surface the moment it is saved
(Gil, 2026-12-06: "make sure the color in settings applies wherever relevant,
I think in some places it might be hardcoded"). Four modules had imported the
accent BY VALUE (`from styles import BLUE`), which Python binds at import, so
after a change the mini calendar, Month's today number and Agenda's Today
header stayed the old colour until a restart. Scratch stores only."""
from __future__ import annotations

import os
import pathlib
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.unit.test_hostile_text_mac import _seed, app  # noqa: E402,F401

#: the names in styles.py that set_accent() rebinds: never imported by value
ACCENT_NAMES = ("BLUE", "BLUE_LIGHT", "BLUE_HOVER", "BLUE_DARK", "D_BLUE_LIGHT", "ON_ACCENT",
                "TODAY_BG", "TODAY_TEXT", "SELECTED_BG")


def test_no_module_copies_the_accent_at_import():
    root = pathlib.Path(__file__).resolve().parents[2] / "assistant"
    imp = re.compile(r"from assistant\.calendar_ui\.styles import (\([^)]*\)|[^\n]*)")
    bad = []
    for p in root.rglob("*.py"):
        for m in imp.finditer(p.read_text()):
            names = {n.strip() for n in m.group(1).strip("()").replace("\n", " ").split(",")}
            bad += [f"{p.relative_to(root)}: {n}" for n in names & set(ACCENT_NAMES)]
    assert not bad, "read these as _styles.NAME when drawing: " + ", ".join(bad)


def test_a_new_accent_leaves_no_surface_in_the_old_one(app, monkeypatch, tmp_path):  # noqa: F811
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QWidget

    from assistant import users
    from assistant.calendar_ui import styles
    from assistant.calendar_ui.window import CalendarWindow
    from assistant.config import load_config
    monkeypatch.setenv("MACALENDAR_USERS", str(tmp_path / "users.json"))
    monkeypatch.setenv("MACALENDAR_SESSIONS", str(tmp_path / "sessions.json"))
    monkeypatch.setenv("MACALENDAR_SESSION_FILE", str(tmp_path / "session.json"))
    _seed()
    users.set_process_default(None)

    class _Pipeline:
        current_view = "month"

        def __getattr__(self, name):
            return lambda *a, **k: None
    was = styles.get_accent()
    old = {v.lower().replace(" ", "") for k, v in styles.accent_tokens(was).items() if k != "on_accent"}
    w = CalendarWindow(config=load_config().model_copy(deep=True))
    w._pipeline = _Pipeline()
    w.resize(1400, 900)
    w.show()
    new = "#12a4b7" if was.lower() != "#12a4b7" else "#8b5cf6"
    try:
        w._config.ui.accent_color = new                   # what Settings' Save does
        styles.set_accent(new)
        w._apply_ui_config()
        w._apply_theme(w._dark)
        left: dict[str, set] = {}
        for mode in list(w._CALENDAR_MODES) + list(getattr(w, "_panels", {}).keys()):
            w._set_view(mode)
            for _ in range(3):
                app.processEvents()
                app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)   # a rebuilt view's old rows
            for x in [w, *w.findChildren(QWidget)]:
                ss = (x.styleSheet() or "").lower().replace(" ", "")
                hit = {v for v in old if v in ss}
                if hit and x.isVisible():
                    chain, y = [], x
                    while y is not None and len(chain) < 5:
                        chain.append(type(y).__name__)
                        y = y.parent()
                    left.setdefault(f"{mode}: {'<'.join(chain)}", set()).update(hit)
        assert not left, left
    finally:
        styles.set_accent(was)
        w.close()
