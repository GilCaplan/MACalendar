"""A tap on one tab redraws that tab, not the app (Gil, 2026-12-22: "counter in
mactimer tab feels slow and buggy"). Every tab and the tab bar watched the
store's `views`, so each counter tap redrew everything twice: the tap and its
answer. The Swift compiles in CI; this pins the shape it is built on."""
from __future__ import annotations

import pathlib
import re

PG = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS/Features/Playground"


def test_views_are_watched_per_tab_and_unchanged_ones_redraw_nothing():
    store = (PG / "PlaygroundStore.swift").read_text(encoding="utf-8")
    assert not re.search(r"@Published[^\n]*var views\b", store), "views published again: every tab redraws per tap"
    assert re.search(r"views\[name\] != v else \{ return \}", store), "an unchanged view must not redraw"
    # every write goes through put(), which tells that tab alone
    writes = re.findall(r"^\s*views(\[[^\]]+\])? = ", store, re.M)
    assert writes == ["[name]"], f"views written outside put(): {writes}"
    assert "if refusal != nil { refusal = nil }" in store, "clearing an empty refusal on every tap tells every observer"
    tab = (PG / "PlaygroundTabView.swift").read_text(encoding="utf-8")
    assert "PlaygroundStore.shared.watch(name)" in tab, "a tab watches its own view"
