"""assistant/magic/words.json, from the phone's EggCatalog.swift: the words, what
each summons, how it moves and what trails behind it. The computers that cannot
run the Swift read this, so there is one list. `test_magic_here.py` holds the file to it.

    python scripts/gen_magic_words.py
"""
from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SWIFT = ROOT / "MACalendar-iOS/MACalendar-iOS/EasterEgg/EggCatalog.swift"
OUT = ROOT / "assistant/magic/words.json"


def _cases(src: str, func: str) -> tuple[dict[str, str], str]:
    """{id: value} of one `switch id` returning an enum, and its default."""
    body = src.split(f"static func {func}(", 1)[1].split("\n    }\n", 1)[0]
    out = {i: value for ids, value in re.findall(r"case ([^:]+): return \.(\w+)", body) for i in re.findall(r'"(\w+)"', ids)}
    return out, re.search(r"default: return \.(\w+)", body)[1]


def catalog(src: str) -> dict:
    table = src.split("static let builtins", 1)[1].split("\n    ]", 1)[0]
    motions, motion = _cases(src, "defaultMotion")
    trails, trail = _cases(src, "defaultTrail")
    things = [{"id": i, "name": name, "words": re.findall(r'"([^"]+)"', words), "effect": effect == "true",
               "motion": motions.get(i, motion), "trail": trails.get(i, trail)}
              for i, name, words, effect in re.findall(r'\("(\w+)", "([^"]+)", \[(.*?)\], (true|false)\)', table, re.S)]

    def strings(name: str) -> list[str]:
        return sorted(set(re.findall(r'"([^"]+)"', re.search(rf"static let {name}\b[^=]*= \[(.*?)\]", src, re.S)[1])))
    numbers = {w: int(n) for w, n in re.findall(r'"(\w+)": (\d+)', re.search(r"static let numberWords[^=]*= \[(.*?)\]", src, re.S)[1])}
    jewish = strings("jewish")
    return {"things": [{**t, "jewish": True} if t["id"] in jewish else t for t in things], "group_words": strings("groupWords"), "filler": strings("filler"), "numbers": numbers}


if __name__ == "__main__":
    got = catalog(SWIFT.read_text(encoding="utf-8"))
    OUT.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(got['things'])} magic words -> {OUT.relative_to(ROOT)}")
