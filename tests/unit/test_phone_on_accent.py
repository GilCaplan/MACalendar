"""On the phone, text on the accent reads (Gil, 2026-12-08, pick N5a): the
stock filled button and the chips drew white on any accent, about 1.9:1 on
the default amber or teal. The phone now uses the computer's rule, same
cutoff, so both draw the same label on the same accent."""
from __future__ import annotations

import pathlib
import re

from assistant.calendar_ui import styles

APP = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS"


def _swift() -> dict[str, str]:
    return {str(p.relative_to(APP)): p.read_text() for p in APP.rglob("*.swift")}


def test_the_phone_uses_the_computers_cutoff_and_ink():
    theme = (APP / "Theme.swift").read_text()
    assert "lum > 0.42 ?" in theme and "0x15 / 255, green: 0x10 / 255, blue: 0x0A / 255" in theme
    assert styles.on_color("#000000") == "#ffffff" and styles.on_color("#F5A524") == "#15100a"
    assert "0.42" in (pathlib.Path(styles.__file__).read_text())


def test_every_filled_accent_button_reads():
    """Only a button filled with another colour (green or red, orange; a running timer's
    red Stop) keeps the stock style."""
    for name, src in _swift().items():
        lines = src.split("\n")
        for i, line in enumerate(lines):
            if ".buttonStyle(.borderedProminent)" in line and "Theme.swift" not in name:
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                assert re.search(r"\.tint\((right \? \.green : \.red|\.orange|\.red)\)", nxt), f"{name}:{i + 1}"


def test_chips_on_the_accent_use_the_readable_ink():
    for name, src in _swift().items():
        assert "on ? .white : .primary" not in src, name
        assert "g == group ? .white" not in src, name


def test_the_modifier_draws_the_stock_style_and_never_calls_itself():
    """#282's sweep replaced the stock style inside AccentProminent too, so its
    body called itself and the app died at launch (the simulator check caught it)."""
    theme = (APP / "Theme.swift").read_text()
    body = theme[theme.index("struct AccentProminent"):theme.index("extension View")]
    assert "content.buttonStyle(.borderedProminent)" in body and ".accentProminent()" not in body
