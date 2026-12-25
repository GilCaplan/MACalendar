"""Translate's HTTP surface: `/translate*`.

HTTP only — routes, request shapes, files. The translating is in `chain.py`
and runs in `jobs.Worker`, never in a request (CLAUDE.md).

| Route | What |
|---|---|
| `GET /translate/options` | the languages, directions, fonts and sizes to choose from; `defaults` = the usual look, `usual` = its direction and output |
| `GET /translate/usual` | what every new translation starts with: `defaults` (fonts, size, signatures, names), `src`, `tgt`, `out` |
| `PUT /translate/usual` | `{fonts?, size?, signatures?, names?, src?, tgt?, out?}`: change it, for every screen |
| `POST /translate/jobs` | multipart `file` (+ `src`, `tgt`, `out`: same/pdf/docx/txt, `fonts`: JSON `{"he": "david"}`, `size`, `signatures`: keep/remove, `names`: keep/target, `start`: 0 keeps it a draft) -> 202 `{id}` |
| `PATCH /translate/jobs/<id>` | `{fonts?: {lang: font}, size?, signatures?, names?, out?}`: the same translation, set again in another look or kind of file; `{parts: [{id, pages}]}`: its documents in this order, with these pages (from 0; null = all); `{name}` |
| `GET /translate/jobs/<id>/parts` | its documents, each with its page count |
| `POST /translate/jobs/<id>/parts` | multipart `file`: one more document in the project |
| `GET /translate/jobs/<id>/parts/<part>/page/<n>` | one page of one document as PNG |
| `POST /translate/jobs/<id>/start` | `{src?, tgt?, out?, fonts?, size?, signatures?, names?, join?}` -> 202 `{jobs}`: translate it; `join: false` makes each document its own |
| `GET /translate/jobs` | every job, newest first |
| `GET /translate/jobs/<id>` | one job: status, progress, what was flagged |
| `DELETE /translate/jobs/<id>` | remove a job and its files |
| `GET /translate/jobs/<id>/result` | the translated file |
| `GET /translate/jobs/<id>/segments` | each sentence and its translation, `check`: what a check found, in words, and its `trail`: how it got it (`trail.py`) |
| `PATCH /translate/jobs/<id>/terms` | `{short, meaning}`: what an abbreviation stands for here; its sentences are translated again |
| `PATCH /translate/jobs/<id>/segments/<i>` | `{text}`: your own translation; `{place}`: `left`, `centre`, `right` or `auto`, where it stands on a page (a PDF, scan or picture); the file is re-rendered |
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

from assistant.features.translate import checks, languages, projects
from assistant.features.translate.convert import OUT_FORMATS, allowed_outputs
from assistant.features.translate.errors import JobError
from assistant.features.translate.formats import image
from assistant.features.translate.jobs import Worker
from assistant.features.translate.store import JobStore
from assistant.features.translate.style import Style

blueprint = Blueprint("translate", __name__)

# This tab's own file, per user. `MACALENDAR_TRANSLATE` is redirected by tests/conftest.py
# and scratch_env.STORES, so a suite or a board never writes the real one.
DEFAULT_PATH = os.path.expanduser("~/.assistant_tools/translations.db")
MAX_TEXT = 5000
MIME = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", **image.MIME}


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
    return _bad(str(e), e.code)


def _lang(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    if v in ("", "auto"):
        return None
    offered = _offered(_store())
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
    was = Style.chosen(base["fonts"], base["size"], base["signatures"], base.get("names")) \
        if base else _usual_style(_store())
    try:
        return was.over(fonts, got.get("size"), got.get("signatures"), got.get("names"))
    except ValueError as e:
        raise JobError(str(e)) from e


def _usual_style(store: JobStore) -> Style:
    """config.yaml's look with the usual choices over it; a font no longer
    offered falls back to config's."""
    saved, look = store.usual(), Style.of(_cfg())
    try:
        return look.over(saved.get("fonts"), saved.get("size"), saved.get("signatures"), saved.get("names"))
    except (ValueError, TypeError):
        return look


def _usual(store: JobStore) -> dict:
    """The usual choices, each one valid today: `defaults` (the look, every
    language's font filled in) and `src`, `tgt`, `out`."""
    saved, look, offered = store.usual(), _usual_style(store), _offered(store)
    src, tgt = (saved.get(k) if saved.get(k) in offered else None for k in ("src", "tgt"))
    return {"defaults": {"fonts": {c: look.font(c) for c in offered}, "size": look.size,
                         "signatures": look.signatures, "names": look.names},
            "src": src, "tgt": tgt if tgt != src else None,
            "out": saved.get("out") if saved.get("out") in OUT_FORMATS else "same"}


@blueprint.get("/translate/options")
def options():
    """What to choose from; `defaults` are the USUAL choices (config.yaml's
    until something is chosen), and `usual` the direction and output."""
    store = _store()
    got, usual = languages.options(_cfg(), store.usual().get("languages")), _usual(store)
    return jsonify({**got, "defaults": usual["defaults"],
                    "usual": {k: usual[k] for k in ("src", "tgt", "out")}})


