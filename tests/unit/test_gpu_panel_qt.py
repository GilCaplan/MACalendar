"""Settings ▸ GPU, driven the way a person does — clicks and keys on the real
controls — against a fake API holding invented cards, so no real card,
ollama or server is touched."""
from __future__ import annotations

import copy
import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

CARDS = [
    {"index": 0, "uuid": "GPU-aaaa", "name": "Card A", "total_mib": 16000, "free_mib": 15000,
     "temp_c": 40, "power_w": 20, "on": True},
    {"index": 1, "uuid": "GPU-bbbb", "name": "Card B", "total_mib": 8000, "free_mib": 7000,
     "temp_c": 35, "power_w": 10, "on": True},
]
MODES = [{"id": k, "text": t} for k, t in (("ollama", "Ollama decides"), ("cpu", "Off the cards"),
                                           ("auto", "Automatic"), ("manual", "I choose"))]


class FakeHub:
    def __init__(self, cards=CARDS, kind="nvidia"):
        self.sent: list[dict] = []
        self.state = {"kind": kind, "cards": copy.deepcopy(cards), "mode": "ollama",
                      "modes": MODES, "models": [
                          {"name": "small", "size_mib": 2048, "need_mib": 3400,
                           "choice": "auto", "where": "ollama", "why": "Ollama decides",
                           "loaded": []}]}

    def __call__(self, method, path, body=None):
        if method == "PUT":
            self.sent.append(body)
            if "mode" in body:
                self.state["mode"] = body["mode"]
            for m, c in (body.get("models") or {}).items():
                next(x for x in self.state["models"] if x["name"] == m)["choice"] = c
            if "off" in body:
                for c in self.state["cards"]:
                    c["on"] = c["uuid"] not in body["off"]
        return copy.deepcopy(self.state)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make(qapp, hub):
    from assistant.calendar_ui.gpu_panel import GpuPanel
    p = GpuPanel(api=hub)
    p.resize(700, 500)
    p.show()
    QTest.qWaitForWindowExposed(p)
    return p


def pick(combo, value):
    combo.setFocus()
    target = combo.findData(value)
    assert target >= 0, value
    while combo.currentIndex() != target:
        QTest.keyClick(combo, Qt.Key.Key_Down if combo.currentIndex() < target else Qt.Key.Key_Up)


def test_it_shows_the_cards_and_starts_leaving_everything_to_ollama(qapp):
    p = make(qapp, FakeHub())
    assert "2 graphics cards" in p.summary.text()
    assert [cb.text().split(" (")[0] for cb in p.card_checks] == ["Card A", "Card B"]
    assert p.mode.currentData() == "ollama"
    assert not p.table.cellWidget(0, 2).isEnabled()       # choices only in "I choose"
    p.close()


def test_choosing_a_card_for_a_model_saves_it(qapp):
    hub = FakeHub()
    p = make(qapp, hub)
    pick(p.mode, "manual")
    assert hub.sent[-1] == {"mode": "manual"}
    box = p.table.cellWidget(0, 2)
    assert box.isEnabled()
    pick(box, "GPU-bbbb")
    assert hub.sent[-1] == {"models": {"small": "GPU-bbbb"}}
    assert p.table.cellWidget(0, 2).currentData() == "GPU-bbbb"
    p.close()


def test_unticking_a_card_keeps_models_off_it(qapp):
    hub = FakeHub()
    p = make(qapp, hub)
    cb = p.card_checks[1]
    from PyQt6.QtCore import QPoint
    # on the tick box itself: the row is wider than its label, and a click
    # past the label's end is not a click on the checkbox
    QTest.mouseClick(cb, Qt.MouseButton.LeftButton, pos=QPoint(8, cb.height() // 2))
    assert hub.sent[-1] == {"off": ["GPU-bbbb"]}
    assert not p.card_checks[1].isChecked() and p.card_checks[0].isChecked()
    p.close()


def test_a_computer_without_cards_says_so_and_offers_no_card(qapp):
    p = make(qapp, FakeHub(cards=[], kind="apple"))
    assert "This Mac" in p.summary.text()
    assert p.card_checks == []
    assert p.table.isColumnHidden(2)
    p.close()
