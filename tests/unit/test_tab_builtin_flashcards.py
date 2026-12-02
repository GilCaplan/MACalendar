"""The Flashcards tab as a shipped description (T9 end state), first slice:
a study session over the cards due in every set (text cards: the answer shown
first, then the four grades), the sets with their counts, Edit (name,
archived) and a basic card added to a set. Over the /flashcards routes; the
cards are INVENTED neutral facts in the scratch store conftest points at
(MACALENDAR_FLASHCARDS), the Flask test client, never the live API.

The PARITY list is what the hand-built Flashcards screen does (Mac
`flashcards_view.py`, phone `Features/Flashcards/`), covered or missing."""
from __future__ import annotations

import os

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, request_for

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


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


def _blocks(kind):
    s = catalog.builtin("flashcards")
    assert s is not None, "flashcards.json ships and validates"
    return [b for b in s.blocks if b.type == kind]


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "study what is due across the sets, then new cards; grade Again / Hard / Good / Easy": lambda: any(
        b.source == "flashcards_due" for b in _blocks("pick_queue")),
    "the sets with their subject, card and due counts": lambda: {"subject", "cards", "due"}
    <= set(_blocks("cards")[0].show),
    "rename or archive a set": lambda: _blocks("cards")[0].edit,
    "add a basic card to a set": lambda: any(b.action == "flashcard.create" for b in _blocks("form")),
    "picture, ordering and occlusion cards; typed answers checked": None,
    "study one set or a few, by mode (smart / all / exam)": None,
    "the card editor: every card type, edit, move, delete a card": None,
    "delete a set (after a Yes; its cards go with it)": lambda: any("flashcard_set.delete" in b.actions
                                                                   for b in _blocks("cards")),
    "subjects: add, rename, archive, delete; reset progress": None,
    "import a set file or the inbox; export a set": None,
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert len(MISSING) == 5


def test_the_actions_are_fixed_routes():
    m, p, b = request_for("flashcards", "flashcard.review", {"card_id": 4, "item": "", "grade": 3})
    assert (m, p, b["card_id"], b["grade"]) == ("POST", "/flashcards/review", 4, 3) and b["at"]
    for bad in ({"card_id": 4, "grade": 5}, {"card_id": "x", "grade": 1}):
        with pytest.raises(ValueError):
            request_for("flashcards", "flashcard.review", bad)
    m, p, b = request_for("flashcards", "flashcard.create", {"front": "2 + 2", "back": "4", "set_id": "7"})
    assert (m, p, b["card"]) == ("POST", "/flashcards/sets/7/cards", {"type": "basic", "front": "2 + 2", "back": "4"})
    with pytest.raises(ValueError):
        request_for("flashcards", "flashcard.create", {"front": "x", "back": "y", "set_id": "7/../8"})


def test_a_study_session_by_clicking(api, tabs):
    sid = api.post("/flashcards/sets", json={"subject": "Arithmetic", "name": "Sums"}).get_json()["id"]
    data = tabs.view("flashcards")["data"]
    assert [(s["title"], s["subject"]) for s in data["sets"]["items"]] == [("Sums", "Arithmetic")]
    tabs.act("flashcards", "flashcard.create", {"front": "2 + 2", "back": "4", "set_id": str(sid)})
    api.post(f"/flashcards/sets/{sid}/cards", json={"card": {"type": "cloze", "text": "{{Seven}} days a week"}})
    study = tabs.view("flashcards")["data"]["study"]
    sides = {(i["text"], i["answer"]) for i in study["items"]}
    assert sides == {("2 + 2", "4"), ("[...] days a week", "Seven days a week")}
    assert study["options"] == ["Again", "Hard", "Good", "Easy"] and study["option_values"] == [1, 2, 3, 4]

    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

    from assistant.calendar_ui.playground.panel import TabPanel
    app = QApplication.instance() or QApplication([])  # noqa: F841 - held while the panel lives

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    p = TabPanel("flashcards", "Flashcards", TabClient(transport=go), sync=True)
    p.show()
    p.reload()
    live = lambda cls, name: [w for w in p.findChildren(cls, name) if not w.isHidden()]  # noqa: E731
    assert not live(QPushButton, "pg_queue_option")                          # the answer first
    QTest.mouseClick(live(QPushButton, "pg_queue_reveal")[0], Qt.MouseButton.LeftButton)
    assert live(QLabel, "pg_queue_answer")[0].text() in ("4", "Seven days a week")
    good = next(b for b in live(QPushButton, "pg_queue_option") if b.text() == "Good")
    QTest.mouseClick(good, Qt.MouseButton.LeftButton)
    got = api.get(f"/flashcards/sets/{sid}").get_json()
    seen = [c for c in got["cards"] if c.get("progress")]
    assert len(seen) == 1
