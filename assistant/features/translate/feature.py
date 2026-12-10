"""Translate — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class TranslateFeature(Feature):
    """TODO: one line on what this tab is for."""

    name = "translate"
    label = "Translate"
    icon = "character.book.closed"
    mac_icon = "list"
    order = 55
    pinned = False
    default_visible = True

    def panel(self):
        # Imported lazily: the API server builds this registry with no display.
        from assistant.calendar_ui.translate_view import TranslateView
        return TranslateView

    def blueprint(self):
        from assistant.features.translate.routes import blueprint
        return blueprint
