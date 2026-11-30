"""History on the phone (TASKS 63c), held without building Swift: the phone
says how each command was given, reads the fields the hub sends, and never
asks the backup for a history it does not hold."""
from __future__ import annotations

import re

from tests.unit._ios_sources import ios_source
from tests.unit.test_backup_server import _swift_list


def _send_text_calls(src: str) -> list[str]:
    """Each `sendText(` call, up to its closing parenthesis."""
    calls = []
    for m in re.finditer(r"\bsendText\(", src):
        depth, i = 1, m.end()
        while depth and i < len(src):
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
        calls.append(src[m.start():i])
    return calls


def test_every_command_the_person_gave_says_how_it_was_given():
    """Spoken or typed: History's filter and its labels depend on it. Only a
    feature's own prompt (Workout) may leave it out, and the hub then files
    it as "prompt" rather than guessing."""
    for name in ("VoiceButton.swift", "APIClient.swift"):
        src = ios_source(name)
        # the definition itself is `sendText(_ transcript: …`
        calls = [c for c in _send_text_calls(src) if not c.startswith("sendText(_ transcript")]
        assert calls, f"no sendText calls found in {name}"
        for c in calls:
            assert "input:" in c, f"{name}: a command sent without saying how it was given:\n{c}"


def test_the_client_sends_only_the_two_words_the_hub_knows():
    src = ios_source("APIClient.swift")
    assert 'input == "voice" || input == "text"' in src
    assert 'body["input"] = input' in src


def test_the_phone_decodes_the_fields_history_sends():
    """The names the hub's `features/account/history.py` writes."""
    src = ios_source("HistoryView.swift")
    for key in ("at", "type", "device", "said", "did", "ok", "changes", "fixed"):
        assert re.search(rf"let {key}\b", src), key
    for wire in ('"phone_said"', '"hub_said"', '"record_type"'):
        assert wire in src, wire


def test_the_hub_alone_serves_history():
    """The command memory is the hub's: the backup has none to serve, so the
    phone shows its last copy instead of asking it."""
    assert "/history" not in _swift_list("backupReadWrite") + _swift_list("backupReadOnly")
    assert "last copy" in ios_source("HistoryView.swift")


def test_account_opens_history():
    assert "HistoryView()" in ios_source("UsersViews.swift")


def test_the_phone_can_filter_every_kind_the_hub_sends():
    """TASKS 63d added "manual" and "upload"; a kind the filter lacks would
    only ever show under Everything."""
    from assistant.features.account import history
    src = ios_source("HistoryView.swift")
    cases = re.search(r"enum HistoryFilter[^{]*\{\s*case ([^\n]+)", src).group(1)
    have = {c.strip() for c in cases.split(",")}
    assert set(history.TYPES) <= have, set(history.TYPES) - have
    assert ".pickerStyle(.menu)" in src, "seven choices do not fit a segmented row"


def test_every_request_names_the_device_with_its_proof():
    """History names who did an edit by hand from these two headers (the hub
    verifies the token); a name the phone merely states is never shown."""
    src = ios_source("APIClient.swift")
    body = src[src.index("func authorize(_ req: inout URLRequest)"):]
    body = body[:body.index("\n    }\n")]
    assert 'forHTTPHeaderField: "X-Device-Id"' in body
    assert 'forHTTPHeaderField: "X-Device-Token"' in body


def test_a_row_done_by_hand_reads_as_what_was_done():
    src = ios_source("HistoryView.swift")
    assert 'type == "manual" || type == "upload"' in src
    assert "entry.notSaid ? entry.did" in src
