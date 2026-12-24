"""Ranker — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class RankerFeature(Feature):
    """Rank any table by a recipe, narrowed to the numbers read from a picture."""

    name = "ranker"
    label = "MACRanker"
    icon = "list.number"
    mac_icon = "ranking"
    order = 45
    pinned = False
    default_visible = True

    def panel(self):
        # Drawn from its shipped description (playground/builtin/ranker.json;
        # the hand-built RankerView retired 2026-12-24). The phone keeps its own
        # screen: it ranks with no Mac (DEVQA Q90). Imported here, not at module
        # scope: the API server builds this registry and has no display.
        from assistant.calendar_ui.playground.panel import described
        return described(self.name, self.label)

    def blueprint(self):
        from assistant.features.ranker.routes import blueprint
        return blueprint
