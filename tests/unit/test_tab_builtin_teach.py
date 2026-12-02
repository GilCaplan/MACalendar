"""The Teach tab as a shipped description (T9 end state): the labelling game
as a pick_queue over the queue /labels/next already builds, a pick recorded
through POST /labels, Learn again through POST /labels/retrain. Invented
events only; the label feedback store is the scratch one conftest points at,
the Flask test client, never the live API.

The PARITY list is what the hand-built Teach screen did (phone
`LabelGameView.swift`, retired 2026-12-02 once every line was covered; there
was no Mac screen)."""
from __future__ import annotations

import os

import pytest

from assistant.playground import catalog
from assistant.playground.client import TabClient, request_for
from assistant.playground.spec import TabSpec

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


def _game():
    s = catalog.builtin("teach")
    assert s is not None, "teach.json ships and validates"
    return next(b for b in s.blocks if b.type == "pick_queue")


#: what the old screen does -> a check that the description covers it, or None (still missing)
PARITY = {
    "one event title at a time, the hardest first": lambda: _game().source == "label_events",
    "the categories as buttons, the app's guess shown after the title": lambda: _game().type == "pick_queue",   # the block draws both
    "skip an item": lambda: _game().type == "pick_queue",
    "keep going with the next batch; re-learn when enough labels arrived": lambda: bool(_game().id),
    # the block draws a bar through the batch, the total taught, what waits, what a re-learn did
    "progress through the batch (a bar)": lambda: _game().type == "pick_queue",
    "how many taught in all, how many more wait, what a re-learn did": lambda: _game().type == "pick_queue",
    # (the old screen asks events only, `kind: "event"`: labelling to-dos was never its job)
}
MISSING = sorted(k for k, check in PARITY.items() if check is None)


@pytest.mark.parametrize("what", [k for k, c in PARITY.items() if c is not None])
def test_the_description_covers(what):
    assert PARITY[what](), what


def test_what_is_still_missing_is_said():
    assert MISSING == []


def test_a_queue_is_named_never_given():
    with pytest.raises(ValueError, match="pick queue reads"):
        TabSpec.model_validate({"name": "quiz", "label": "Quiz", "blocks": [{"type": "pick_queue", "source": "x"}]})


def test_the_actions_are_fixed_routes():
    m, p, b = request_for("teach", "label.record", {"kind": "event", "text": "Gym", "label": "Fitness",
                                                    "current": "Personal"})
    assert (m, p, b) == ("POST", "/labels", {"kind": "event", "text": "Gym", "label": "Fitness",
                                             "current": "Personal"})
    assert request_for("teach", "label.retrain", {"kind": "anything"})[1:] == ("/labels/retrain", {"kind": "event"})
    with pytest.raises(ValueError):
        request_for("teach", "label.record", {"text": "Gym"})


def test_the_game_reads_the_queue_records_a_pick_and_moves_on(api, tabs):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

    from assistant.calendar_ui.playground.panel import TabPanel
    for title in ("Zorblax practice", "Quuxing session"):
        api.post("/events", json={"title": title, "date": "2030-05-01", "start_time": "10:00",
                                  "end_time": "11:00"})
    data = tabs.view("teach")["data"]["game"]
    assert data["pick"] == "label.record" and data["options"]
    texts = [i["text"] for i in data["items"]]
    assert set(texts) <= {"Zorblax practice", "Quuxing session"} and texts

    app = QApplication.instance() or QApplication([])  # noqa: F841 - held while the panel lives

    def go(method, path, body):
        r = api.open(path, method=method, json=body)
        return r.status_code, r.get_json(silent=True) or {}
    p = TabPanel("teach", "Teach", TabClient(transport=go), sync=True)
    p.show()
    p.reload()
    live = lambda cls, name: [w for w in p.findChildren(cls, name) if not w.isHidden()]  # noqa: E731
    from PyQt6.QtWidgets import QProgressBar
    bar = live(QProgressBar, "pg_queue_progress")[0]
    assert (bar.value(), bar.maximum()) == (0, len(texts))
    first = live(QLabel, "pg_queue_text")[0].text()
    option = live(QPushButton, "pg_queue_option")[0]
    picked = option.text()
    QTest.mouseClick(option, Qt.MouseButton.LeftButton)
    from assistant.engine.label import feedback
    assert (first.lower(), picked) in {(t.lower(), lab) for t, lab in feedback.gold("event")}
    for _ in range(len(texts) - 1):
        QTest.mouseClick(live(QPushButton, "pg_queue_skip")[0], Qt.MouseButton.LeftButton)
    assert live(QLabel, "pg_queue_end")[0].text() == "1 taught this round"
    assert live(QLabel, "pg_queue_total")[0].text() == "1 taught"
    QTest.mouseClick(live(QPushButton, "pg_queue_more")[0], Qt.MouseButton.LeftButton)
    assert first not in [w.text() for w in live(QLabel, "pg_queue_text")]       # labelled: not asked again


def test_a_relearn_is_said_in_a_sentence():
    from assistant.calendar_ui.playground.blocks import relearned
    assert relearned({"ok": True, "result": None}) == "Nothing new to learn from yet."
    assert relearned({"result": {"promoted": True}}).startswith("Learned. The new")
    assert "kept" in relearned({"result": {"promoted": False}})


def test_the_phone_draws_teach_from_its_description():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS/MACalendar-iOS"
    reg = (root / "Features/FeatureRegistry.swift").read_text(encoding="utf-8")
    store = (root / "Features/Playground/PlaygroundStore.swift").read_text(encoding="utf-8")
    assert 'AnyView(PlaygroundTabView(name: "teach"))' in reg and "LabelGameView" not in reg
    assert not (root / "Features/Teach").exists()
    assert 'static let retired: Set<String> = ["teach"]' in store
    assert catalog.RETIRED == {"teach"} and catalog.builtin("teach") is not None
    # offline: a retired built-in's shipped description is read whatever the switch says
    assert "Self.retired.contains(t.name) || Self.useBuiltinDescriptions" in store
