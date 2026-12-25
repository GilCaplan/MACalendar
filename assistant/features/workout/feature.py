"""Workout — declared once, read by the registry and both clients."""

from __future__ import annotations

from assistant.features.base import Feature


class WorkoutFeature(Feature):
    """Templates, live sessions and history."""

    name = "workout"
    label = "MACWorkout"
    icon = "figure.strengthtraining.traditional"
    mac_icon = "dumbbell"
    order = 30
    pinned = False
    default_visible = True

    def panel(self):
        # Drawn from its shipped description (playground/builtin/workout.json;
        # the hand-built WorkoutView retired 2026-12-24). The phone keeps its own
        # screens: a live session runs with no Mac (its WorkoutStore). Imported
        # here, not at module scope: the API server builds this registry and has
        # no display.
        from assistant.calendar_ui.playground.panel import described
        return described(self.name, self.label)

    def blueprint(self):
        from assistant.features.workout.routes import blueprint
        return blueprint
