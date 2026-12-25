"""Settings ▸ GPU, driven the way a person does — clicks and keys on the real
controls — against a fake API holding invented devices (two cards, an
integrated GPU, a processor), so no real device, ollama or server is touched."""
from __future__ import annotations

import copy
import os

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

CARDS = [
    {"id": "GPU-aaaa", "kind": "nvidia", "index": 0, "name": "Card A", "integrated": False,
     "backend": "cuda", "usable": True, "total_mib": 16000, "free_mib": 15000,
     "temp_c": 40, "power_w": 20, "util": 3, "on": True},
    {"id": "GPU-bbbb", "kind": "nvidia", "index": 1, "name": "Card B", "integrated": False,
     "backend": "cuda", "usable": True, "total_mib": 8000, "free_mib": 3000,
     "temp_c": 35, "power_w": 10, "util": 0, "on": True},
    {"id": "amd-0000:0a:00.0", "kind": "amd", "index": 0, "name": "AMD iGPU", "integrated": True,
     "backend": "vulkan", "usable": True, "total_mib": 30000, "free_mib": 20000, "on": True},
]
CPU = {"id": "cpu", "kind": "cpu", "name": "Test CPU", "cores": 16, "total_mib": 64000,
       "free_mib": 40000, "util": 12}
MODES = [{"id": k, "text": t} for k, t in (("ollama", "Ollama decides"), ("cpu", "Off the GPUs"),
                                           ("auto", "Automatic"), ("manual", "I choose"))]


class FakeHub:
    def __init__(self, cards=CARDS):
        self.sent: list[dict] = []
        self.state = {"kind": "gpu" if cards else "none", "cards": copy.deepcopy(cards),
                      "cpu": dict(CPU), "mode": "ollama", "modes": MODES, "split": True,
                      "models": [{"name": "small", "size_mib": 2048, "need_mib": 3400,
                                  "choice": "auto", "where": "ollama", "why": "Ollama decides",
                                  "loaded": [], "cannot": {"GPU-bbbb": "needs 3.3 GB, 2.9 GB free"}}]}

    def __call__(self, method, path, body=None):
        if method == "PUT":
            self.sent.append(body)
            if "mode" in body:
                self.state["mode"] = body["mode"]
            for m, c in (body.get("models") or {}).items():
                next(x for x in self.state["models"] if x["name"] == m)["choice"] = c
            if "off" in body:
                for c in self.state["cards"]:
                    c["on"] = c["id"] not in body["off"]
        return copy.deepcopy(self.state)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make(qapp, hub):
    from assistant.calendar_ui.gpu_panel import GpuPanel
    p = GpuPanel(api=hub)
    p.resize(800, 700)
    p.show()
    QTest.qWaitForWindowExposed(p)
    return p


def pick(combo, value, tries=10):
    """Arrow to an entry the way a person does. Bounded: a refused change
    snaps the list back, and an unbounded loop would hang the suite."""
    combo.setFocus()
    target = combo.findData(value)
    assert target >= 0, value
    for _ in range(tries):
        if combo.currentIndex() == target:
            return
        QTest.keyClick(combo, Qt.Key.Key_Down if combo.currentIndex() < target else Qt.Key.Key_Up)


def test_every_device_has_a_tile_with_what_it_has_free(qapp):
    p = make(qapp, FakeHub())
    assert "3 graphics processors" in p.summary.text()
    names = [t.device["name"] for t in p.tiles]
    assert names == ["Card A", "Card B", "AMD iGPU", "Test CPU"]
    card_b, igpu, cpu = p.tiles[1], p.tiles[2], p.tiles[3]
    assert card_b.stats.text().startswith("2.9 GB free of 7.8 GB")
    assert card_b.bar.value() == 5000 and card_b.bar.maximum() == 8000
    assert "integrated" in igpu.findChildren(type(p.summary))[1].text()
    assert cpu.use is None and "16 threads" in cpu.stats.text()     # always available
    assert p.mode.currentData() == "ollama"
    assert not p.table.cellWidget(0, 2).isEnabled()                  # choices only in "I choose"
    p.close()


