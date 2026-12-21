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
