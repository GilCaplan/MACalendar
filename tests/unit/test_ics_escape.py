"""A title or description must never be able to add an .ics property.

RFC 5545 TEXT values escape backslash, semicolon, comma and newline; any other
control character is not allowed in a value at all. Before this test a bare CR
passed through `_escape` untouched, so "Lunch\\rATTENDEE:..." reached a parser
that treats CR as a line break as a second property line.
"""
from __future__ import annotations

import pytest

from assistant.ics_export import _escape, event_to_ics

# Every character that str.splitlines() (and some calendar parsers) treat as a
# line boundary.
LINE_BREAKS = ["\r\n", "\n", "\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e",
               "\x85", " ", " "]

EXPECTED_PROPS = ["BEGIN", "VERSION", "PRODID", "BEGIN", "UID", "DTSTAMP",
                  "DTSTART", "DTEND", "SUMMARY", "LOCATION", "DESCRIPTION",
                  "END", "END"]


def _row(**over):
    row = {"id": 1, "title": "Lunch", "date": "2026-10-14",
           "start_time": "12:00", "end_time": "13:00",
           "location": "Cafe", "description": "Bring notes", "attendees": ""}
    row.update(over)
    return row


def _props(ics: str) -> list[str]:
    assert ics.endswith("\r\n")
    unfolded = ics.replace("\r\n ", "")          # RFC 5545 unfolding
    lines = unfolded.splitlines()
    return [line.split(":", 1)[0].split(";", 1)[0] for line in lines]


@pytest.mark.parametrize("brk", LINE_BREAKS, ids=repr)
@pytest.mark.parametrize("field", ["title", "location", "description", "attendees"])
def test_a_line_break_in_any_text_field_adds_no_property(field, brk):
    evil = f"x{brk}ATTENDEE:mailto:someone@example.com{brk}X-INJECTED:1"
    ics = event_to_ics(_row(**{field: evil}))
    assert _props(ics) == EXPECTED_PROPS
    assert "\nATTENDEE" not in ics and "\rATTENDEE" not in ics


@pytest.mark.parametrize("brk", ["\r\n", "\n", "\r"], ids=repr)
def test_newlines_become_the_escaped_newline(brk):
    assert _escape(f"a{brk}b") == "a\\nb"


def test_crlf_is_one_newline_not_two():
    assert _escape("a\r\nb\rc\nd") == "a\\nb\\nc\\nd"


@pytest.mark.parametrize("ch", [chr(c) for c in range(0x20) if c not in (9, 10, 13)]
                         + ["\x7f"], ids=repr)
def test_other_control_characters_are_removed(ch):
    out = _escape(f"a{ch}b")
    assert ch not in out
    assert out.startswith("a") and out.endswith("b")


def test_tab_is_kept():
    assert _escape("a\tb") == "a\tb"


@pytest.mark.parametrize("sep", ["\x85", " ", " "], ids=repr)
def test_unicode_line_separators_do_not_survive(sep):
    out = _escape(f"a{sep}b")
    assert sep not in out
    assert len(out.splitlines()) == 1


def test_the_rfc_escapes_still_hold():
    assert _escape("a\\b;c,d") == "a\\\\b\\;c\\,d"


def test_ordinary_text_is_unchanged():
    assert _escape("Dentist at noon - room 4") == "Dentist at noon - room 4"
    assert _escape("") == ""
