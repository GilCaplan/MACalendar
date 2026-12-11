"""Translate's HTTP surface: `/translate*`.

HTTP only — routes, request shapes, files. The translating is in `chain.py`
and runs in `jobs.Worker`, never in a request (CLAUDE.md).

| Route | What |
|---|---|
| `GET /translate/options` | the languages, directions, fonts and sizes to choose from, and the defaults |
| `POST /translate/jobs` | multipart `file` (+ `src`, `tgt`, `out`: same/pdf/docx/txt, `fonts`: JSON `{"he": "david"}`, `size`) -> 202 `{id}` |
| `PATCH /translate/jobs/<id>` | `{fonts?: {lang: font}, size?}`: the same translation, set again in another look |
| `GET /translate/jobs` | every job, newest first |
| `GET /translate/jobs/<id>` | one job: status, progress, what was flagged |
| `DELETE /translate/jobs/<id>` | remove a job and its files |
| `GET /translate/jobs/<id>/result` | the translated file |
| `GET /translate/jobs/<id>/segments` | each sentence and its translation |
| `PATCH /translate/jobs/<id>/segments/<i>` | `{text}`: your own translation; the file is re-rendered |
| `GET /translate/jobs/<id>/page/<n>?side=source|result` | one page as PNG, `X-Pages` = page count |
| `POST /translate/text` | `{text, src?, tgt?}` -> 202 `{job, text, translation}`: a job too, in its own lane |
| `GET /translate/text` | the last pasted text, its job and, when done, its translation |

After adding a route, run `python -m scripts.gen_api_reference`.
"""

from __future__ import annotations

import json
import os
import re

from flask import Blueprint, Response, jsonify, request, send_file

from assistant.features.translate import languages
from assistant.features.translate.jobs import JobError, JobStore, Worker, allowed_outputs
from assistant.features.translate.style import Style

blueprint = Blueprint("translate", __name__)

# This tab's own file, per user. `MACALENDAR_TRANSLATE` is redirected by tests/conftest.py
# and scratch_env.STORES, so a suite or a board never writes the real one.
DEFAULT_PATH = os.path.expanduser("~/.assistant_tools/translations.db")
MAX_TEXT = 5000
MIME = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def store_path() -> str:
    from assistant.users import paths
    return paths.resolve(os.environ.get("MACALENDAR_TRANSLATE") or DEFAULT_PATH)


def _cfg():
    from assistant.config import load_config
    return load_config()


def _store() -> JobStore:
    # Built per request: the path resolves through the BOUND user.
    return JobStore(store_path())


def _cache_path(store: JobStore) -> str:
    return str(store.path.with_name("translate_cache.db"))


def _worker(store: JobStore) -> Worker:
    from assistant.features.translate.jobs import make_translator
    cfg = _cfg()
    cache = _cache_path(store)
    return Worker.for_store(store, lambda: make_translator(cfg, cache), cfg)