@blueprint.get("/translate/usual")
def get_usual():
    return jsonify(_usual(_store()))


@blueprint.put("/translate/usual")
def set_usual():
    """`{fonts?, size?, signatures?, names?, src?, tgt?, out?}`: what every new
    translation starts with, on every screen, from now on."""
    store, body = _store(), request.get_json(silent=True) or {}
    look = _style(body)                                   # raises with a sentence; over the usual
    keep = {"fonts": look.fonts, "size": look.size, "signatures": look.signatures, "names": look.names}
    if "src" in body or "tgt" in body:
        src, tgt = _direction(body)
        keep.update(src=src, tgt=tgt)
    if "out" in body:
        if body["out"] not in OUT_FORMATS:
            raise JobError("The output is one of: " + ", ".join(OUT_FORMATS) + ".")
        keep["out"] = body["out"]
    if "languages" in body:
        keep["languages"] = _languages(body["languages"])
    store.set_usual(keep)
    return jsonify(_usual(store))


@blueprint.patch("/translate/jobs/<jid>")
def restyle(jid):
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    body = request.get_json(silent=True) or {}
    if isinstance(body.get("name"), str) and body["name"].strip():
        store.update(jid, name=_filename(body["name"]))
    if "parts" in body:
        _not_running(j)
        projects.arrange(store, jid, body["parts"], _cfg().translate.soffice)
    if {"fonts", "size", "signatures", "names", "out"} & set(body):
        look, j = _style(body, j["style"]), store.get(jid)
        out = _output(body, projects.format_of(j)) if "out" in body else j["out_fmt"]
        if j["status"] == "draft":
            store.set_style(jid, look)
        else:
            store.restyle(jid, look, out)
            _worker(store).poke()
    return jsonify({"job": store.get(jid)})


def _offered(store: JobStore) -> tuple[str, ...]:
    """The languages this person translates between: picked in the app, else config.yaml's."""
    return languages.active(_cfg(), store.usual().get("languages"))


def _languages(codes) -> list[str]:
    """Two or more of the languages that may be picked, in order, or a sentence why not."""
    if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
        raise JobError("languages is a list of language codes.")
    picked = list(dict.fromkeys(c.strip().lower() for c in codes))
    wrong = [c for c in picked if c not in languages.offered()]
    if wrong:
        raise JobError("These can be picked: " + ", ".join(f"{languages.name(c)} ({c})" for c in languages.offered()) + ".")
    if len(picked) < 2:
        raise JobError("Pick at least two languages to translate between.")
    return picked


def _filename(name: str) -> str:
    return re.sub(r"[\\/\x00-\x1f]", "_", name).strip()[:200]


def _not_running(j: dict) -> None:
    if j["status"] in ("queued", "running"):
        raise JobError("It is being translated now. Change its documents when it has finished.")


def _document() -> tuple[str, bytes, str]:
    """The uploaded file: (name, bytes, format), or a sentence saying why not."""
    from assistant.features.translate.detect import detect_format
    f = request.files.get("file")
    if f is None:
        raise JobError("Attach the document as `file`.")
    data = f.read()
    limit = _cfg().translate.max_upload_mb
    if len(data) > limit * 1024 * 1024:
        raise JobError(f"The file is larger than {limit} MB.", 413)
    if not data:
        raise JobError("The file is empty.")
    fmt = detect_format(data)
    if fmt in ("unknown", "html", "srt"):
        raise JobError("This kind of file cannot be translated yet: try PDF, Word, "
                       "PowerPoint, Excel, plain text or a picture (PNG, JPEG, HEIC).", 415)
    return _filename(f.filename or f"document.{fmt}"), data, fmt


def _direction(got) -> tuple[str | None, str | None]:
    src, tgt = _lang(got.get("src")), _lang(got.get("tgt"))
    if src and tgt and src == tgt:
        raise JobError("Pick two different languages.")
    return src, tgt


def _output(got, fmt: str) -> str:
    out = got.get("out") or "same"
    if out not in allowed_outputs(fmt):
        names = {"same": "the same kind of file", "pdf": "PDF", "docx": "Word", "txt": "text",
                 "png": "a PNG picture", "jpg": "a JPEG picture"}
        raise JobError(f"A {fmt.upper()} file can come back as "
                       + ", ".join(names[o] for o in allowed_outputs(fmt) if o in names) + ".")
    return out


@blueprint.post("/translate/jobs")
def create_job():
    name, data, fmt = _document()
    draft = request.form.get("start", "1") in ("0", "false")
    src, tgt = _direction(request.form)
    out = "same" if draft else _output(request.form, fmt)          # a draft's is chosen when it starts
    store = _store()
    jid = store.create(name, data, fmt, out, src, tgt, _style(request.form), status="draft" if draft else "queued")
    if not draft:
        _worker(store).poke()
    return jsonify({"id": jid, "job": store.get(jid)}), 202


