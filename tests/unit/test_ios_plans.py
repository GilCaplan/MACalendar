"""Saved plans on the phone (local plan T17), mirroring the Mac's screen.
CI has no Xcode: this reads the Swift; the Mac builds it."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2] / "MACalendar-iOS"
IOS = ROOT / "MACalendar-iOS"


def test_the_screen_lists_edits_imports_previews_and_applies():
    src = (IOS / "Features/Calendar/PlansView.swift").read_text(encoding="utf-8")
    for call in ('"/plans"', '"/plans/\\(id)/preview"', '"/plans/\\(id)/apply"',
                 '"/plans/applications"', '"also_current"', '"/plans/capture"',
                 'This week as a plan'):
        assert call in src, call
    assert "Import JSON…" in src and "Copy as JSON" in src
    assert "if plan.currentUse != nil {" in src, "the current-week switch only when it applies"
    assert 'Picker("Starts on"' in src and '"Starts on day' in src, "the cycle's start day"


def test_it_opens_from_the_calendar_and_is_in_the_project():
    tab = (IOS / "Features/Calendar/CalendarTabView.swift").read_text(encoding="utf-8")
    assert ".sheet(isPresented: $showPlans) { PlansView()" in tab
    proj = (ROOT / "MACalendar-iOS.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    assert "PlansView.swift" in proj
