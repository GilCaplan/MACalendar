"""The Timer description drawn on the Mac: cards with a ticking clock and
buttons that act, by real clicks. Invented timers only, the Flask test client."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QCheckBox, QFrame, QLabel, QLineEdit, QPushButton  # noqa: E402

from assistant.calendar_ui.playground.blocks import fmt_value  # noqa: E402
from assistant.calendar_ui.playground.panel import TabPanel  # noqa: E402
from assistant.playground.client import TabClient  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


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


def click(w):
    QApplication.processEvents()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton)


def choose(w, name):
    """A card's button that sits under More (a crowded card): the menu's own
    entry, checked to be under the card's More, triggered as a pick does."""
    from PyQt6.QtGui import QAction
    from PyQt6.QtWidgets import QToolButton
    act = w.findChild(QAction, name)
    assert act is not None and isinstance(act.parent().parent(), QToolButton), name
    QApplication.processEvents()
    act.trigger()


def test_a_running_duration_ticks_from_when_it_was_read():
    item = {"running": True, "as_of": 1000.0, "currency": "EUR"}
    assert fmt_value("duration", 59, item, now=1002.0) == "0:01:01"
    assert fmt_value("duration", 3600, {"running": False}, now=99999) == "1:00:00"
    assert fmt_value("money", 12.5, item) == "12.50 EUR"
    assert fmt_value("count", 3.0, item) == "3"
    assert fmt_value("money", 4, {"currency": "EUR", "direction": "i_owe"}) == "you owe 4.00 EUR"
    assert fmt_value("money", 4, {"currency": "EUR", "direction": "owed_to_me"}) == "owed to you 4.00 EUR"
    assert fmt_value("money", 0, {"currency": "EUR", "direction": "owed_to_me"}) == "0.00 EUR"


def test_the_today_line_reads_as_the_old_top_bar():
    from assistant.calendar_ui.playground.blocks import today_line
    line = today_line({"seconds": 5400, "counted": 4, "earned": [{"currency": "EUR", "amount": 60}],
                       "owed": [{"currency": "EUR", "amount": 5}], "running": True})
    assert line == "Today: 1:30:00  \u00b7  4 counted  \u00b7  60.00 EUR earned  \u00b7  you owe 5.00 EUR  \u00b7  Running"


def test_timers_and_counters_are_made_started_and_pressed_by_clicking(qapp, api, tabs):
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()
    # One New (Gil, 2026-12-02): pick the kind, then its settings, as the old tab asked
    from PyQt6.QtWidgets import QDialog

    from assistant.calendar_ui.playground import blocks
    assert not p.findChildren(QLineEdit, "pg_input_title")              # no title box on the tab itself
    qapp.processEvents()                       # a widget added to a shown window shows on the next pass
    new = next(w for w in p.findChildren(blocks.Create) if not w.isHidden())

    def make(kind, fill):
        def run(dlg):
            fill(dlg)
            return QDialog.DialogCode.Accepted
        orig = blocks.CreateDialog.exec
        blocks.CreateDialog.exec = lambda self: run(self)
        try:
            new.open(next(o for o in new.data["options"] if o["action"] == kind))
        finally:
            blocks.CreateDialog.exec = orig

    def pick(box, value):
        blocks.set_input(box, value)                    # chips now: a few choices are tapped

    def timer_settings(dlg):
        QTest.keyClicks(dlg.inputs["title"], "Writing")
        QTest.keyClicks(dlg.inputs["hourly_rate"], "120")
        pick(dlg.inputs["currency"], "USD")
        click(dlg.inputs["color"].swatches["#2e7d32"])                    # a classic green
        pick(dlg.inputs["direction"], "i_owe")
    make("timer.create", timer_settings)

    def counter_settings(dlg):
        QTest.keyClicks(dlg.inputs["title"], "Glasses of water")
        QTest.keyClicks(dlg.inputs["price_per_unit"], "2.5")
    make("counter.create", counter_settings)
    t = api.get("/timers").get_json()["timers"][0]
    assert (t["title"], t["hourly_rate"], t["currency"], t["color"], t["direction"]) == (
        "Writing", 120, "USD", "#2e7d32", "i_owe")
    c = api.get("/counters").get_json()["counters"][0]
    assert (c["title"], c["price_per_unit"], c["currency"]) == ("Glasses of water", 2.5, "ILS")
    titles = [lab.text() for lab in p.findChildren(QLabel)]
    assert "Writing" in titles and "Glasses of water" in titles

    start = p.findChild(QPushButton, "pg_card_timer.toggle")
    assert start.text() == "Start"
    click(start)
    assert p.findChild(QPushButton, "pg_card_timer.toggle").text() == "Stop"
    assert api.get("/timers").get_json()["timers"][0]["running"] is not None
    click(p.findChild(QPushButton, "pg_card_timer.toggle"))
    assert api.get("/timers").get_json()["timers"][0]["running"] is None

    click(p.findChild(QPushButton, "pg_card_counter.add"))
    click(p.findChild(QPushButton, "pg_card_counter.add"))
    click(p.findChild(QPushButton, "pg_card_counter.subtract"))
    assert p.findChild(QLabel, "pg_card_count").text() == "1"
    assert api.get("/counters").get_json()["counters"][0]["count"] == 1


