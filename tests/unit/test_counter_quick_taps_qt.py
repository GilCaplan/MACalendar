"""A counter tapped quickly (Gil, 2026-12-21: "the counter is laggy when I
press it"): the card moves at once, the taps go behind it in order, and nothing
read before the last tap takes the number back."""
from __future__ import annotations

import time

import pytest
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

from assistant.calendar_ui.playground import panel as panel_mod
from assistant.playground.client import TabError
from tests.unit._ios_sources import ios_source
from tests.unit.test_tab_builtin_timer_qt import api, click, qapp, tabs  # noqa: F401 - fixtures


def _until(ok, limit=10.0):
    end = time.monotonic() + limit
    while not ok() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    assert ok()


@pytest.fixture
def card(qapp, api, tabs):  # noqa: F811
    cid = api.post("/counters", json={"title": "Lessons", "price_per_unit": 10}).get_json()["id"]
    p = panel_mod.TabPanel("timer", "Timer", tabs)
    p.resize(900, 900)
    p.show()
    _until(lambda: p.findChild(QPushButton, "pg_card_counter.add") is not None)
    _until(lambda: not p._loading)
    yield p, cid
    _until(lambda: not p._waiting)
    p._rest.stop()
    p.close()


def _shown(p):
    return tuple(p.findChild(QLabel, f"pg_card_{k}").text() for k in ("count", "payout"))


def test_the_window_does_not_wait_and_the_number_never_goes_back(card, api, monkeypatch):  # noqa: F811
    p, cid = card
    real, reads = p._client.act, []
    def slow(*a):
        time.sleep(0.05)
        return real(*a)
    monkeypatch.setattr(p._client, "act", slow)
    view = p._client.view
    monkeypatch.setattr(p._client, "view", lambda name: reads.append(1) or view(name))
    button = p.findChild(QPushButton, "pg_card_counter.add")
    for n in range(1, 6):
        click(button)                                       # the same button: the card was not redrawn
        assert _shown(p)[0] == str(n) and f" {n * 10}.00" in _shown(p)[1]
    seen = []
    _until(lambda: seen.append(_shown(p)[0]) or not p._waiting)
    assert set(seen) == {"5"} and not reads
    assert api.get("/counters").get_json() and len(
        api.get(f"/counters/{cid}/presses").get_json()["presses"]) == 5
    _until(lambda: reads and not p._loading)
    assert len(reads) == 1 and _shown(p)[0] == "5"          # read once, after the run


def test_a_view_asked_for_before_the_last_tap_is_not_drawn(card):
    p, _cid = card
    old, taps = p._client.view("timer"), p._taps
    click(p.findChild(QPushButton, "pg_card_counter.add"))
    p._on_loaded(old, "", taps)
    assert _shown(p)[0] == "1"


def test_a_tap_the_server_did_not_take_comes_off_again(card, monkeypatch):
    p, _cid = card
    def away(*_a):
        raise TabError("The assistant is away.")
    monkeypatch.setattr(p._client, "act", away)
    click(p.findChild(QPushButton, "pg_card_counter.add"))
    _until(lambda: not p._waiting)
    assert _shown(p)[0] == "0" and "away" in p._note.text()


def test_a_tab_the_server_did_not_answer_for_is_asked_for_again(card, monkeypatch):
    """It sat empty, or old, until something was saved."""
    p, _cid = card
    view = p._client.view("timer")
    p._again.setInterval(200)
    answers = iter([None, view])

    def answer(_name):
        got = next(answers, view)
        if got is None:
            raise TabError("The assistant is away.")
        return got
    monkeypatch.setattr(p._client, "view", answer)
    p.show()
    p.reload()
    _until(lambda: "away" in p._note.text())
    _until(lambda: p._note.isHidden())
    assert not p._again.isActive()


def test_the_phone_reads_the_tab_once_the_taps_stop():
    store = ios_source("PlaygroundStore.swift")
    read = store[store.index("func refreshView("):store.index("private func rest(")]
    assert "asked == taps[name, default: 0], unanswered[name, default: 0] == 0" in read
    send = store[store.index("private func send(tab:"):store.index("private func settleCounter")]
    assert "await rest(tab, after:" in send
    # one press at a time, so an answer is never behind the card: no guessing which is old
    assert "while !l.unsent.isEmpty" in send


def test_minus_with_nothing_today_says_so_and_does_not_move(card):  # noqa: F811
    """Today never goes below zero; the card is not moved first and put back."""
    p, cid = card
    minus = p.findChild(QPushButton, "pg_card_counter.subtract")
    click(minus)
    assert _shown(p)[0] == "0" and not p._waiting
    assert p._note.isVisible() and "Every press" in p._note.text()
    click(p.findChild(QPushButton, "pg_card_counter.add"))
    click(minus)
    assert _shown(p)[0] == "0"
    _until(lambda: not p._waiting)
    assert _shown(p)[0] == "0"


def test_the_phone_does_not_rebuild_a_counter_each_second_and_feels_each_tap():
    blocks = ios_source("PlaygroundBlocks.swift")
    assert 'TimelineView(.periodic(from: .now, by: item["running"].bool ? 1 : 3600))' in blocks
    assert "UIImpactFeedbackGenerator(style: .light).impactOccurred(); b.run()" in blocks
    assert 'a == "counter.subtract", (item["today_count"].number ?? 0) <= 0' in blocks
    assert panel_mod.NOTHING_TO_TAKE_OFF in blocks          # the same words on both apps, the hub's own
    from assistant.features.timer import routes
    assert routes.NOTHING_TO_TAKE_OFF == panel_mod.NOTHING_TO_TAKE_OFF