@blueprint.get("/translate/jobs/<jid>/parts")
def list_parts(jid):
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    return jsonify({"parts": projects.described(store, jid, _cfg().translate.soffice)})


@blueprint.post("/translate/jobs/<jid>/parts")
def add_part(jid):
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    _not_running(j)
    projects.add(store, jid, *_document())
    names = [p["name"] for p in projects.parts(store.get(jid))]
    if j["name"] == projects.project_name(names[:-1]):              # not renamed by hand
        store.update(jid, name=projects.project_name(names))
    return jsonify({"job": store.get(jid)}), 201


@blueprint.get("/translate/jobs/<jid>/parts/<int:part>/page/<int:n>")
def part_page(jid, part, n):
    from assistant.features.translate.convert import render_page
    store = _store()
    j = store.get(jid)
    p = next((p for p in projects.parts(j) if p["id"] == part), None) if j else None
    if p is None:
        return _bad("No such document.", 404)
    png, pages = render_page(projects.part_pdf(store, jid, p, _cfg().translate.soffice), n, _width(160))
    return Response(png, mimetype="image/png", headers={"X-Pages": str(pages)})


@blueprint.post("/translate/jobs/<jid>/start")
def start(jid):
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    _not_running(j)
    body = request.get_json(silent=True) or {}
    src, tgt = _direction(body)
    join = body.get("join", True) or len(projects.parts(j)) == 1
    if join:
        kinds = [projects.format_of(j)]
    else:
        kinds = [p["fmt"] if p["pages"] is None else "pdf" for p in projects.parts(j)]
    out = [_output(body, k) for k in kinds][0]                     # refused before anything changes
    look = _style(body, j["style"])
    store.update(jid, src=src or "", tgt=tgt or "", out_fmt=out)
    store.set_style(jid, look)
    ids = [jid] if join else projects.split(store, jid)
    for i in ids:
        store.update(i, status="queued", error="", attempts=0, done=0, total=0)
    _worker(store).poke()
    return jsonify({"jobs": [store.get(i) for i in ids]}), 202


@blueprint.post("/translate/jobs/<jid>/retry")
def retry(jid):
    """Try a failed translation again, with everything as it was."""
    store = _store()
    j = store.get(jid)
    if j is None:
        return _bad("No such translation.", 404)
    if not store.retry(jid):
        return _bad("Only a translation that failed can be tried again.", 409)
    _worker(store).poke()
    return jsonify({"job": store.get(jid)}), 202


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
    found = [{**s, "check": checks.in_words(s["problems"])} for s in store.segments(jid)]
    return jsonify({"segments": found, "placeable": projects.placeable(store.get(jid))})


@blueprint.patch("/translate/jobs/<jid>/terms")
def set_meaning(jid):
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    body = request.get_json(silent=True) or {}
    short, meaning = body.get("short"), body.get("meaning")
    if not isinstance(short, str) or not isinstance(meaning, str) or len(meaning) > 120:
        return _bad("Send the abbreviation as `short` and what it stands for as `meaning`.")
    store.set_meaning(jid, short, meaning)
    _worker(store).poke()
    return jsonify({"job": store.get(jid)})


PLACE_NAMES = {"left": "L", "centre": "C", "center": "C", "right": "R", "auto": "", "": "",
               "l": "L", "c": "C", "r": "R"}


@blueprint.patch("/translate/jobs/<jid>/segments/<int:i>")
def edit_segment(jid, i):
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    body = request.get_json(silent=True) or {}
    if "place" in body:
        place = PLACE_NAMES.get(str(body["place"]).lower())
        if place is None:
            return _bad("`place` is left, centre, right or auto.")
        store.place_segment(jid, i, place)
        if "text" not in body:
            _worker(store).poke()
            return jsonify({"job": store.get(jid)})
    text = body.get("text", "")
    if not isinstance(text, str) or not text.strip():
        return _bad("Send the new translation as `text`.")
    store.edit_segment(jid, i, text)
    _worker(store).poke()
    return jsonify({"job": store.get(jid)})


def _width(usual: int) -> int:
    """How wide to draw a page: as wide as 4,000 dots, to look at it closely."""
    return max(80, min(4000, request.args.get("width", usual, type=int)))


@blueprint.get("/translate/jobs/<jid>/page/<int:n>")
def page(jid, n):
    from assistant.features.translate.convert import preview_pdf, render_page
    store = _store()
    if store.get(jid) is None:
        return _bad("No such translation.", 404)
    side = request.args.get("side", "result")
    if side not in ("source", "result"):
        return _bad("side is 'source' or 'result'.")
    png, pages = render_page(preview_pdf(store, jid, side, _cfg().translate.soffice), n, _width(900))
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
    return {"job": j, "text": projects.part_path(store, j["id"], projects.parts(j)[0]).read_text(encoding="utf-8"),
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
