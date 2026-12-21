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


def _cleaned(text: str) -> str:
    """JSON as it arrives from a paste: a ```json fence from a chat answer
    taken off, and curly quotes (a phone's typing) made straight."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    return t.translate({0x201C: '"', 0x201D: '"', 0x2018: "'", 0x2019: "'"})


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
        doc = json.loads(_cleaned(raw.decode("utf-8-sig")))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return _err("the file is not valid JSON", 400)
    doc, ignored = schema.forgive(doc)          # other names and shapes, brought to the format
    try:
        out = apply.run(doc)
        if ignored:
            out["ignored_fields"] = ignored        # named back, so a typo is seen, not silently lost
        return jsonify(out)
    except ValueError as e:                     # refused as a whole; messages are fixed text
        return _err(str(e), 400)


@blueprint.post("/upload/draft")
def upload_draft():
    """Draft with AI (T24): `{text}` -> `{json, problems, ignored, warnings,
    count}`. One model call writes a file from the words; NOTHING is written
    to the calendar — the person reads it and presses Upload, which checks
    it as strictly as any file."""
    from assistant import model_protocol
    from assistant.api.server import load_config
    from assistant.exceptions import AssistantError
    from assistant.upload import draft

    body = request.get_json(silent=True) or {}
    text = body.get("text")
    if not isinstance(text, str):
        return _err("write what to add first", 400)
    try:
        from assistant.actions.calendar import categories as _cat
        names = [c["name"] for c in _cat.all_categories() if c.get("name")]
    except Exception:
        names = []                              # a draft without them still works
    try:
        with model_protocol.serving(body.get("source") or "mac"):
            return jsonify(draft.draft(text, load_config(), categories=names))
    except ValueError as e:                     # fixed text: empty or too long
        return _err(str(e), 400)
    except AssistantError:
        return _err("the model is not answering; try again in a moment", 503)


@blueprint.get("/upload/format")
def upload_format():
    """The format, word for word, for the phone's "Copy format" button."""
    return jsonify({"format": schema.FORMAT_PATH.read_text(encoding="utf-8")})


def register(app) -> None:
    """The one line `server.py` calls."""
    app.register_blueprint(blueprint)
