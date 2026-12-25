"""What waits on the phone to be sent survives a file that does not read (data review #11).

It was read as "nothing waiting", and the next save wrote over the only copy.
(MACalendar-iOS: LocalStore.)
"""
import shutil
import subprocess
import sys

import pytest

from tests.unit._ios_sources import ios_source

MAIN = """
import Foundation
struct Change: Codable { let id: Int; let path: String }
enum Store {
%s
}
let f = URL(fileURLWithPath: CommandLine.arguments[1])
var unread = 0
func look(_ text: String?) {
    if let text { try! Data(text.utf8).write(to: f) }
    let got: [Change] = Store.kept(f, unread: &unread)
    let aside = try! FileManager.default.contentsOfDirectory(atPath: f.deletingLastPathComponent().path).filter { $0.contains("unread-") }
    print(got.map(\\.id), unread, aside.count)
}
look(nil)
look("[{\\"id\\": 1, \\"path\\": \\"/todos\\"}]")
look("[{\\"id\\": 1, \\"path\\": \\"/todos\\"}, {\\"id\\": \\"x\\"}, {\\"id\\": 3, \\"path\\": \\"/events\\"}]")
"""


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("swiftc"), reason="needs the Swift compiler")
def test_a_row_that_does_not_read_costs_only_itself_and_the_file_is_kept(tmp_path):
    src = ios_source("LocalStore.swift")
    part = src[src.index("    private struct Row<T: Decodable>"):src.index("    private var cacheFlush")]
    f = tmp_path / "main.swift"
    f.write_text(MAIN % part)
    built = subprocess.run(["swiftc", str(f), "-o", str(tmp_path / "t")], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    (tmp_path / "phone").mkdir()
    waiting = tmp_path / "phone" / "mc_pending.json"
    out = subprocess.run([str(tmp_path / "t"), str(waiting)], check=True, capture_output=True, text=True).stdout.splitlines()
    assert out == ["[] 0 0", "[1] 0 0", "[1, 3] 1 1"]
    for p in waiting.parent.iterdir():
        p.unlink()
    waiting.write_text('[{"id": 1, "pa')
    out = subprocess.run([str(tmp_path / "t"), str(waiting)], check=True, capture_output=True, text=True).stdout.splitlines()
    assert out[0] == "[] 1 1"


def test_both_lists_are_read_that_way_and_written_whole():
    src = ios_source("LocalStore.swift")
    assert 'pending  = Self.kept(url("mc_pending.json")' in src and "pendingVoice = Self.kept(voiceURL" in src
    assert "data.write(to: voiceURL, options: .atomic)" in src
