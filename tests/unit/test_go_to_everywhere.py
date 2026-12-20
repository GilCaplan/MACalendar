"""The result card's "go to" buttons, on every surface (T23, Gil 2026-12-20:
"a redirect button for each event made so that user can go there").

The Mac card has had them since 2026-12-13. Two gaps remained, both checked here:
- the phone ignored the engine's `go_to`, and every command in the real trace
  came from the phone, so the buttons were never seen;
- on the Linux PC a "go to" with the calendar closed only logged a line.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.unit._ios_sources import IOS_ROOT, ios_source

ROOT = Path(__file__).resolve().parents[2]


# -- the PC: a closed calendar is started ------------------------------------

@pytest.fixture
def hud(monkeypatch):
    pytest.importorskip("PyQt6.QtWidgets")
    from assistant import thinking_hud
    started = []

    class _Popen:
        def __init__(self, cmd, **kw):
            started.append((cmd, kw))

    monkeypatch.setattr("subprocess.Popen", _Popen)
    return thinking_hud.ThinkingHUD, started


def test_on_linux_the_card_starts_the_calendar_window_itself(hud, monkeypatch):
    cls, started = hud
    monkeypatch.setattr("platform.system", lambda: "Linux")
    assert cls._start_calendar() is True
    (cmd, kw), = started
    assert cmd == [sys.executable, "-m", "assistant.main"]
    assert Path(kw["cwd"]) == ROOT                     # the checkout, as the menu entry runs it
    assert kw["start_new_session"] is True             # closing the card leaves it open


def test_on_a_mac_it_still_opens_the_launcher_app(hud, monkeypatch):
    cls, started = hud
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    assert cls._start_calendar() is True
    assert started[0][0] == ["open", "-b", "com.macalendar.app.launcher"]


def test_the_go_to_handler_uses_it():
    body = (ROOT / "assistant" / "thinking_hud.py").read_text().split("def _on_open_item(", 1)[1]
    body = body.split("\n    def ", 1)[0]
    assert "self._start_calendar()" in body
    assert "start it to see" not in body               # the old log-only branch is gone


# -- the phone: decodes go_to and draws a button per row ---------------------

def _engine_go_to_keys() -> set[str]:
    src = (ROOT / "assistant" / "engine" / "__init__.py").read_text()
    block = src.split("def _go_to_rows(", 1)[1].split("out.append({", 1)[1].split("})", 1)[0]
    return set(re.findall(r'"(\w+)":', block))


def test_the_phone_decodes_every_field_the_engine_sends():
    models = ios_source("Models.swift")
    assert 'case goTo = "go_to"' in models
    row = models.split("struct GoToRow", 1)[1].split("\n    }\n", 1)[0]
    swift_keys = set(re.findall(r"case ([\w, ]+)\n", row)[0].replace(" ", "").split(","))
    swift_keys |= set(re.findall(r'= "(\w+)"', row))
    assert _engine_go_to_keys() <= swift_keys | {"startTime"}
    assert "start_time" in swift_keys


def test_the_phone_shows_as_many_buttons_as_the_mac_before_more():
    mac = (ROOT / "assistant" / "calendar_ui" / "thinking_panel.py").read_text()
    mac_n = int(re.search(r"GO_VISIBLE = (\d+)", mac).group(1))
    phone_n = int(re.search(r"static let visible = (\d+)", ios_source("GoTo.swift")).group(1))
    assert phone_n == mac_n


def test_the_result_card_draws_them_and_each_opens_its_row():
    card = ios_source("ThinkingView.swift")
    result = card.split("private func resultCard(", 1)[1]
    assert "if let rows = r.goTo, !rows.isEmpty" in result
    open_row = card.split("private func openRow(", 1)[1].split("\n    }\n", 1)[0]
    assert "dismiss()" in open_row
    assert "TaskFocus.shared.todoId = row.id" in open_row      # a to-do: Tasks, scrolled to it
    assert "CalendarNavigator.shared.show(d)" in open_row      # an event: its day


_ROWS = [
    ("event", "Dentist", "2026-12-15", True),
    ("todo", "call the plumber", "", True),
    ("event", "Call the plumber about the kitchen sink leak", "2026-12-15", False),
    ("todo", "call the plumber", "2026-12-16", False),
    ("event", "", "2026-01-05", False),
    ("event", "No date", "", False),
]

_DRIVER = r"""
import Foundation
@main struct Drive {
    static func main() {
        let rows = try! JSONSerialization.jsonObject(with: CommandLine.arguments[1].data(using: .utf8)!) as! [[Any]]
        let out = rows.map { r in
            GoTo.label(kind: r[0] as! String, title: r[1] as! String, date: r[2] as! String, only: r[3] as! Bool)
        }
        print(String(data: try! JSONSerialization.data(withJSONObject: out), encoding: .utf8)!)
    }
}
"""


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"),
                    reason="needs the Swift compiler (the Mac; CI's Linux runner has none)")
def test_the_phone_says_the_same_words_as_the_mac(tmp_path):
    pytest.importorskip("PyQt6.QtWidgets")
    from assistant.calendar_ui.thinking_panel import _ResultCard
    want = [_ResultCard._go_label({"kind": k, "title": t, "date": d}, only) for k, t, d, only in _ROWS]
    driver = tmp_path / "drive.swift"
    driver.write_text(_DRIVER)
    exe = tmp_path / "drive"
    subprocess.run(["swiftc", "-parse-as-library", str(driver), str(next(IOS_ROOT.rglob("GoTo.swift"))),
                    "-o", str(exe)], check=True, capture_output=True)
    got = json.loads(subprocess.run([str(exe), json.dumps(_ROWS)], capture_output=True,
                                    text=True, check=True).stdout)
    assert got == want
