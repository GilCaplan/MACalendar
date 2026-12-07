"""Task circle size (Gil, 2026-12-06: "circles on to-do tasks are now too
big, make that configurable, under settings in that tab, zoom out/down similar
to daily reading"): a slider in Tasks ▸ Settings that redraws every circle
live, kept per device (QSettings here, scratched by conftest; AppStorage on
the phone)."""
from __future__ import annotations

import json
import os
import pathlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QSlider, QToolButton  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_tasks_settings_hold_the_slider():
    tab = json.loads((ROOT / "assistant/playground/builtin/tasks.json").read_text())
    ids = [b.get("id") for b in tab["blocks"]]
    assert ids.index("tick_size") == ids.index("settings_head") + 1
    from assistant.playground.spec import BLOCK_TYPES
    assert "tick_size" in BLOCK_TYPES                     # the built-in tabs' own tests validate the file


def test_the_slider_redraws_every_circle_and_is_kept(qapp, fresh_calendar):
    from PyQt6.QtCore import QSettings

    from assistant.api.server import create_app
    from assistant.calendar_ui.playground import blocks
    from assistant.calendar_ui.playground.panel import TabPanel
    from assistant.playground.client import TabClient
    assert "macalendar-tests-" in QSettings("MACalendar", "tasks").fileName()   # never the real file
    QSettings("MACalendar", "tasks").remove("tick_scale")
    api = create_app().test_client()

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    for t in ("Buy shoes", "Call grandma"):
        api.post("/todos", json={"title": t, "list_name": "today", "source": "test"})
    p = TabPanel("tasks", "Tasks", TabClient(transport=go), sync=True)
    p.resize(800, 900)
    p.show()
    p.reload()
    qapp.processEvents()

    def ticks():
        return [b for b in p.findChildren(QToolButton) if b.property("tick_base")]
    assert ticks() and {b.width() for b in ticks()} == {round(26 * blocks.TICK_DEFAULT)}
    slider = p.findChild(QSlider, "pg_tick_size")
    slider.setValue(140)
    assert {b.width() for b in ticks()} == {round(26 * 1.4)}              # live, every row
    assert float(QSettings("MACalendar", "tasks").value("tick_scale")) == 1.4
    slider.setValue(35)                                                 # the smallest is a lot smaller
    assert {b.width() for b in ticks()} == {round(26 * 0.35)}
    p.reload()                                                          # a redraw keeps the size
    qapp.processEvents()
    assert {b.width() for b in ticks()} == {round(26 * 0.35)}
    QSettings("MACalendar", "tasks").remove("tick_scale")


def test_the_phone_scales_its_ticks_too():
    src = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert '"tick_size": { AnyView(PlayTickSize(ctx: $0)) }' in src
    assert src.count(".modifier(TickSized(base:") == 3 and '@AppStorage("taskTickScale")' in src


def test_the_phone_ticks_are_centred_one_size_and_go_small():
    """Gil, 2026-12-07: "the smallest number, the size should be a lot smaller ...
    have it centered, not move to the top"."""
    src = (ROOT / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert src.count(".modifier(TickSized(base: 20))") == 3            # one size on every task row
    assert "static let range: ClosedRange<Double> = 0.35...1.4" in src
    row = src[src.index("private func compactRow"):]
    row = row[:row.index("VStack(alignment: .leading")]
    assert "HStack(alignment: .center" in row and "alignment: .top" not in row
    from assistant.calendar_ui.playground import blocks
    assert blocks.TICK_MIN == 0.35
