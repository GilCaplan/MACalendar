"""`notifications.shared_with_mine` (Gil, 2026-12-24: "it shows as a normal
event in my calendar, and not only separately"): off by default; on, what is
shared or linked sits among the person's own events on every surface, still
saying whose, with no Shared section — whatever the per-surface switches say.
Invented calendars only."""
from __future__ import annotations

import datetime as dt

from assistant import notifier, notify
from assistant.config import NotificationsConfig
from assistant.users import sharing
from tests.unit._ios_sources import ios_source
from tests.unit.test_linked_calendar_notifies_as_shared import DAY, _Db

SHARED = ([{"id": 9, "title": "Choir", "start_time": "18:00", "end_time": "19:00",
            "shared": True, "owner_name": "Dana", "owner_id": "dana"}],
          [{"id": 7, "title": "Bring chairs", "due_date": DAY.isoformat(),
            "shared": True, "owner_name": "Dana"}])


def _cfg(**on):
    return NotificationsConfig(respect_observance=False, **on)


def test_off_by_default():
    assert NotificationsConfig().shared_with_mine is False


def test_the_day_panel_lists_them_with_mine_and_has_no_shared_section():
    off = notify.build_digest(DAY, _cfg(shared_day_panel=True), _Db(), SHARED)
    assert "Shared\n" in off["body"] and "Choir" not in [e["title"] for e in off["events"]]

    on = notify.build_digest(DAY, _cfg(shared_with_mine=True), _Db(), SHARED)
    assert "Shared" not in on["body"] and "shared" not in on["title"]
    lines = on["body"].split("\n")
    assert "9:00 AM  Standup · Team" in lines and "6:00 PM  Choir · Dana" in lines
    assert "Bring chairs · Dana" in lines
    assert on["title"].endswith("4 events · 1 task")
    assert {"Dentist", "Standup", "Lunch", "Choir"} == {e["title"] for e in on["events"]}


def test_reminders_ring_as_mine_not_in_the_shared_group():
    cfg = _cfg(pre_event=True, default_lead_minutes=15, shared_with_mine=True)
    rows = {r["title"]: r for r in notify.annotate(_Db().get_events_for_day(DAY), cfg)}
    assert rows["Standup"]["notify_at"] and "notify_group" not in rows["Standup"]


def test_the_banner_loop_takes_them_without_the_reminder_switch(monkeypatch):
    asked: list[str] = []
    monkeypatch.setattr(notifier, "_consider_digest", lambda *a, **k: None)
    monkeypatch.setattr(notifier, "_consider", lambda db, cfg, e, *a, **k: asked.append(e["title"]))
    now = dt.datetime.combine(DAY, dt.time(8, 45))
    notifier._tick(_Db(), _cfg(pre_event=True, shared_with_mine=True), now, now)
    assert asked == ["Dentist", "Lunch", "Standup · Team"]


def test_it_opens_every_surface_to_people_who_share(monkeypatch):
    monkeypatch.setattr(sharing, "active", lambda: True)
    monkeypatch.setattr(sharing.registry, "user_ids", lambda: ["gil", "dana"])
    monkeypatch.setattr(sharing.registry, "shares_in", lambda viewer: [{"owner": "dana"}])
    for surface in sharing.NOTIFY_SURFACES:
        assert sharing.notify_owners("gil", surface, _cfg()) == ["gil"] or surface == "lock_screen"
        assert sharing.notify_owners("gil", surface, _cfg(shared_with_mine=True)) == ["gil", "dana"]


def test_the_phone_follows_the_same_switch():
    store, card = ios_source("LocalStore.swift"), ios_source("LiveActivityManager.swift")
    assert "LiveActivityManager.sharedWithMine ? events : ownEvents().filter { !$0.isLinked }" in store
    assert "LiveActivityManager.sharedWithMine ? [] :" in store
    assert 'static let withMineKey = "sharedWithMine"' in card
    models, settings = ios_source("Models.swift"), ios_source("SettingsView.swift")
    assert 'case sharedWithMine     = "shared_with_mine"' in models
    assert '"shared_with_mine": on' in settings
