"""The lock-screen card's first page is always the person's own calendar (Gil,
2026-12-21: "we should still have my normal calendar objects showing"). Once the
day's last event ended, only the shared page was left. Invented events."""
from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from tests.unit._ios_sources import ios_source


def _cut(src: str, head: str) -> str:
    """One top-level declaration, from its first line to its closing brace."""
    at = src.index(head)
    return src[at:src.index("\n}\n", at) + 3]


def test_the_next_event_travels_with_the_card_and_is_drawn_when_the_day_is_over():
    made, drawn = ios_source("LiveActivityManager.swift"), ios_source("UpNextLiveActivity.swift")
    assert "comingUp: after.map" in made and "a.comingUp == b.comingUp" in made
    over = drawn[drawn.index("} else if state.window.isEmpty {"):]
    over = over[:over.index("} else {")]
    assert "Nothing more today" in over and "state.comingUp" in over


def test_an_imported_all_day_event_says_all_day():
    made = ios_source("LiveActivityManager.swift")
    assert "FeedChips.isAllDay(e) ? \"All day\"" in made
    assert made.count("timeLabel: Self.timeLabel(e)") == 1 and "day + Self.timeLabel(e)" in made
    assert "timeLabel: LiveActivityManager.timeLabel(e)" in ios_source("LocalStore.swift")


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs the Swift compiler")
def test_the_pages_in_order_through_the_end_of_the_day(tmp_path):
    src = ios_source("UpNextActivityAttributes.swift")
    main = """
typealias State = UpNextAttributes.ContentState
let now = Date(timeIntervalSince1970: 1_000_000)
func event(_ id: Int, _ from: Double, _ to: Double) -> State.AgendaItem {
    State.AgendaItem(id: id, title: "E", start: now + from, end: now + to, timeLabel: "", location: "", colorHex: "")
}
var s = State(items: [event(1, -60, 60)], comingUp: event(2, 90_000, 93_600), currentId: 1, staleDate: now + 60,
              shared: [State.SharedLine(id: 3, title: "S", timeLabel: "All day", owner: "", colorHex: "")])
print(s.pageCount, s.onSharedPage, s.window.count)
s = s.rolled(at: s.staleDate)
print(s.pageCount, s.onSharedPage, s.window.count, s.comingUp?.id ?? 0, s.positionLabel)
s.offset = s.steppedOffset
print(s.onSharedPage, s.pageShared.count)
s.offset = s.steppedOffset
print(s.page, s.onSharedPage)
"""
    f = tmp_path / "main.swift"
    f.write_text("import Foundation\nprotocol ActivityAttributes {}\n" + _cut(src, "struct UpNextAttributes: ActivityAttributes {")
                 + _cut(src, "extension UpNextAttributes.ContentState {") + main)
    built = subprocess.run(["swiftc", str(f), "-o", str(tmp_path / "t")], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    out = subprocess.run([str(tmp_path / "t")], check=True, capture_output=True, text=True).stdout.splitlines()
    assert out == ["2 false 1", "2 false 0 2 More", "true 1", "0 false"]
