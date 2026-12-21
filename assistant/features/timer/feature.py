"""Timer — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class TimerFeature(Feature):
    """Multi-project work tracking, earnings and counters."""

    name = "timer"
    label = "MACTimer"
    icon = "timer"
    mac_icon = "stopwatch"
    order = 40
    pinned = False
    default_visible = True

    def panel(self):
        # Drawn from its shipped description (T9: the hand-built TimerView
        # retired 2026-12-02). Imported here, not at module scope: the API
        # server builds this registry and has no display.
        from assistant.calendar_ui.playground.panel import described
        return described(self.name, self.label)

    def blueprint(self):
        from assistant.features.timer.routes import blueprint
        return blueprint
