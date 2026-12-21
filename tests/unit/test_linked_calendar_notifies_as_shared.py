"""A calendar linked by its address (a team's) is somebody else's: it notifies
as a shared one (Gil, 2026-12-21: "notifications are still showing shared
calendar"). The switches looked only at other users of the app. Invented
calendars only."""
from __future__ import annotations

import datetime as dt

from assistant import notifier, notify
from assistant.config import NotificationsConfig
from tests.unit._ios_sources import ios_source

DAY = dt.date(2026, 11, 4)                        # a Wednesday


class _Db:
    def __init__(self):
        row = {"date": DAY.isoformat(), "start_time": "09:00", "end_time": "10:00"}
        self.rows = [
            {**row, "id": 1, "title": "Dentist", "source": "local", "external_source": ""},
            {**row, "id": 2, "title": "Standup", "source": "ics", "external_source": "ics:4"},
            {**row, "id": 3, "title": "Lunch", "source": "google", "external_source": "google"},
        ]

    def get_events_for_day(self, day):
        return [dict(r) for r in self.rows] if day == DAY else []

    def get_todos(self, **_k):
        return []

    def get_calendar_sources(self):
        return [{"id": 4, "label": "Team"}]


def _cfg(**on):
    return NotificationsConfig(respect_observance=False, **on)


def test_the_day_panel_leaves_it_out_until_its_switch_is_on():
    off = notify.build_digest(DAY, _cfg(), _Db())
    assert "Dentist" in off["body"] and "Lunch" in off["body"] and "Standup" not in off["body"]
    on = notify.build_digest(DAY, _cfg(shared_day_panel=True), _Db())
    own, _, shared = on["body"].partition("Shared\n")
    assert "Standup" not in own and "Standup · Team" in shared and on["title"].endswith("1 shared")
    assert [e["owner_name"] for e in on["shared"]["events"]] == ["Team"]


def test_a_reminder_only_with_its_switch_and_in_the_shared_group():
    def rows(**on):
        cfg = _cfg(pre_event=True, default_lead_minutes=15, **on)
        return {r["title"]: r for r in notify.annotate(_Db().get_events_for_day(DAY), cfg)}
    off = rows()
    assert off["Standup"]["notify_at"] is None and off["Standup"]["notify_suppressed_reason"] == "shared"
    assert off["Dentist"]["notify_at"] and off["Lunch"]["notify_at"]
    on = rows(shared_reminders=True)
    assert on["Standup"]["notify_at"] and on["Standup"]["notify_group"] == "shared"
    assert "notify_group" not in on["Dentist"]


def test_the_banner_loop_follows_the_same_switch(monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(notifier, "_consider_digest", lambda *a, **k: None)
    monkeypatch.setattr(notifier, "_consider", lambda db, cfg, e, *a, **k: asked.append(e["title"]))
    now = dt.datetime.combine(DAY, dt.time(8, 45))
    for on, want in ((False, ["Dentist", "Lunch"]), (True, ["Dentist", "Lunch", "Standup · Team"])):
        asked.clear()
        notifier._tick(_Db(), _cfg(pre_event=True, shared_reminders=on), now, now)
        assert asked == want


def test_the_phones_card_and_widget_keep_it_apart():
    store, card = ios_source("LocalStore.swift"), ios_source("LiveActivityManager.swift")
    assert "ownEvents().filter { !$0.isLinked }" in store
    assert "$0.shared == true || $0.isLinked" in store
    assert "events: notifyingEvents()" in store
    assert "events: LocalStore.shared.notifyingEvents()" in card
    # it can still be edited by voice with no Mac, so the reader keeps the whole calendar
    assert "LocalStore.shared.ownEvents()" in ios_source("LocalCommand.swift")
