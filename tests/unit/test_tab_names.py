"""Every tab is MAC and its name, one C when the name starts with C, and the
same on every device (Gil, 2026-12-21). The inside names never change: they are
the settings key, the address and the store."""
import json
import re
from pathlib import Path

import pytest

from assistant.features import registry as features

ROOT = Path(__file__).resolve().parents[2]
SWIFT = ROOT / "MACalendar-iOS" / "MACalendar-iOS"
WORDS = {"ask": "Chatbot"}                      # called something other than its inside name


def tab_name(name: str) -> str:
    word = WORDS.get(name, name.capitalize())
    return "MAC" + (word[1:] if word.startswith("C") else word)


@pytest.mark.parametrize("name", [f.name for f in features.all_features()])
def test_a_tab_is_called_the_same_everywhere(name):
    want = tab_name(name)
    assert features.get(name).label == want
    phone = re.search(rf'Feature\(name: "{name}", label: "([^"]+)"',
                      (SWIFT / "Features" / "FeatureRegistry.swift").read_text())
    assert phone and phone[1] == want
    shipped = ROOT / "assistant" / "playground" / "builtin" / f"{name}.json"
    if shipped.exists():
        assert json.loads(shipped.read_text())["label"] == want


def test_the_two_shapes_of_the_rule():
    assert (tab_name("calendar"), tab_name("timer"), tab_name("ask")) == ("MACalendar", "MACTimer", "MAChatbot")


def test_no_screen_still_says_the_old_name_of_the_chat_tab():
    for p in (SWIFT / "Features" / "Playground" / "PlaygroundChat.swift",
              ROOT / "assistant" / "calendar_ui" / "playground" / "chat_block.py",
              *(ROOT / "assistant" / "features" / "ask").glob("*.py")):
        code = "\n".join(ln for ln in p.read_text().splitlines() if not re.match(r"\s*(#|//|\"\"\")", ln))
        assert not re.search(r"\"[^\"\n]*(\bAsk's|What Ask|Ask may|are Ask,)", code), p.name



def test_one_colour_for_every_tab_and_the_phone_starts_from_the_same():
    """Gil, 2026-12-22: "I want them all to be the same color though" — one
    MAC colour, changed in Settings; both devices start from the same amber."""
    from assistant.features import registry, settings
    from tests.unit._ios_sources import ios_source
    assert f'defaultMacColour = "{settings.DEFAULT_MAC_COLOUR}"' in ios_source("FeatureRegistry.swift")
    assert {m["colour"] for m in (f.manifest() for f in registry.all_features())} == {settings.mac_colour()}


def test_a_colour_picked_in_settings_reaches_every_device(tmp_path, monkeypatch):
    """Changed on the phone (PATCH) or the computer, it is in every manifest both read."""
    cfg = tmp_path / "config.yaml"
    cfg.write_text("# my notes\nfeatures:\n  timer: true\n")
    monkeypatch.setenv("MACALENDAR_CONFIG", str(cfg))
    from assistant.api.server import create_app
    from assistant.features import settings
    api = create_app().test_client()
    assert api.patch("/features", json={"colour": "#ABCDEF"}).get_json()["colour"] == "#abcdef"
    assert {m["colour"] for m in api.get("/features").get_json()} == {"#abcdef"}
    assert "# my notes" in cfg.read_text() and "timer: true" in cfg.read_text()
    assert api.patch("/features", json={"colour": "red; drop"}).status_code == 400
    assert api.patch("/features", json={}).status_code == 400
    assert api.patch("/features", json={"colour": ""}).get_json()["colour"] == settings.DEFAULT_MAC_COLOUR
    assert api.patch("/features/timer", json={"visible": True}).status_code == 200   # the tab switch still works


def test_the_sidebar_draws_mac_in_colour_and_the_rest_plain():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QApplication

    from assistant.calendar_ui.sidebar import NavButton
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held
    b = NavButton("  MACTimer")
    b.colour, b.ink = "#e5484d", "#17171b"
    b.setStyleSheet("QPushButton { background: #ffffff; border: none; font-size: 13px; }")
    b.resize(200, 32)
    img = b.grab().toImage()
    seen = {QColor(img.pixel(x, y)).name() for x in range(img.width()) for y in range(img.height())}
    reds = {c for c in seen if QColor(c).red() > 150 and QColor(c).green() < 120 and QColor(c).blue() < 120}
    darks = {c for c in seen if max(QColor(c).red(), QColor(c).green(), QColor(c).blue()) < 60}
    assert reds and darks and b.text().strip() == "MACTimer"
