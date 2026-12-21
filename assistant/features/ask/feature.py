"""Ask — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class AskFeature(Feature):
    """A conversation with the model about your own calendar, to-dos and
    time (T25). It reads through a few typed, read-only tools, per the tabs
    you let it see, and changes nothing itself: a change it suggests is a
    button that sends the command to the engine. Drawn from its shipped
    description (`playground/builtin/ask.json`, one `chat` block), so the
    tab is data on both platforms; the brain behind it is `chat.py`."""

    name = "ask"
    label = "MAChatbot"
    icon = "bubble.left.and.text.bubble.right"
    mac_icon = "help_circle"
    order = 65
    pinned = False
    default_visible = True

    def panel(self):
        # imported here: the API server builds this registry and has no display
        from assistant.calendar_ui.playground.panel import described
        return described(self.name, self.label)

    def blueprint(self):
        from assistant.features.ask.routes import blueprint
        return blueprint
