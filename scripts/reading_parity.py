"""Hold the phone's daily reading (`ReadingDay.swift`) to the hub's
(`assistant/playground/reading.py`): the same reading, on the same day, must
show the same passages under the same heading, or a phone with its books kept
and the hub away would read a different chapter than the hub would.

An invented library (every line shape the real one has: chapter:verse,
passage-only, a Talmud-style amud count, a missing passage on one side) and
a grid of readings x days (turnover hour, start, begin, per_day, then,
numbering, before the start, the last day, past the end, month and year ends).

    python -m scripts.reading_parity --write <dir>     the cases, with the hub's answers
    python -m scripts.reading_parity --check <dir> <phone answers.json>

The phone's side runs on a Mac: swiftc PlaygroundModels.swift ReadingDay.swift
plus the small main this writes (`parity_main.swift`), run on cases.json,
prints its answers as JSON. Nothing real is read: the texts are invented.
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEXTS = {
    # chapter:verse, three chapters
    "Code, Laws A": ("[Code, Laws A {s}:{n}] {w} {s}.{n}", [(1, 3), (2, 2), (3, 4)]),
    # the next work in a row
    "Code, Laws B": ("[Code, Laws B {s}:{n}] {w} B{s}.{n}", [(1, 2), (2, 1)]),
    # numbered by passage alone: each passage its own section
    "Flat Book": ("[Flat Book {s}] {w} flat {s}", [(1, 1), (2, 1), (3, 1), (4, 1)]),
    # a tractate: sections are amudim from 3 (2a)
    "Tractate": ("[Tractate {s}:{n}] {w} amud {s}.{n}", [(3, 2), (4, 1), (5, 2), (6, 1)]),
}
WORDS = {"en": "text", "he": "טקסט"}


def build(root: pathlib.Path) -> dict:
    """The invented library on disk, and the same files as {work|lang: text}."""
    flat = {}
    for lang, word in WORDS.items():
        d = root / lang / "Group" / "Sub"
        d.mkdir(parents=True, exist_ok=True)
        for work, (shape, sections) in TEXTS.items():
            lines = []
            for s, count in sections:
                for n in range(1, count + 1):
                    if lang == "he" and work == "Code, Laws A" and (s, n) == (3, 4):
                        continue                    # one side lacks a passage
                    line = shape.format(s=s, n=n, w=word) if "{n}" in shape else shape.format(s=s, w=word)
                    lines.append(line)
            lines.append("a line that is not a passage")
            text = "\n".join(lines) + "\n"
            (d / f"{work}.md").write_text(text, encoding="utf-8")
            flat[f"{work}|{lang}"] = text
    return flat


BLOCKS = [
    {"work": "Code, Laws A", "start": "2030-01-01"},
    {"work": "Code, Laws A", "start": "2030-01-01", "per_day": 2},
    {"work": "Code, Laws A", "start": "2030-01-01", "then": ["Code, Laws B"]},
    {"work": "Code, Laws A", "start": "2030-01-01", "then": ["Code, Laws B"], "per_day": 2},
    {"work": "Code, Laws A", "start": "2030-01-01", "begin": "2"},
    {"work": "Code, Laws A", "start": "2030-01-01", "begin": "9"},
    {"work": "Code, Laws A", "start": "2030-01-01", "turnover": 0},
    {"work": "Code, Laws A", "start": "2030-01-01", "turnover": 23},
    {"work": "Flat Book", "start": "2030-12-30"},
    {"work": "Tractate", "start": "2030-01-01", "numbering": "daf"},
    {"work": "Tractate", "start": "2030-01-01", "numbering": "daf", "begin": "2b"},
    {"work": "Tractate", "start": "2030-01-01", "numbering": "daf", "begin": "3", "per_day": 2},
    {"work": "Code, Laws B", "start": "2030-02-27", "then": ["Flat Book"]},
    # a plan the reader built (2026-12-05): books in any order, each from a section to a section
    {"work": "x", "start": "2030-01-01", "parts": [{"work": "Code, Laws B", "first": "", "last": ""},
                                                  {"work": "Code, Laws A", "first": "2", "last": "3"}]},
    {"work": "x", "start": "2030-01-01", "parts": [{"work": "Code, Laws A", "first": "3", "last": ""},
                                                  {"work": "Code, Laws A", "first": "", "last": "1"}]},
    {"work": "x", "start": "2030-01-01", "numbering": "daf",
     "parts": [{"work": "Tractate", "first": "2b", "last": "3a"}]},
    {"work": "x", "start": "2030-01-01", "parts": [{"work": "Code, Laws A", "first": "1", "last": "9"}]},
]
NOWS = ["2029-12-31T12:00", "2030-01-01T05:59", "2030-01-01T06:00", "2030-01-01T23:30", "2030-01-02T00:30",
        "2030-01-02T07:00", "2030-01-03T07:00", "2030-01-05T07:00", "2030-01-30T07:00", "2030-02-28T07:00",
        "2030-03-01T07:00", "2030-12-31T07:00", "2031-01-01T05:00", "2031-01-02T07:00"]


def cases() -> tuple[list[dict], dict]:
    from assistant.playground import reading
    from assistant.playground.spec import TabSpec
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "texts"
        flat = build(root)
        out = []
        for extra in BLOCKS:
            raw = {"type": "text_pair", "id": "read", "source": "corpus", "left": "en", "right": "he", **extra}
            b = TabSpec.model_validate({"name": "parity", "label": "Parity", "blocks": [raw]}).blocks[0]
            for now in NOWS:
                got = reading.today(root, b, 0, now=datetime.datetime.fromisoformat(now))
                out.append({"block": raw, "now": now, "expect": got})
    return out, flat


def normal(v):
    """JSON from Swift writes 3 as 3.0; compare numbers as numbers."""
    if isinstance(v, dict):
        return {k: normal(x) for k, x in v.items()}
    if isinstance(v, list):
        return [normal(x) for x in v]
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


MAIN = r'''import Foundation
// PlaygroundModels.swift names PlayFiles (a task's files), which needs the app's
// network client; the reading never calls it, so a stand-in lets it compile alone.
enum PlayFiles { static func row(_ rowId: String) -> (todo: String, file: String)? { nil } }
// Reads cases.json, answers each with ReadingDay.today in UTC (the hub's
// datetimes are naive), prints the answers as a JSON list.
let dir = CommandLine.arguments[1]
let cases = try JSONDecoder().decode(PlayValue.self,
    from: Data(contentsOf: URL(fileURLWithPath: dir + "/cases.json")))
let texts = try JSONDecoder().decode([String: String].self,
    from: Data(contentsOf: URL(fileURLWithPath: dir + "/texts.json")))
var cal = Calendar(identifier: .gregorian)
cal.timeZone = TimeZone(identifier: "UTC")!
let f = DateFormatter()
f.calendar = cal; f.timeZone = cal.timeZone; f.locale = Locale(identifier: "en_US_POSIX")
f.dateFormat = "yyyy-MM-dd'T'HH:mm"
var answers: [PlayValue] = []
for c in cases.array {
    let now = f.date(from: c["now"].string)!
    var block = c["block"]
    if case .obj(var o) = block {
        if o["on_missed"] == nil { o["on_missed"] = .str("move_on") }
        block = .obj(o)
    }
    let got = ReadingDay.today(block: block, now: now, calendar: cal) { w, l in texts["\(w)|\(l)"] }
    answers.append(got ?? .null)
}
let out = try JSONEncoder().encode(PlayValue.arr(answers))
FileHandle.standardOutput.write(out)
'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", metavar="DIR")
    ap.add_argument("--check", nargs=2, metavar=("DIR", "ANSWERS"))
    a = ap.parse_args()
    if a.write:
        d = pathlib.Path(a.write)
        d.mkdir(parents=True, exist_ok=True)
        got, flat = cases()
        (d / "cases.json").write_text(json.dumps(got, ensure_ascii=False))
        (d / "texts.json").write_text(json.dumps(flat, ensure_ascii=False))
        (d / "parity_main.swift").write_text(MAIN)
        print(f"{len(got)} cases ({len(BLOCKS)} readings x {len(NOWS)} days) -> {d}")
        return 0
    if a.check:
        d, answers = pathlib.Path(a.check[0]), pathlib.Path(a.check[1])
        want = json.loads((d / "cases.json").read_text())
        have = json.loads(answers.read_text())
        bad = [(c["block"], c["now"], normal(c["expect"]), normal(h))
               for c, h in zip(want, have) if normal(c["expect"]) != normal(h)]
        if len(have) != len(want):
            print(f"answer count {len(have)} != cases {len(want)}")
            return 1
        for block, now, e, h in bad[:5]:
            print(f"DIFFER {now} {block}\n  hub:   {e}\n  phone: {h}")
        print(f"{len(want) - len(bad)}/{len(want)} cases agree")
        return 1 if bad else 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
