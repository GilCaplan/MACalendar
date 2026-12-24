"""An event said a moment ago can be edited on the page that is already open.

Gil, 2026-12-24: "the engine made an event but it doesn't let me edit". The phone
draws its own copy at once as event -1; the hub's row replaced it while the page was
open, and Save asked the hub for event -1: 404, shown as "it may be read-only". (MACalendar-iOS: LocalStore, APIClient.)
"""
import re
import shutil
import subprocess
import sys

import pytest

from tests.unit._ios_sources import ios_source


def _cut(src: str, head: str) -> str:
    """One method, from its first line to its closing brace."""
    at = src.index(head)
    return src[at:src.index("\n    }\n", at) + 7]


MAIN = """
struct VoiceResponse { struct CommittedRow { let kind: String; let id: Int; let action: String? } }
struct LiveBooking { var events: [Int]; var todos: [Int] }
final class LocalStore {
    static let occurrenceStride = 1000
    var live: [String: LiveBooking] = [:]
    func removeEvent(_ id: Int) {}
    func removeTodo(_ id: Int) {}
%s
}
typealias Row = VoiceResponse.CommittedRow
let s = LocalStore()
s.live = ["one": .init(events: [-1], todos: []), "two": .init(events: [-2, -3], todos: [-4]), "odd": .init(events: [-5, -6], todos: [])]
print(s.isLive(-1), s.canonicalID(-1))
s.dropLive("one", made: [Row(kind: "event", id: 40, action: "create_event"), Row(kind: "event", id: 41, action: "create_event")])
print(s.isLive(-1), s.canonicalID(-1), s.canonicalID(-1002), s.canonicalID(7))
s.dropLive("two", made: [Row(kind: "todo", id: 9, action: "create_todo"), Row(kind: "event", id: 50, action: "create_event"),
                         Row(kind: "event", id: 8, action: "update_event"), Row(kind: "event", id: 51, action: "create_event")])
print(s.canonicalID(-2), s.canonicalID(-3), s.canonicalID(-4))
s.dropLive("odd", made: [Row(kind: "event", id: 60, action: "create_event")])
print(s.canonicalID(-5), s.canonicalID(-6))
print(LocalStore.replacingSegment(of: "/events/-1/link?x=-1", -1, with: 40)!)
"""


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs the Swift compiler")
def test_a_placeholder_becomes_the_hubs_row(tmp_path):
    src = ios_source("LocalStore.swift")
    parts = "\n".join(["    var became: [Int: Int] = [:]", *(_cut(src, head) for head in (
        "    func canonicalID(_ id: Int) -> Int {", "    func isLive(_ id: Int) -> Bool {",
        "    func dropLive(_ key: String, made: [VoiceResponse.CommittedRow] = []) {",
        "    static func replacingSegment(of path: String, _ id: Int, with new: Int) -> String? {"))])
    f = tmp_path / "main.swift"
    f.write_text("import Foundation\n" + MAIN % parts)
    built = subprocess.run(["swiftc", str(f), "-o", str(tmp_path / "t")], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    out = subprocess.run([str(tmp_path / "t")], check=True, capture_output=True, text=True).stdout.splitlines()
    assert out == ["true -1", "false 40 40 7", "50 51 9", "-5 -6", "/events/40/link?x=-1"]


def test_every_request_asks_for_the_hubs_number_and_the_answer_brings_it():
    api = ios_source("APIClient.swift")
    request = api[api.index("func request(_ path: String"):]
    assert re.search(r"let path = await hubPath\(path\)", request[:600])
    assert "dropLive(key, made: r.committed ?? [])" in ios_source("VoiceButton.swift")