def test_edit_a_counter_cash_it_out_and_open_its_days(qapp, api, tabs, monkeypatch):
    from assistant.calendar_ui.playground import blocks
    tabs.act("timer", "counter.create", {"title": "Rides"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()

    def fill(dlg):
        dlg.inputs["title"].clear()
        QTest.keyClicks(dlg.inputs["title"], "Carpool")
        dlg.inputs["price_per_unit"].clear()
        QTest.keyClicks(dlg.inputs["price_per_unit"], "12")
        return 1
    monkeypatch.setattr(blocks.EditDialog, "exec", fill)
    choose(p, "pg_card_edit")
    got = api.get("/counters").get_json()["counters"][0]
    assert (got["title"], got["price_per_unit"]) == ("Carpool", 12)
    click(p.findChild(QPushButton, "pg_card_counter.add"))

    asked = []
    monkeypatch.setattr(blocks, "confirm", lambda _parent, text: asked.append(text) or True)
    choose(p, "pg_card_counter.cashout")
    assert asked and "paid" in asked[0]
    assert api.get("/counters").get_json()["counters"][0]["payout"] == 0

    cards = p.findChildren(blocks.Cards)
    choose(p, "pg_card_detail_payouts")
    dlg = next(c.detail_dialog for c in cards if getattr(c, "detail_dialog", None))
    assert [w.text() for w in dlg.findChildren(QLabel, "pg_detail_amount")][0].startswith("12.00")


def test_a_crowded_counter_card_keeps_two_buttons_and_puts_the_rest_under_more(qapp, api, tabs):
    from PyQt6.QtWidgets import QToolButton
    tabs.act("timer", "counter.create", {"title": "Rides"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()
    card = [f for f in p.findChildren(QFrame, "pg_card") if f.findChild(QToolButton, "pg_card_more")][0]
    shown = [b.objectName() for b in card.findChildren(QPushButton)]
    assert shown == ["pg_card_counter.add", "pg_card_counter.subtract"]
    menu = card.findChild(QToolButton, "pg_card_more").menu()
    under = [a.objectName() for a in menu.actions() if a.objectName()]       # sections have no name
    groups = [a.text() for a in menu.actions() if a.isSeparator() and a.text()]
    assert groups == ["Money", "History", "Manage"]                           # sorted by what they are for
    assert under[-1] == "pg_card_counter.delete"                              # last, on its own (critique #7)
    assert under[0] == "pg_card_counter.cashout" and {"pg_card_counter.reset", "pg_card_counter.delete"} <= set(under)
    cash = next(a for a in menu.actions() if a.objectName() == "pg_card_counter.cashout")
    assert cash.text() == "Cash out" and "payment" in cash.toolTip()          # each says what it does
    assert "pg_card_edit" in under and "pg_card_detail_payouts" in under


def test_totals_pick_a_period_and_timers_and_export_what_they_count(qapp, api, tabs, monkeypatch, tmp_path):
    import datetime as dt

    from assistant.calendar_ui.playground import blocks
    tabs.act("timer", "timer.create", {"title": "Writing"})
    tabs.act("timer", "timer.create", {"title": "=Reading"})
    ids = {t["title"]: t["id"] for t in api.get("/timers").get_json()["timers"]}
    now = dt.datetime.now().astimezone().replace(microsecond=0)
    for title, back_days, hours in (("Writing", 1, 2), ("Writing", 20, 1), ("=Reading", 2, 1)):
        start = now - dt.timedelta(days=back_days)
        api.post(f"/timers/{ids[title]}/sessions", json={
            "start_time": start.isoformat(), "end_time": (start + dt.timedelta(hours=hours)).isoformat()})
    api.patch(f"/timers/{ids['Writing']}", json={"hourly_rate": 50, "currency": "EUR"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(900, 1200)
    p.show()
    p.reload()
    box = p.findChildren(blocks.SessionTotals)[0]
    text = lambda name: box.findChild(QLabel, f"pg_totals_{name}").text()  # noqa: E731
    assert (text("seconds"), text("sessions"), text("timers")) == ("3:00:00", "2", "2")    # the last 7 days
    assert text("earnings") == "100.00 EUR"
    click(box.findChild(QPushButton, "pg_totals_period_month"))
    assert (text("seconds"), text("sessions")) == ("4:00:00", "3")
    QApplication.processEvents()
    tick = box.findChild(QCheckBox, f"pg_totals_tick_{ids['=Reading']}")
    click(tick)
    assert (text("seconds"), text("sessions"), text("timers"), text("earnings")) == ("1:00:00", "1", "1", "—")

    out = tmp_path / "out.csv"
    monkeypatch.setattr(blocks, "save_path", lambda _parent, suggested: str(out))
    click(box.findChild(QPushButton, "pg_totals_export"))
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "project,start,end,duration_hours,hourly_rate,currency,earned"
    assert lines[1].startswith("'=Reading,") and lines[-1].startswith("TOTAL,,,1.0000")


def test_the_mac_and_the_phone_draw_timer_from_its_description(qapp):
    """Retired 2026-12-02: the window builds the timer panel like any other
    (`feature.panel().create`), a TabPanel over the shipped description."""
    import pathlib

    from assistant.features import registry
    from assistant.playground import catalog
    feature = next(f for f in registry.all_features() if f.name == "timer")
    panel = feature.panel().create(None, config=None, dark=False)
    assert isinstance(panel, TabPanel) and panel.feature_name == "timer"
    assert "timer" in catalog.RETIRED and catalog.builtin("timer") is not None
    root = pathlib.Path(__file__).resolve().parents[2]
    assert not (root / "assistant/calendar_ui/timer_view.py").exists()
    ios = root / "MACalendar-iOS/MACalendar-iOS"
    assert not (ios / "Features/Timer").exists()
    assert 'AnyView(PlaygroundTabView(name: "timer"))' in (ios / "Features/FeatureRegistry.swift").read_text()
    retired = (ios / "Features/Playground/PlaygroundStore.swift").read_text().split("static let retired")[1]
    assert '"timer"' in retired.split("\n")[0]


def test_archived_folds_and_the_counter_buttons_are_big(qapp, api, tabs):
    from PyQt6.QtWidgets import QToolButton
    tabs.act("timer", "counter.create", {"title": "Rides"})
    p = TabPanel("timer", "Timer", tabs, sync=True)
    p.resize(700, 900)
    p.show()
    p.reload()
    qapp.processEvents()
    fold = p.findChild(QToolButton, "pg_fold_archived_head")
    assert fold is not None and not fold.isChecked()                    # starts folded
    archived = p._sections["archived_head"]
    assert archived and all(w.isHidden() for w in archived)
    # its Timers and Counters sub headings are inside the fold, not the end of it (2026-12-05)
    subs = [w for w in archived if w.findChild(QLabel, "pg_subheading") is not None]
    assert [w.findChild(QLabel, "pg_subheading").text() for w in subs] == ["Timers", "Counters"]
    assert len(archived) == 4
    click(fold)
    qapp.processEvents()
    assert not any(w.isHidden() for w in archived)
    p.reload()                                                          # the choice survives a redraw
    qapp.processEvents()
    assert not any(w.isHidden() for w in p._sections["archived_head"])
    plus = p.findChild(QPushButton, "pg_card_counter.add")
    assert plus.minimumWidth() >= 56 and plus.minimumHeight() >= 40


def test_a_colour_is_a_classic_swatch_or_any_shade(qapp, monkeypatch):
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QColorDialog

    from assistant.calendar_ui.playground.blocks import ColourInput, field_input, input_value, set_input
    w = field_input({"type": "colour", "presets": {"red": "#c62828", "teal": "#00897b"}})
    assert isinstance(w, ColourInput) and input_value(w) == ""
    w.show()
    click(w.swatches["#00897b"])
    assert input_value(w) == "#00897b" and w.swatches["#00897b"].isChecked()
    monkeypatch.setattr(QColorDialog, "getColor", lambda *a, **k: QColor("#123abc"))
    click(w.custom)
    assert input_value(w) == "#123abc" and "123abc" in w.custom.text()
    set_input(w, "not a colour")
    assert input_value(w) == ""
