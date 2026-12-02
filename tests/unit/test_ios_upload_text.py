"""The phone's "+" takes pasted plain text as well as JSON (TASKS 68, Gil
2026-11-29: "on phone support pasting text or json file upload"). Held
without building Swift: the phone routes, the hub reads."""
from __future__ import annotations

from tests.unit._ios_sources import ios_source


def _sheet() -> str:
    return ios_source("UploadSheet.swift")


def test_json_goes_to_the_upload_and_anything_else_to_the_assistant():
    src = _sheet()
    assert "guard Self.isJSON(clean) else { await sendLines(); return }" in src
    assert 'hasPrefix("{")' in src and 'hasPrefix("[")' in src
    assert "api.uploadItems(doc)" in src


def test_each_line_is_a_typed_command_read_by_the_hub():
    """No reading on the phone: each line goes to /voice/text, said to be typed."""
    src = _sheet()
    assert 'api.sendText(line, input: "text")' in src
    assert "split(whereSeparator: \\.isNewline)" in src


def test_offline_lines_are_queued_not_lost():
    src = _sheet()
    assert "catch APIError.offline" in src
    assert "for rest in lines[i...] { _ = LocalStore.shared.enqueueTyped(rest) }" in src


def test_a_paste_is_bounded():
    src = _sheet()
    assert "static let maxLines = 50" in src and "lines.count <= Self.maxLines" in src
    assert "UIPasteboard.general.string" in src


def test_the_format_is_a_copy_button_not_a_path_to_go_and_find():
    """Gil: "a copy button which copies to clipboard to be used"."""
    src = _sheet()
    assert 'api.request("/upload/format")' in src
    assert "UIPasteboard.general.string = format" in src
    assert "FORMAT.md)" not in src.split("Text(")[-1]          # no path in what is shown
    assert "Copy the JSON format" in src


def test_paste_sits_below_copy_the_format():
    """Gil, 2026-11-30: "paste button should be below the copy prompt"."""
    src = _sheet()
    assert src.index('"upload-copy-format"') < src.index('"upload-paste"')


def test_type_and_upload_share_one_badge_on_the_mic():
    """Gil, 2026-11-30: the keyboard and "+" badges were too close together;
    one badge opens a menu holding both."""
    src = ios_source("VoiceButton.swift")
    assert src.count(".overlay(alignment: .bottom") == 1
    menu = src[src.index("private var moreButton"):src.index("private func openTyping")]
    assert "Menu {" in menu
    assert '"type-command-button"' in menu and '"upload-button"' in menu
