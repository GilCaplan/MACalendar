"""Pressing the mic during a phone call must not close the iPhone app (T22).

What happened: iOS refuses the audio session while a call holds the mic. The
recorder swallowed that refusal with `try?`, started anyway, and installed its
tap on an input reporting 0 Hz / 0 channels. AVAudioEngine raises an
Objective-C exception there, which Swift cannot catch, so the app closed.

The source checks run on any machine. The decision table in `MicGate.swift`
is compiled and run where `swiftc` exists (the Mac, CI's macOS job).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

import pytest

from tests.unit._ios_sources import IOS_ROOT, ios_source


def _func(src: str, signature: str) -> str:
    """The body of one Swift function, up to the next declaration at its depth."""
    body = src.split(signature, 1)[1]
    return re.split(r"\n    (?:private |static |@discardableResult|func |///)", body, maxsplit=1)[0]


def test_every_tap_is_guarded_by_a_usable_format():
    """installTap at a 0 Hz format is the crash: each tap checks MicGate.usable first."""
    for path in IOS_ROOT.rglob("*.swift"):
        if path.name == "MicGate.swift":
            continue
        src = path.read_text()
        for m in re.finditer(r"\.installTap\(", src):
            before = src[:m.start()]
            fn = before[before.rfind(" func "):]
            assert "MicGate.usable(" in fn, f"{path.name}: installTap without MicGate.usable"


def test_the_session_refusal_is_not_swallowed():
    rec = ios_source("VoiceRecorder.swift")
    start = _func(rec, "func start(resume: Bool = false) -> Bool {")
    assert "try? session.setActive(true" not in start
    assert "try session.setActive(true" in start
    assert "guard sessionOn.ok else" in start
    # and a mic that's busy before anything starts is refused up front
    assert "MicGate.refusal(callActive: Self.callActive()" in start


def test_the_engine_start_failure_ends_the_take():
    tap = _func(ios_source("VoiceRecorder.swift"), "private func tapAndRun(restart: Bool = false) -> Bool {")
    assert "try? engine.start()" not in tap
    assert "try engine.start()" in tap


def test_a_call_arriving_mid_take_stops_instead_of_re_tapping():
    rec = ios_source("VoiceRecorder.swift")
    assert "AVAudioSession.interruptionNotification" in rec
    assert "self.tapAndRun(restart: true)" in rec          # a re-tap knows it's mid-take
    assert "case manual, stopWord, silence, cancelled, interrupted" in rec


def test_both_callers_say_why_instead_of_staying_stuck():
    button = ios_source("VoiceButton.swift")
    assert "recorder.onRefused = { [self] why in" in button
    assert "MicGate.body(for: why)" in button
    jude = ios_source("JudeView.swift")
    assert "recorder.onRefused = { why in dictateError" in jude


_DRIVER = r"""
import Foundation
@main struct Drive {
    static func main() {
        var out: [String: String] = [:]
        for call in [false, true] { for input in [false, true] {
            out["\(call)-\(input)"] = MicGate.refusal(callActive: call, inputAvailable: input) ?? "ok"
        } }
        out["fmt-0-1"] = "\(MicGate.usable(sampleRate: 0, channels: 1))"
        out["fmt-48000-0"] = "\(MicGate.usable(sampleRate: 48000, channels: 0))"
        out["fmt-48000-1"] = "\(MicGate.usable(sampleRate: 48000, channels: 1))"
        let data = try! JSONSerialization.data(withJSONObject: out)
        print(String(data: data, encoding: .utf8)!)
    }
}
"""


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"),
                    reason="needs the Swift compiler (the Mac; CI's Linux runner has none)")
def test_the_gate_decides_as_specified(tmp_path):
    driver = tmp_path / "drive.swift"
    driver.write_text(_DRIVER)
    exe = tmp_path / "drive"
    gate = next(IOS_ROOT.rglob("MicGate.swift"))
    subprocess.run(["swiftc", "-parse-as-library", str(driver), str(gate), "-o", str(exe)],
                   check=True, capture_output=True)
    got = json.loads(subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout)
    assert got == {
        "false-true": "ok",
        "false-false": "The microphone is busy",
        "true-true": "Can't record during a call",
        "true-false": "Can't record during a call",     # the call is the reason to name
        "fmt-0-1": "false", "fmt-48000-0": "false", "fmt-48000-1": "true",
    }
