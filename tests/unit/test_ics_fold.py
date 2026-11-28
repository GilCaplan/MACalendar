"""Unit tests for RFC 5545 line folding in assistant.ics_export._fold."""
from __future__ import annotations

import pytest

from assistant.ics_export import _fold, event_to_ics


def _assert_valid_folding(folded: str, original: str) -> list[str]:
    assert "\ufffd" not in folded
    stripped_crlf = folded.replace("\r\n", "")
    assert "\n" not in stripped_crlf
    assert "\r" not in stripped_crlf

    parts = folded.split("\r\n")
    for part in parts:
        encoded = part.encode("utf-8")
        assert len(encoded) <= 75
        assert encoded.decode("utf-8") == part

    for cont in parts[1:]:
        assert cont.startswith(" ")
        assert not cont.startswith("  ")

    assert folded.replace("\r\n ", "") == original
    return parts


@pytest.mark.parametrize("length", [0, 1, 74, 75])
def test_lines_up_to_75_octets_are_unchanged(length: int) -> None:
    line = "a" * length
    assert _fold(line) == line


def test_76_octets_folds_after_75_with_crlf_and_one_space() -> None:
    assert _fold("a" * 76) == ("a" * 75) + "\r\n a"


@pytest.mark.parametrize("length", [150, 151, 400, 1000])
def test_long_ascii_lines_fold_and_unfold_cleanly(length: int) -> None:
    line = "a" * length
    folded = _fold(line)
    parts = _assert_valid_folding(folded, line)
    assert len(parts) >= 2


@pytest.mark.parametrize(
    "ch,pad",
    [
        ("\u00e9", 74),
        ("\u20ac", 73),
        ("\u20ac", 74),
        ("\U0001F600", 72),
        ("\U0001F600", 73),
        ("\U0001F600", 74),
    ],
)
def test_multibyte_char_crossing_75_octet_boundary_is_not_split(ch: str, pad: int) -> None:
    line = ("a" * pad) + ch + "tail"
    folded = _fold(line)
    parts = _assert_valid_folding(folded, line)
    assert len(parts) == 2
    assert parts[0] == "a" * pad
    assert parts[1] == " " + ch + "tail"


@pytest.mark.parametrize(
    "ch,count",
    [
        ("\u00e9", 40),
        ("\u20ac", 30),
        ("\U0001F600", 25),
    ],
)
def test_all_multibyte_line_folds_by_octets_not_chars(ch: str, count: int) -> None:
    line = ch * count
    folded = _fold(line)
    parts = _assert_valid_folding(folded, line)
    assert len(parts) >= 2


@pytest.mark.parametrize(
    "title",
    [
        "x" * 120,
        ("\u00e9" * 40) + "\U0001F600",
    ],
)
def test_event_to_ics_folds_long_summary(title: str) -> None:
    row = {
        "id": 1,
        "title": title,
        "date": "2026-10-14",
        "start_time": "10:00",
        "end_time": "11:00",
        "location": "",
        "description": "",
        "attendees": "",
    }
    ics = event_to_ics(row)
    assert ics.endswith("\r\n")
    assert "\n" not in ics.replace("\r\n", "")
    assert "\r" not in ics.replace("\r\n", "")

    physical_lines = ics.split("\r\n")[:-1]
    for phys in physical_lines:
        assert len(phys.encode("utf-8")) <= 75

    summary_idx = next(i for i, line in enumerate(physical_lines) if line.startswith("SUMMARY:"))
    assert physical_lines[summary_idx + 1].startswith(" ")
    assert not physical_lines[summary_idx + 1].startswith("  ")

    unfolded = ics.replace("\r\n ", "")
    assert f"SUMMARY:{title}" in unfolded.split("\r\n")
