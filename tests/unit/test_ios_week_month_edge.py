"""The iPhone's calendar must load every day its views can draw (TASKS 65).

On 2026-11-29 the week of Sun 29 Nov - Sat 5 Dec showed only Sunday on the
phone while the PC showed every day: the Week view is handed the tab's
`monthEvents`, which held only the viewed month. CI does not build Swift, so
this pins the shape in the source, the way the other iOS tests here do.
"""
from __future__ import annotations

import pathlib
import re

SRC = (pathlib.Path(__file__).resolve().parents[2]
       / "MACalendar-iOS/MACalendar-iOS/Features/Calendar/CalendarTabView.swift").read_text()


def _body(name: str) -> str:
    start = SRC.index(f"func {name}(")
    depth, i = 0, SRC.index("{", start)
    for j in range(i, len(SRC)):
        depth += {"{": 1, "}": -1}.get(SRC[j], 0)
        if depth == 0:
            return SRC[i:j + 1]
    raise AssertionError(f"{name} has no body")


def test_the_load_covers_the_month_either_side_from_the_network_and_the_cache():
    body = _body("loadMonth")
    assert re.search(r"\[-1, 1\]", body), "the neighbouring months are not computed"
    assert body.count("api.eventsForMonth(") >= 3, "the network load fetches only one month"
    assert body.count("LocalStore.shared.eventsForMonth(") >= 3, \
        "the cache (offline, and the first paint) covers only one month"


def test_what_is_drawn_is_the_merged_list_of_all_three():
    body = _body("loadMonth")
    assert re.search(r"monthEvents = events\b", body)
    assert re.search(r"let events = Self\.merged\(\[await eventsResult, await beforeResult, "
                     r"await afterResult\]\)", body)
    assert re.search(r"monthEvents = cachedEvents", body)
    assert "Self.merged([LocalStore.shared.eventsForMonth(year, month)]" in body


def test_the_week_and_month_views_draw_from_that_one_list():
    for view in ("WeekView(", "MonthGridView("):
        if view not in SRC:
            continue
        call = SRC[SRC.index(view):SRC.index(view) + 400]
        assert "events: monthEvents" in call, f"{view} is fed something other than the full list"


def test_merging_keeps_each_row_once():
    merged = _body("merged")
    assert "seen.insert($0.id).inserted" in merged and ".sorted" in merged
