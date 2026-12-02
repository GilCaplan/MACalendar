"""Photo Finder's HTTP surface: `/photos*`. HTTP only.

| route | what |
|---|---|
| `GET /photos` | the privacy summary: sources, whether indexing is paused, counts, settings |
| `POST /photos/sources` | `{kind: "folder", path, consent: true, label?}` grant a folder the user picked; `{kind: "phone", access: full/limited/denied, device}` record the phone's OS permission |
| `DELETE /photos/sources/<id>` | remove a source and everything indexed from it |
| `PATCH /photos/settings` | `{k?, session_length?, min_examples?, text_ranking?, paused?}` |
| `DELETE /photos/index` | `{confirm: true, forget_sources?: bool}` delete the whole index (sources stay unless asked; indexing pauses) |
| `DELETE /photos/people/<id>` | forget a person: their name, tags, examples and model entry |

Error messages are fixed text and never echo what was sent.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from assistant.photos import consent
from assistant.photos.store import PhotoStore

blueprint = Blueprint("photos", __name__)


def _bad(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


@blueprint.errorhandler(consent.ConsentError)
def _refused(e):
    return _bad(str(e))


def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _public_source(s: dict, store: PhotoStore) -> dict:
    return {"id": s["id"], "kind": s["kind"], "label": s["label"], "path": s["path"],
            "device": s["device"], "access": s["access"], "granted_at": s["granted_at"],
            "photos": store.source_count(s["id"])}


@blueprint.get("/photos")
def overview():
    store = PhotoStore()
    return jsonify({
        "sources": [_public_source(s, store) for s in store.sources()],
        "paused": consent.paused(store),
        "counts": store.counts(),
        "settings": consent.settings(store),
        "notice": ("Photos are read only from sources you grant. Everything stays on "
                   "your own machines; nothing is uploaded or shared."),
    })


@blueprint.post("/photos/sources")
def add_source():
    body = _body()
    store = PhotoStore()
    kind = body.get("kind")
    if kind == consent.FOLDER:
        s = consent.add_folder(store, body.get("path"), consent=body.get("consent"),
                               label=str(body.get("label") or ""),
                               device=str(body.get("device") or ""))
    elif kind == consent.PHONE:
        s = consent.set_phone(store, body.get("access"), device=body.get("device"),
                              label=str(body.get("label") or ""))
    else:
        return _bad("A source is a folder or a phone.")
    return jsonify(_public_source(s, store)), 201


@blueprint.delete("/photos/sources/<source_id>")
def remove_source(source_id: str):
    if not PhotoStore().remove_source(source_id):
        return _bad("No such source.", 404)
    return jsonify({"removed": True})


@blueprint.patch("/photos/settings")
def patch_settings():
    return jsonify(consent.update_settings(PhotoStore(), _body()))


@blueprint.delete("/photos/index")
def delete_index():
    body = _body()
    if body.get("confirm") is not True:
        return _bad("Deleting the index needs confirm: true.")
    store = PhotoStore()
    store.delete_index(keep_sources=body.get("forget_sources") is not True)
    return jsonify({"deleted": True, "counts": store.counts(),
                    "paused": consent.paused(store)})


@blueprint.delete("/photos/people/<person_id>")
def forget_person(person_id: str):
    if not PhotoStore().forget_person(person_id):
        return _bad("No such person.", 404)
    return jsonify({"forgotten": True})


def register(app) -> None:
    app.register_blueprint(blueprint)
