"""Photo Finder's HTTP surface: `/photos*`. HTTP only.

| route | what |
|---|---|
| `GET /photos` | the privacy summary: sources, whether indexing is paused, counts, settings |
| `POST /photos/sources` | `{kind: "folder", path, consent: true, label?}` grant a folder the user picked; `{kind: "phone", access: full/limited/denied, device}` record the phone's OS permission |
| `DELETE /photos/sources/<id>` | remove a source and everything indexed from it |
| `PATCH /photos/settings` | `{k?, session_length?, min_examples?, text_ranking?, paused?}` |
| `DELETE /photos/index` | `{confirm: true, forget_sources?: bool}` delete the whole index (sources stay unless asked; indexing pauses) |
| `DELETE /photos/people/<id>` | forget a person: their name, tags, examples and model entry |
| `POST /photos/index` | `{source_id?}` start indexing the granted folders in the background |
| `GET /photos/index` | the run's progress (done, total, skipped) and the skip reasons |
| `POST /photos/phone/items` | `{device, items: [{asset_id, taken_at?, date_source?, lat?, lon?, width?, height?, thumb?}]}` photos a phone read within its OS permission; thumbnails, never originals |
| `GET /photos/thumb/<id>` | one thumbnail (JPEG) |
| `POST /photos/search` | `{request}` or `{filter}`, `k?`: the best K with why each matched, and the filter used (to correct it); a name not among the people you named comes back as `ask`, never guessed |

Error messages are fixed text and never echo what was sent.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request, send_file

from assistant.photos import consent, gazetteer, indexer, query
from assistant.photos.store import PhotoStore

blueprint = Blueprint("photos", __name__)


def _bad(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


@blueprint.errorhandler(consent.ConsentError)
@blueprint.errorhandler(query.FilterError)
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


@blueprint.post("/photos/index")
def start_index():
    store = PhotoStore()
    if consent.paused(store):
        return _bad("Indexing is paused.", 409)
    sid = _body().get("source_id")
    started = indexer.run_in_background(store, sid if isinstance(sid, str) else None)
    return jsonify({"started": started, **indexer.state()}), 202


@blueprint.get("/photos/index")
def index_state():
    store = PhotoStore()
    return jsonify({**indexer.state(), "paused": consent.paused(store),
                    "counts": store.counts(), "skip_reasons": store.skipped_by_reason(),
                    "places": gazetteer.available(), "attribution": gazetteer.ATTRIBUTION})


@blueprint.post("/photos/phone/items")
def phone_items():
    body = _body()
    store = PhotoStore()
    device = body.get("device")
    source = consent.phone_source(store, device) if isinstance(device, str) else None
    if source is None:
        return _bad("This phone has not granted access to its photos.", 403)
    items = body.get("items")
    if not isinstance(items, list):
        return _bad("items must be a list.")
    return jsonify(indexer.add_phone_items(store, source, items))


@blueprint.get("/photos/thumb/<photo_id>")
def thumb(photo_id: str):
    path = PhotoStore().thumb_path(photo_id) if photo_id.isalnum() else None
    if not path:
        return _bad("No such photo.", 404)
    return send_file(path, mimetype="image/jpeg", max_age=0)


@blueprint.post("/photos/search")
def search():
    body = _body()
    store = PhotoStore()
    prefs = consent.settings(store)
    k = body.get("k", prefs["k"])
    if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= 200:
        return _bad("k must be a whole number from 1 to 200.")
    named = query.people(store)
    if isinstance(body.get("filter"), dict):
        raw, how = body["filter"], "given"
    else:
        raw, how = query.parse(body.get("request"), list(named.values()))
    f = query.validate(raw) if how == "given" else _lenient(raw)
    ids, unknown = query.resolve_people(f, named)
    out = {"filter": f.model_dump(), "read_by": how, "known_people": sorted(named.values())}
    if unknown:
        return jsonify({**out, "ask": {"unknown_people": unknown}, "results": []})
    return jsonify({**out, "results": query.search(store, f, k=k, person_ids=ids)})


def _lenient(raw: dict):
    """A model's or the rules' filter: invalid fields are dropped, not fatal."""
    try:
        return query.validate(raw)
    except query.FilterError:
        keep = {}
        for key, val in raw.items():
            try:
                query.validate({key: val})
                keep[key] = val
            except query.FilterError:
                continue
        return query.validate(keep)


def register(app) -> None:
    app.register_blueprint(blueprint)
