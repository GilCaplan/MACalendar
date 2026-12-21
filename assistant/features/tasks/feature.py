"""Tasks — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class TasksFeature(Feature):
    """The task list. Pinned for the same reason as the calendar."""

    name = "tasks"
    label = "MACTasks"
    icon = "checklist"
    mac_icon = "clipboard_check"
    order = 10
    pinned = True
    default_visible = True

    def panel(self):
        # Drawn from its shipped description (T9: the hand-built TodoView
        # retired 2026-12-02). Imported here, not at module scope: the API
        # server builds this registry and has no display.
        from assistant.calendar_ui.playground.panel import described
        return described(self.name, self.label)

    def blueprint(self):
        from assistant.features.tasks.routes import blueprint
        return blueprint