def _bad(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


@blueprint.errorhandler(JobError)
def _handle(e):
    return _bad(str(e))


def _lang(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    if v in ("", "auto"):
        return None
    offered = languages.active(_cfg())
    if v not in offered:
        raise JobError("Languages here are " + ", ".join(f"{languages.name(c)} ({c})" for c in offered)
                       + ", or leave it on auto.")
    return v


def _style(got, base: dict | None = None) -> Style:
    """The look asked for, over the job's own (or the defaults of config.yaml).
    `fonts` is an object, or the same as JSON text in a form."""
    fonts = got.get("fonts") or {}
    try:
        if isinstance(fonts, str):
            fonts = json.loads(fonts)
        if not isinstance(fonts, dict):
            raise ValueError
    except ValueError:
        raise JobError('Send `fonts` as {"language code": "font"}.') from None
    was = Style.chosen(base["fonts"], base["size"]) if base else Style.of(_cfg())
    try:
        return was.over(fonts, got.get("size"))
    except ValueError as e:
        raise JobError(str(e)) from e


@blueprint.get("/translate/options")
def options():
    return jsonify(languages.options(_cfg()))


@blueprint.patch("/translate/jobs/<jid>")
def restyle(jid):
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    store.restyle(jid, _style(request.get_json(silent=True) or {}, j["style"]))
    _worker(store).poke()
    return jsonify({"job": store.get(jid)})


@blueprint.post("/translate/jobs")
def create_job():
    from assistant.features.translate.detect import detect_format
    f = request.files.get("file")
    if f is None:
        return _bad("Attach the document as `file`.")
    data = f.read()
    limit = _cfg().translate.max_upload_mb
    if len(data) > limit * 1024 * 1024:
        return _bad(f"The file is larger than {limit} MB.", 413)
    if not data:
        return _bad("The file is empty.")
    fmt = detect_format(data)
    if fmt in ("unknown", "html", "srt"):
        return _bad("This kind of file cannot be translated yet: try PDF, Word, "
                    "PowerPoint, Excel or plain text.", 415)
    name = re.sub(r"[\\/\x00-\x1f]", "_", f.filename or f"document.{fmt}")[:200]
    src, tgt = _lang(request.form.get("src")), _lang(request.form.get("tgt"))
    if src and tgt and src == tgt:
        return _bad("Pick two different languages.")
    out = request.form.get("out", "same")
    if out not in allowed_outputs(fmt):
        names = {"same": "the same kind of file", "pdf": "PDF", "docx": "Word", "txt": "text"}
        return _bad(f"A {fmt.upper()} file can come back as "
                    + ", ".join(names[o] for o in allowed_outputs(fmt) if o in names) + ".")
    store = _store()
    jid = store.create(name, data, fmt, out, src, tgt, _style(request.form))
    _worker(store).poke()
    return jsonify({"id": jid, "job": store.get(jid)}), 202


@blueprint.get("/translate/jobs")
def list_jobs():
    return jsonify({"jobs": _store().list()})


@blueprint.get("/translate/jobs/<jid>")
def get_job(jid):
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    if j["status"] in ("queued", "running"):
        _worker(store).poke()                      # a restart left it waiting: pick it up
    return jsonify({"job": j})


@blueprint.delete("/translate/jobs/<jid>")
def delete_job(jid):
    if not _store().delete(jid):
        return _bad("No such translation.", 404)
    return jsonify({"ok": True})


@blueprint.get("/translate/jobs/<jid>/result")
def result(jid):
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    p = store.result_path(jid)
    if p is None:
        return _bad("The translation is not ready yet.", 409)
    stem = os.path.splitext(j["name"])[0]
    return send_file(p, mimetype=MIME.get(j["result_ext"], "application/octet-stream"),
                     as_attachment=True, download_name=f"{stem} ({j['tgt']}).{j['result_ext']}")


@blueprint.get("/translate/jobs/<jid>/segments")
def segments(jid):
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    return jsonify({"segments": store.segments(jid)})


@blueprint.patch("/translate/jobs/<jid>/segments/<int:i>")
def edit_segment(jid, i):
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    text = (request.get_json(silent=True) or {}).get("text", "")
    if not isinstance(text, str) or not text.strip():
        return _bad("Send the new translation as `text`.")
    store.edit_segment(jid, i, text)
    _worker(store).poke()
    return jsonify({"job": store.get(jid)})


@blueprint.get("/translate/jobs/<jid>/page/<int:n>")
def page(jid, n):
    from assistant.features.translate.jobs import preview_pdf, render_page
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    side = request.args.get("side", "result")
    if side not in ("source", "result"):
        return _bad("side is 'source' or 'result'.")
    width = max(200, min(2000, request.args.get("width", 900, type=int)))
    png, pages = render_page(preview_pdf(store, jid, side, _cfg().translate.soffice), n, width)
    return Response(png, mimetype="image/png", headers={"X-Pages": str(pages)})


@blueprint.post("/translate/text")
def translate_text():
    """A pasted text: a background job with a lane of its own. The screen that
    sent it can close; `GET /translate/text` has the answer, on any device."""
    body = request.get_json(silent=True) or {}
    text = body.get("text", "")
    if not isinstance(text, str) or not text.strip():
        return _bad("Send the text to translate as `text`.")
    if len(text) > MAX_TEXT:
        return _bad(f"Up to {MAX_TEXT} characters here; for more, translate it as a file.", 413)
    src, tgt = _lang(body.get("src")), _lang(body.get("tgt"))
    if src and tgt and src == tgt:
        return _bad("Pick two different languages.")
    store = _store()
    jid = store.create_text(text, src, tgt)
    _worker(store).poke()
    return jsonify(_text(store, store.get(jid))), 202


def _text(store: JobStore, j: dict | None) -> dict:
    if j is None:
        return {"job": None, "text": "", "translation": ""}
    done = store.result_path(j["id"]) if j["status"] == "done" else None
    return {"job": j, "text": store.source_path(j["id"]).read_text(encoding="utf-8"),
            "translation": done.read_text(encoding="utf-8") if done else ""}


@blueprint.get("/translate/text")
def latest_text():
    store = _store()
    j = store.latest_text()
    if j and j["status"] in ("queued", "running"):
        _worker(store).poke()
    return jsonify(_text(store, j))


def resume_all() -> int:
    """At startup: go on with what a restart interrupted, for every user. It
    used to wait until somebody opened the tab. Returns how many users had work."""
    from assistant import users
    n = 0
    for uid in users.each_user():
        with users.bind(uid):
            if not os.path.exists(store_path()):
                continue                       # never used: make no file for it
            store = _store()
            if store.next_queued("file") or store.next_queued("text"):
                _worker(store).poke()
                n += 1
    return n
