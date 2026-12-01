"""The phone's Settings ▸ Tasks: the second-tag switch and how sure it must be
(DEVQA Q100), mirroring the Mac's page and the server's `todo` settings.
CI has no Xcode: this reads the Swift; the Mac builds it."""
from __future__ import annotations

import pathlib

IOS = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS" / "MACalendar-iOS"


def _read(rel):
    return (IOS / rel).read_text(encoding="utf-8")


def test_the_switch_and_threshold_sit_together_and_are_shared():
    s = _read("Views/SettingsView.swift")
    page = s[s.index("private var tasksPage"):s.index("private var eventsPage")]
    assert "Add a second tag when another one fits on its own" in page
    assert "How sure it must be" in page and ".disabled(!settings.secondTag)" in page
    assert '["todo": ["second_tag": v]]' in page
    assert '["todo": ["second_tag_threshold": Double(v) / 100]]' in page
    assert 'row("Tasks", "checklist", .blue, tasksSummary) { tasksPage }' in s
    assert '("Second tag", .tasks,' in s, "findable in settings search"


def test_the_phone_adopts_the_servers_values_and_defaults_off_at_60():
    a = _read("Settings/AppSettings.swift")
    assert 'forKey: "secondTag") as? Bool ?? false' in a and 'forKey: "secondTagPercent") as? Int ?? 60' in a
    c = _read("API/APIClient.swift")
    assert 'case secondTag = "second_tag"' in c and 'case secondTagThreshold = "second_tag_threshold"' in c
