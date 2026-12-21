"""Translate — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class TranslateFeature(Feature):
    """Translate a document between English and Hebrew and get the same document
    back: PDF, Word, PowerPoint, Excel or text, the layout kept, Hebrew right to
    left. Everything runs on the main computer's own models."""

    name = "translate"
    label = "MACTranslate"
    icon = "character.book.closed"
    mac_icon = "translate"
    order = 55
    pinned = False
    default_visible = True

    def panel(self):
        # Imported lazily: the API server builds this registry with no display.
        from assistant.calendar_ui.translate_view import TranslateView
        return TranslateView

    def start_background(self) -> None:
        from assistant.features.translate.routes import resume_all
        resume_all()

    def blueprint(self):
        from assistant.features.translate.routes import blueprint
        return blueprint
