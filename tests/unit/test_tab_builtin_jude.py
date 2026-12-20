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


#: what the old screens do (second read, 2026-12-20: the Mac's Jude app
#: `assistant/jude/ui/` (its own window, DEVQA Q93) and the phone's
#: `Features/Jude/`, read whole) -> a check that the description covers it, or
#: None (still missing)
PARITY = {
    "whether Jude can answer here, and the sentence why not": lambda: {"state", "reason"}
    <= set(_cards("jude_status").show),
    "the past conversations, newest first": lambda: "when" in _cards("jude_chats").show,
    "read a past conversation": lambda: "messages" in _cards("jude_chats").details,
    "delete a conversation (after a Yes)": lambda: "jude_chat.delete" in _cards("jude_chats").actions,
    "ask a question (typed, or spoken on the phone) and watch the answer stream in": None,
    "the answer's sources: match, the original text, by category, open on the source site": None,
    "modes (Q&A / study / sources), language, how many passages, new search or not": None,
    "which machine answers (Answer on, phone)": None,
    "continue a past conversation; start a new one": None,
    "clarifying questions (continue with my original question) and topic pivots (update / keep)": None,
    "copy an answer": None,
    "the pipeline trace (stages, tool calls, first token, total)": None,
    "ask about a highlighted passage from elsewhere in the app (phone)": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 9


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
