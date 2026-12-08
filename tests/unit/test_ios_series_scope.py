"""The phone's series picker (TASKS 71, DEVQA Q98), held without building
Swift: the same four choices as the Mac's, sent in the hub's words."""
from __future__ import annotations

from assistant.features.calendar.routes import SCOPES
from tests.unit._ios_sources import ios_source


def test_the_four_choices_are_offered():
    src = ios_source("SeriesScopeSheet.swift")
    for label in ("Just this one", "This one and the ones before it",
                  "This one and the ones after it", "The whole series"):
        assert label in src


def test_every_scope_the_phone_sends_is_one_the_hub_takes():
    src = ios_source("SeriesScopeSheet.swift")
    sent = {"this", "range", "all"}
    for s in sent:
        assert f'scope: "{s}"' in src
    assert sent <= set(SCOPES) | {"future"}


def test_the_dates_stay_inside_the_series():
    src = ios_source("SeriesScopeSheet.swift")
    assert "in: first...day" in src and "in: day...last" in src


def test_an_edit_of_one_event_of_a_series_asks_first():
    src = ios_source("EventDetailView.swift")
    assert "!event.recurrence.isEmpty && !ruleChanged && chosenSpan == nil" in src
    assert "scopeAsk = .change" in src and "scopeAsk = .delete" in src


def test_part_of_a_series_sends_only_what_may_differ():
    """The hub refuses anything else for a range (db.RANGE_FIELDS)."""
    from assistant.db.events import EventsMixin
    allowed = set(getattr(EventsMixin, "RANGE_FIELDS", ())) | {"reminder_minutes"}
    src = ios_source("EventDetailView.swift")
    line = src[src.index("static let partFields"):src.index("]", src.index("static let partFields"))]
    fields = {w.strip(' "\n') for w in line.split("[", 1)[1].split(",")}
    assert fields <= allowed, fields - allowed


def test_delete_sends_the_span():
    src = ios_source("APIClient.swift")
    assert "func deleteSeries(id: Int, span: SeriesScopeSheet.Span)" in src
    assert 'var q = "?scope=\\(span.scope)"' in src


def test_the_phone_moves_where_a_series_starts():
    """Gil, 2026-12-05: a series that starts in January, moved to tomorrow in
    the app. Earlier is sent at once; later (which removes events) asks first."""
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[2]
           / "MACalendar-iOS/MACalendar-iOS/Features/Calendar/EventDetailView.swift").read_text(encoding="utf-8")
    # a Starts row inside the Repeats section since 2026-12-08 (it was a section of its own)
    assert "starts: startsRow" in src and '"series-start-picker"' in src
    assert 'fields: ["series_start": ISO8601DateFormatter.yyyyMMdd.string(from: day)]' in src
    assert "if pick < first { moveStart(pick) } else { askMoveStart = true }" in src
    assert 'Button("Remove them", role: .destructive)' in src
