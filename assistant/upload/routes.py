"""POST /upload — events and to-dos from a JSON file (TASKS 68).

HTTP only: size check, parse, hand to `apply.run`, answer. The caller's own
store is written, because the request is already bound to its user by
`users.routes.bind_request_user`, and the device token/API key guard runs
before this like every route. The format is `assistant/upload/FORMAT.md`.

It bypasses the engine on purpose: the input is already structured, not an
utterance, so nothing is parsed or interpreted — a title that reads like a
command is stored as a title.
"""
from __future__ import annotations

import json

from flask import Blueprint, jsonify, request

from assistant.upload import apply, schema

blueprint = Blueprint("upload", __name__)


def _err(msg: str, code: int):
    return jsonify({"error": msg, "code": code}), code


@blueprint.post("/upload")
def upload():
    if (request.content_length or 0) > schema.MAX_BODY_BYTES:
        return _err(f"the file is larger than {schema.MAX_BODY_BYTES // 1024} KB", 413)
    f = request.files.get("file")
    raw = f.read(schema.MAX_BODY_BYTES + 1) if f is not None else request.get_data(
        cache=False)[:schema.MAX_BODY_BYTES + 1]
    if len(raw) > schema.MAX_BODY_BYTES:
        return _err(f"the file is larger than {schema.MAX_BODY_BYTES // 1024} KB", 413)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return _err("the file is not valid JSON", 400)
    try:
        return jsonify(apply.run(doc))
    except ValueError as e:                     # refused as a whole; messages are fixed text
        return _err(str(e), 400)


@blueprint.get("/upload/format")
def upload_format():
    """The format, word for word, for the phone's "Copy format" button."""
    return jsonify({"format": schema.FORMAT_PATH.read_text(encoding="utf-8")})


def register(app) -> None:
    """The one line `server.py` calls."""
    app.register_blueprint(blueprint)
