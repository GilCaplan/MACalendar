"""The phone shows a person's words as TEXT too (TASKS 64).

SwiftUI's `Text("literal \\(x)")` inserts `x` verbatim and `Text(someString)`
never parses it, so a title such as `**x**` or `[link](...)` shows as typed.
Three spellings would turn the same string into Markdown (bold, links that
open): `Text(.init(x))`, `LocalizedStringKey(x)` and `AttributedString(markdown: x)`.
None is used on data today; this keeps it that way.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS"
MARKDOWN = re.compile(r"Text\(\s*\.init\(|LocalizedStringKey\(\s*[^\"\s)]|AttributedString\(\s*markdown:")


def test_no_view_reads_a_value_as_markdown():
    swift = sorted(ROOT.rglob("*.swift"))
    assert swift, "the iOS sources moved"
    hits = [f"{p.relative_to(ROOT)}:{i}" for p in swift
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if MARKDOWN.search(line) and not line.lstrip().startswith("//")]
    assert not hits, "a value is read as Markdown (use Text(verbatim:) or Text(string)):\n" + "\n".join(hits)
