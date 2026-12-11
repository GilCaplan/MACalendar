"""One copy of each app per computer (Gil, 2026-12-11), with real processes:
the thing being tested is what a SECOND process does."""
from __future__ import annotations

import os
import pathlib
import signal
import subprocess
import sys
import time
import uuid

import pytest

pytest.importorskip("PyQt6.QtNetwork")
from assistant import single_instance  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]

FIRST = """
import sys
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
from assistant import single_instance as si
app = QApplication([])
inst = si.claim(sys.argv[1], ask=sys.argv[2])
if inst is None:
    print("second", flush=True); sys.exit(0)
inst.on_message(lambda m: print("got", m["do"], m.get("ask"), m.get("token"), flush=True))
print("first", flush=True)
QTimer.singleShot(60000, app.quit)
app.exec()
"""


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def name():
    return f"macalendar-test-{uuid.uuid4().hex[:10]}"       # never a real app's


@pytest.fixture
def start(name):
    procs = []

    def go(ask: str = "", **env):
        p = subprocess.Popen([sys.executable, "-c", FIRST, name, ask], cwd=ROOT, text=True,
                             stdout=subprocess.PIPE, env={**os.environ, **env})
        procs.append(p)
        return p
    yield go
    for p in procs:
        p.kill()
        p.wait()


def test_a_second_copy_hands_over_its_request_and_leaves(start):
    first = start()
    assert first.stdout.readline() == "first\n"
    second = start("what is a bracha", XDG_ACTIVATION_TOKEN="tok")
    assert second.stdout.readline() == "second\n"
    assert second.wait(10) == 0
    assert first.stdout.readline() == "got show what is a bracha tok\n"
    assert first.poll() is None


def test_copies_opened_at_the_same_moment_leave_one(start):
    said = [p.stdout.readline() for p in [start() for _ in range(5)]]
    assert sorted(said) == ["first\n"] + ["second\n"] * 4


@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="POSIX")
def test_a_killed_copy_does_not_block_the_next(start):
    first = start()
    assert first.stdout.readline() == "first\n"
    first.kill()
    first.wait()
    assert start().stdout.readline() == "first\n"


def test_released_it_can_be_opened_again_at_once(qapp, name):
    one = single_instance.claim(name)
    one.release()
    t = time.monotonic()
    two = single_instance.claim(name)
    assert two is not None and time.monotonic() - t < 2
    two.release()


def test_a_copy_from_before_the_lock_still_counts(qapp, name):
    from PyQt6.QtNetwork import QLocalServer
    old = QLocalServer()
    assert old.listen(name)
    assert single_instance.claim(name) is None
    old.close()


def test_plain_words_and_json_are_both_messages():
    assert single_instance._parse(b"show") == {"do": "show"}
    assert single_instance._parse(b"quit /a b") == {"do": "quit /a b"}
    assert single_instance._parse(b'{"do": "show", "ask": "x"}')["ask"] == "x"


def test_bring_forward_unminimises_and_keeps_maximised(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QWidget
    w = QWidget()
    w.setWindowState(Qt.WindowState.WindowMinimized | Qt.WindowState.WindowMaximized)
    single_instance.bring_forward(w)
    assert w.isVisible() and not w.isMinimized() and w.isMaximized()
    w.close()
    single_instance.bring_forward(None)


def test_the_installer_and_the_server_agree_on_the_name():
    src = (ROOT / "install/install.py").read_text(encoding="utf-8")
    assert f'INSTANCE = "{single_instance.SERVER}"' in src


def test_every_app_claims_its_place():
    for path, const in (("assistant/main.py", "CALENDAR"), ("assistant/thinking_hud.py", "HUD"),
                        ("assistant/jude/app.py", "JUDE")):
        assert f"claim(single_instance.{const}" in (ROOT / path).read_text(encoding="utf-8"), path
    assert "claim(INSTANCE" in (ROOT / "assistant/host/tray.py").read_text(encoding="utf-8")


CALENDAR_APP = """
import sys, types
# pynput will not even import without a display (CI has none)
sys.modules["assistant.hotkey"] = types.SimpleNamespace(
    HotkeyListener=lambda *a, **k: types.SimpleNamespace(start=lambda: None))
import assistant.main as m
from assistant import magic_words, single_instance as si
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QWidget
import assistant.audio.probe as probe, assistant.calendar_ui.users_dialogs as ud
si.CALENDAR = sys.argv[1]
class Window(QWidget):
    def __init__(self, *a, **k):
        super().__init__()
        QTimer.singleShot(0, self.down)
        t = self.t = QTimer(self); t.timeout.connect(self.look); t.start(20)
        self.was = False
    def down(self):
        self.showMinimized(); self.was = True; print("up", flush=True)
    def look(self):
        if self.was and not self.isMinimized():
            print("forward", flush=True); self.t.stop(); self.close()
m.CalendarWindow = Window
m.load_config = lambda p: types.SimpleNamespace(hotkey=types.SimpleNamespace(modifiers=[], key="x"))
m.Pipeline = lambda *a: types.SimpleNamespace(health_check=dict, trigger=None)
probe.probe_audio = lambda: types.SimpleNamespace(warnings=[])
ud.sign_in = lambda: "x"
magic_words.start = magic_words.stop = magic_words.festival_tick = lambda: None
m.main()
"""


def test_the_calendar_comes_forward_when_opened_again(name):
    """The real `main()`, its window and microphone stood in for."""
    p = subprocess.Popen([sys.executable, "-c", CALENDAR_APP, name], cwd=ROOT, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        said = []
        while (line := p.stdout.readline()) and line != "up\n":
            said.append(line)
        assert line == "up\n", "".join(said)
        assert single_instance._tell(name, b'{"do": "show"}')
        rest, _ = p.communicate(timeout=20)
        assert "forward" in rest and p.returncode == 0, rest
    finally:
        p.kill()
        p.wait()


HUD_APP = """
import sys
from assistant import single_instance as si, thinking_hud as t
si.HUD = sys.argv[1]
from PyQt6.QtWidgets import QApplication
t.ThinkingHUD.reopen = lambda self: print("reopen", flush=True)
t.ThinkingHUD._on_panel_closed = lambda self: (print("hide", flush=True), QApplication.quit())
print("starting", flush=True)
sys.exit(t.main([]))
"""


def test_the_card_still_takes_show_and_hide_from_the_server_menu(name):
    p = subprocess.Popen([sys.executable, "-c", HUD_APP, name], cwd=ROOT, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for word in (b'{"do": "show"}', b"show", b"hide"):
            deadline = time.monotonic() + 20
            while not single_instance._tell(name, word):
                assert time.monotonic() < deadline, "the card never listened"
                time.sleep(0.1)
        out, _ = p.communicate(timeout=20)
        assert out.split() == ["starting", "reopen", "reopen", "hide"]
    finally:
        p.kill()
        p.wait()


def test_a_question_sent_to_a_busy_jude_waits_in_the_box():
    from types import SimpleNamespace

    from assistant.jude.ui.window import JudeWindow
    for busy, ready, want in ((False, True, "asked"), (True, True, "held"), (False, False, "held")):
        got = []
        me = SimpleNamespace(_busy=busy, _ready=ready, ask=lambda q, got=got: got.append("asked"),
                             _composer=SimpleNamespace(set_text=lambda q, got=got: got.append("held")))
        JudeWindow.ask_or_hold(me, "why")
        JudeWindow.ask_or_hold(me, "  ")
        assert got == [want]
