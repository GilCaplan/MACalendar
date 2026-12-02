"""The Jude tab as a shipped description (T9 end state), first slice: whether
Jude can answer here and why not, and the conversations kept here, each
opened read only. Never starts Jude (the list is the one history.py keeps).
Invented conversations in the scratch store conftest points at
(MACALENDAR_JUDE_CHATS); the Flask test client.

The PARITY list is what the hand-built Jude screen does (Mac
`assistant/jude/ui`, phone `Features/Jude/`), covered or missing."""
from __future__ import annotations

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, TabError


@pytest.fixture
def api(fresh_calendar):
    from assistant.api.server import create_app
    return create_app().test_client()


@pytest.fixture
def tabs(api):
    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    return TabClient(transport=go)


def _cards(source):
    s = catalog.builtin("jude")
    assert s is not None, "jude.json ships and validates"
    return next(b for b in s.blocks if b.type == "cards" and b.source == source)


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "whether Jude can answer here, and the sentence why not": lambda: {"state", "reason"}
    <= set(_cards("jude_status").show),
    "the past conversations, newest first": lambda: "when" in _cards("jude_chats").show,
    "read a past conversation": lambda: "messages" in _cards("jude_chats").details,
    "ask a question and watch the answer stream in, with its sources": None,
    "modes (answer / study / sources), language, how many sources, search again": None,
    "clarifying questions and topic pivots": None,
    "delete a conversation (after a Yes)": lambda: "jude_chat.delete" in _cards("jude_chats").actions,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 3


def test_status_and_conversations_without_starting_jude(api, tabs):
    from assistant.jude.history import JudeHistory
    JudeHistory().record("chat-1", "What is a prime number?", "A whole number with two divisors.")
    data = tabs.view("jude")["data"]
    status = data["status"]["items"][0]
    assert status["state"] in ("Running", "Ready", "Not available")
    assert status["state"] != "Not available" or status["reason"]
    chats = data["chats"]["items"]
    assert [c["title"] for c in chats if c["id"] == "chat-1"] == ["What is a prime number?"]
    talk = tabs.act("jude", "block.query", {"item": "chat-1", "detail": "messages"}, "chats")
    assert [(r["who"], r["text"]) for r in talk["rows"]] == [
        ("You", "What is a prime number?"), ("Jude", "A whole number with two divisors.")]
    with pytest.raises(TabError, match="no such detail"):
        tabs.act("jude", "block.query", {"item": "../x", "detail": "messages"}, "chats")