def test_a_device_without_room_is_greyed_out_and_cannot_be_picked(qapp):
    hub = FakeHub()
    p = make(qapp, hub)
    pick(p.mode, "manual")
    assert hub.sent[-1] == {"mode": "manual"}
    box = p.table.cellWidget(0, 2)
    b = box.findData("GPU-bbbb")
    assert not box.model().item(b).isEnabled()
    assert box.itemText(b).endswith("won't fit") and "2.9 GB free" in box.model().item(b).toolTip()
    # arrowing down from Card A skips Card B and lands on the integrated GPU
    pick(box, "GPU-aaaa")
    box = p.table.cellWidget(0, 2)
    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_Down)
    box = p.table.cellWidget(0, 2)
    assert box.currentData() == "amd-0000:0a:00.0"
    assert all(s != {"models": {"small": "GPU-bbbb"}} for s in hub.sent)
    p.close()


def test_choosing_the_integrated_gpu_for_a_model_saves_it(qapp):
    hub = FakeHub()
    p = make(qapp, hub)
    pick(p.mode, "manual")
    pick(p.table.cellWidget(0, 2), "amd-0000:0a:00.0")
    assert hub.sent[-1] == {"models": {"small": "amd-0000:0a:00.0"}}
    assert p.table.cellWidget(0, 2).currentData() == "amd-0000:0a:00.0"
    p.close()


def test_unticking_a_device_keeps_models_off_it(qapp):
    hub = FakeHub()
    p = make(qapp, hub)
    cb = p.tiles[2].use
    # on the tick box itself: a click past the label's end is not on it
    QTest.mouseClick(cb, Qt.MouseButton.LeftButton, pos=QPoint(8, cb.height() // 2))
    assert hub.sent[-1] == {"off": ["amd-0000:0a:00.0"]}
    assert not p.tiles[2].use.isChecked() and p.tiles[0].use.isChecked()
    p.close()


def test_a_refused_change_keeps_the_page_and_says_why(qapp):
    hub = FakeHub()
    p = make(qapp, hub)
    p._ask.api = lambda m, path, body=None: (
        {"error": "small won't fit there"} if m == "PUT" else copy.deepcopy(hub.state))
    p.mode.setFocus()
    QTest.keyClick(p.mode, Qt.Key.Key_Down)                 # to "Off the GPUs": refused
    assert p.error.isVisible() and "won't fit" in p.error.text()
    assert p.mode.currentData() == "ollama"                 # the page still says what is true
    assert len(p.tiles) == 4
    p.close()


def test_a_computer_without_a_gpu_still_shows_its_processor(qapp):
    p = make(qapp, FakeHub(cards=[]))
    assert "No graphics card is answering" in p.summary.text()
    assert [t.device["id"] for t in p.tiles] == ["cpu"]
    assert p.card_checks == []
    p.close()


def test_ticking_a_card_does_not_switch_off_a_device_that_cannot_be_used(qapp):
    """A device the installed ollama can't drive is drawn unticked and greyed
    out; clicking another card's box used to send it as switched off too."""
    cards = copy.deepcopy(CARDS)
    cards[2].update(usable=False, why="no Vulkan driver for AMD is installed")
    hub = FakeHub(cards)
    p = make(qapp, hub)
    assert not p.tiles[2].use.isEnabled() and not p.tiles[2].use.isChecked()
    cb = p.tiles[0].use
    QTest.mouseClick(cb, Qt.MouseButton.LeftButton, pos=QPoint(8, cb.height() // 2))
    assert hub.sent[-1] == {"off": ["GPU-aaaa"]}
    p.close()


def test_no_models_is_explained(qapp):
    """With Ollama off the table was empty and said nothing."""
    from assistant.calendar_ui.gpu_panel import GpuPanel
    p = GpuPanel(api=lambda *_a: {})
    p.show_state({"mode": "auto", "modes": [], "cards": [], "models": [], "server": {"up": False}})
    assert "Ollama isn't running" in p.none.text() and not p.none.isHidden()
