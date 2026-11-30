"""The Account tab's own routes. Account's other routes (sign-in, people,
sharing) belong to the users surface (`assistant/users/routes.py`); History
is this tab's, so it ships here (features/CONVENTION.md).

    GET /history?days=30&limit=200&type=voice|text|prompt|manual|upload

The signed-in person's own History only: the command memory and the offline
log are both resolved per user, and the request is already bound to its user
by `users.routes.bind_request_user`.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from assistant.features.account import activity, history

blueprint = Blueprint("account", __name__)
# What is done by hand or by upload is recorded as it happens (TASKS 63d):
# app-wide request hooks, shipped with the tab whose History shows them.
activity.install(blueprint)


def _int_arg(name: str, default: int) -> int:
    try:
        return int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default


@blueprint.get("/history")
def history_list():
    kind = request.args.get("type") or None
    if kind is not None and kind not in history.TYPES:
        return jsonify({"error": "type must be one of " + "|".join(history.TYPES),
                        "code": 400}), 400
    return jsonify({"entries": history.entries(days=_int_arg("days", 30),
                                               limit=_int_arg("limit", 200), kind=kind)})
