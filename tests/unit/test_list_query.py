"""A list's search, filter and top k (Gil, 2026-12-08: "basic query features
to help maneuver and top k (k is variable)"). The rules the phone's copy
(PlayListQuery) is held to."""
from __future__ import annotations

import pathlib

import pytest
from pydantic import ValidationError

from assistant.playground.listquery import query
from assistant.playground.spec import TabSpec

ROWS = [("Best meal you ever had?", {"g": "food"}), ("A meal you cooked badly?", {"g": "food"}),
        ("Mealtime rules growing up?", {"g": "home"}), ("Next trip?", {"g": "travel"}),
        ("best of all time", {"g": "home"})]


def _t(rows):
    return [r[0] for r in rows]


def test_every_word_must_appear_and_whole_words_rank_first():
    shown, n = query(ROWS, "meal")
    assert n == 3 and _t(shown) == ["Best meal you ever had?", "A meal you cooked badly?", "Mealtime rules growing up?"]
    assert _t(query(ROWS, "best meal")[0]) == ["Best meal you ever had?"]
    assert _t(query(ROWS, "BEST")[0]) == ["Best meal you ever had?", "best of all time"]   # a tie keeps list order
    assert _t(query(ROWS, "all")[0]) == ["best of all time"]


def test_filter_and_top_k():
    shown, n = query(ROWS, "", "g", "food")
    assert n == 2 and _t(shown) == _t(ROWS[:2])
    shown, n = query(ROWS, "", top=2)
    assert n == 5 and _t(shown) == _t(ROWS[:2])
    assert query(ROWS, "nothing here")[1] == 0


def test_a_list_names_a_choice_field_to_filter_by():
    base = {"name": "tab1", "label": "T", "fields": [{"key": "line", "type": "text"},
                                                     {"key": "genre", "type": "choice", "choices": ["a", "b"]}]}
    TabSpec.model_validate({**base, "blocks": [{"type": "list", "search": True, "filter": "genre", "top": 20}]})
    with pytest.raises(ValidationError, match="a list's filter"):
        TabSpec.model_validate({**base, "blocks": [{"type": "list", "filter": "line"}]})
    with pytest.raises(ValidationError, match="tab's own rows"):
        TabSpec.model_validate({**base, "blocks": [{"type": "list", "source": "todos", "search": True}]})


def test_the_phone_runs_the_same_rules():
    swift = (pathlib.Path(__file__).resolve().parents[2]
             / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert "enum PlayListQuery" in swift and 'accessibilityIdentifier("pg-list-search")' in swift
    assert 'accessibilityIdentifier("pg-list-top")' in swift and 'accessibilityIdentifier("pg-list-filter")' in swift



def test_the_phone_types_k_and_has_all():
    swift = (pathlib.Path(__file__).resolve().parents[2]
             / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    assert "struct PlayCountField" in swift and ".keyboardType(.numberPad)" in swift
    assert 'Stepper("", value: $value, in: range)' in swift              # typed, and + - kept
    assert swift.count("PlayCountField(value:") == 2                      # Show k and Suggest's count
    assert 'Toggle("All", isOn: $showAll)' in swift
    assert "top: topStart > 0 && !showAll ? (k ?? topStart) : 0" in swift



def test_the_phone_gives_the_genre_its_own_row():
    """'All genres' wrapped to 'All / gen- / res' over the count when it shared a row with Show and All."""
    swift = (pathlib.Path(__file__).resolve().parents[2]
             / "MACalendar-iOS/MACalendar-iOS/Features/Playground/PlaygroundBlocks.swift").read_text()
    block = swift[swift.index('Picker("Filter", selection: $picked)'):]
    block = block[:block.index('Text(verbatim: items.isEmpty ? "Nothing matches."')]
    assert ".fixedSize()" in block.split('.accessibilityIdentifier("pg-list-filter")')[0]
    assert block.index('accessibilityIdentifier("pg-list-filter")') < block.index("if topStart > 0 {")
