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
| `GET /photos/full/<id>` | the photo to look at and share: up to 2048 px, upright JPEG, from its original or the phone's copy; read on request, never kept |
| `POST /photos/faces` `GET /photos/faces` | find faces, and give photos their object vectors, in photos not yet looked at (background, model gate) / its progress |
| `GET /photos/people` | the people you named, their example counts, the auto-tag threshold and the last local evaluation |
| `GET /photos/who?n=` | the next "Who is this?" cards, most informative first |
| `POST /photos/who` | `{face_id, action: name/confirm/reject/not_person/skip/never, name?, person_id?}` |
| `GET /photos/face/<id>` | one face crop (JPEG) |
| `POST /photos/search` | `{request}` or `{filter}`, `k?`: the best K with why each matched, and the filter used (to correct it); a name not among the people you named comes back as `ask`, never guessed |
| `POST /photos/search/object` | a picture (`image`, multipart), `request?` (words that narrow it: a time, a place, a person), `points?` (JSON list of [x, y], 0..1: the line circled round the object; none = the whole picture), `sources?`, `period?`/`since?`/`until?`, `k?`: the photos with that object, best first, each "same object" (RANSAC agrees) or "similar"; the picture is never stored |
| `POST /photos/search/face` | a picture (`image`, multipart), `request?` (words that narrow it), `points?` (a line drawn round the person: which face) and `sources?` (ids, commas), `period?` (week, month, year, all) or `since?`/`until?`, `k?` (10): the photos with that face, best first, each "same person" or "possibly"; the picture is never stored |
| `GET /photos/search/jobs/<id>` | a picture search sent with `job=1`: its steps so far, and when done its `status` and `result` (the asker's own only) |

Error messages are fixed text and never echo what was sent.
"""
from __future__ import annotations

import json
import os

from flask import Blueprint, jsonify, request, send_file

from assistant.photos import consent, faces, gazetteer, imaging, indexer, people, query
from assistant.photos.store import PhotoStore, face_crop_name

blueprint = Blueprint("photos", __name__)


def _bad(msg: str, code: int = 400):
    return jsonify({"error": msg, "code": code}), code


@blueprint.errorhandler(consent.ConsentError)
@blueprint.errorhandler(query.FilterError)
@blueprint.errorhandler(people.PeopleError)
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
    if kind == consent.FOLDER:
        from assistant.photos import autorun
        autorun.kick()                         # read it and look inside, behind the scenes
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
    got = indexer.add_phone_items(store, source, items)
    if got["new"]:
        from assistant.photos import autorun
        autorun.kick()                         # look inside them now, behind the scenes
    return jsonify(got)


@blueprint.get("/photos/thumb/<photo_id>")
def thumb(photo_id: str):
    path = PhotoStore().thumb_path(photo_id) if photo_id.isalnum() else None
    if not path:
        return _bad("No such photo.", 404)
    return send_file(path, mimetype="image/jpeg", max_age=0)


@blueprint.post("/photos/search/face")
def search_face():
    """The photos with the face in the picture sent, in the folders and span
    picked. The picture is read in memory and dropped. `job=1`: answered at
    once with a job whose steps are read while it runs (`jobs.py`)."""
    f = request.files.get("image")
    if f is None:
        return _bad("Send a picture with a face in it.")
    data, form = f.read(64 * 1024 * 1024 + 1), dict(request.form)
    return _run(lambda emit: _face_work(data, form, emit), form)


def _run(work, form: dict):
    """The work now (its answer), or as a job (its id) when the form asks."""
    from assistant.photos import jobs
    if str(form.get("job") or "") in ("1", "true"):
        return jsonify({"job": jobs.start(work)}), 202
    status, payload = work(lambda _text: None)
    return jsonify(payload), status


@blueprint.get("/photos/search/jobs/<job_id>")
def search_job(job_id: str):
    """A picture search's steps so far, and at the end its answer (`result`, `status`)."""
    from assistant.photos import jobs
    got = jobs.get(job_id[:64])
    if got is None:
        return _bad("No such search.", 404)
    return jsonify(got)


def _fail(msg: str, code: int = 400):
    return code, {"error": msg, "code": code}


def _face_work(data: bytes, form: dict, emit):
    from assistant.photos import face_search
    store = PhotoStore()
    known = {s["id"] for s in store.sources()}
    picked = [x for x in str(form.get("sources") or "").split(",") if x]
    if any(x not in known for x in picked):
        return _fail("No such source.")
    k = form.get("k", "10")
    if str(form.get("request") or "").strip():
        emit("Reading your words...")
    try:
        allowed, read, unknown, note = _words_narrow(store, form.get("request"), _form_options(form))
    except query.FilterError as e:
        return _fail(str(e))
    if unknown:
        return 200, {"photos": [], "filter": read, "ask": {"unknown_people": unknown}}
    if read:
        emit(_read_words(read, allowed, matched_none=bool(note)))
    try:
        first, last = face_search.span(str(form.get("period") or ""), str(form.get("since") or ""),
                                       str(form.get("until") or ""))
        raw_points = str(form.get("points") or "")
        try:
            points = json.loads(raw_points) if raw_points else None
        except ValueError:
            return _fail("points must be a list of [x, y].")
        emit("Finding the face in your picture...")
        vec = face_search.query_face(data, points if isinstance(points, list) else None)
        emit("Found it. Comparing it with every face in your photos...")
        want = int(k) if str(k).isdigit() else 0
        got = face_search.search(store, vec, sources=picked, first=first, last=last,
                                 k=_more(want) if 1 <= want <= face_search.MAX_K else want, allowed=allowed,
                                 exclude_hash=face_search.query_hash(data))
    except face_search.FaceSearchError as e:
        return _fail(str(e))
    emit(f"Compared it with {got.get('faces_compared', 0):,} faces. Putting the best first...")
    got["filter"] = read
    got["photos"], got["hidden"] = _hide(store, got["photos"], form.get("show_all"))
    got["photos"], got["similar"] = _fold(store, got["photos"], form.get("show_all"))
    got["photos"] = got["photos"][:want]
    for p in got["photos"]:
        p["thumb"] = f"/photos/thumb/{p['id']}"
    got["steps"] = _steps(got, read, allowed, note, "face")
    return 200, got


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
    elif not str(body.get("request") or "").strip() and body.get("options"):
        raw, how = {}, "options"               # More options alone, no words
    else:
        raw, how = query.parse(body.get("request"), list(named.values()))
        raw["places"] = query.real_places(store, raw.get("places") or [], body["request"])
    f = query.validate(raw) if how == "given" else _lenient(raw)
    try:                                       # the options picked on screen, over what the words said
        f = query.apply_options(f, body.get("options"), {s["id"] for s in store.sources()})
    except query.FilterError as e:
        return _bad(str(e))
    ids, unknown = query.resolve_people(f, named)
    out = {"filter": f.model_dump(), "read_by": how, "known_people": sorted(named.values())}
    if unknown:
        return jsonify({**out, "ask": {"unknown_people": unknown}, "results": []})
    # what the words say is IN the photos (CLIP), within what the time, place and people allow
    from assistant.photos import clip
    looks = query.content_words(f, str(body.get("request") or ""), list(named.values())) \
        if clip.available() and consent.settings(store).get("text_ranking", True) else ""
    results = query.search(store, f, k=_more(k), person_ids=ids)
    if looks:
        # photos whose own place or tags hold the words first ("Saltport"), then the
        # ones that look most like them; a photo not yet seen by CLIP still has its metadata
        named = [r for r in results if r["why"]["matched_text"]]
        seen = {r["id"] for r in named}
        ranked = clip.best(store, looks, allowed=query.narrowed(store, f, ids), k=_more(k))
        looked = [r for r in query.describe(store, ranked, looks) if r["id"] not in seen]
        if named or looked:
            results = named + looked
            out["looks_like"] = looks
    results, out["hidden"] = _hide(store, results, body.get("show_all"))
    results, out["similar"] = _fold(store, results, body.get("show_all"))
    results = results[:k]
    _log_search(body.get("request") if how != "given" else None, len(results))
    if not results and not looks and not query.constrained(f, ids):
        out["note"] = ("Those words did not name a time, a place, a person or a tag. Try e.g. "
                       "'last summer in Haifa with Dana', or add a picture of what you are looking for.")
    return jsonify({**out, "results": results})


def _log_search(text, found: int) -> None:
    """A typed search goes into History as a "Photo search" (DECISION.md).
    A search re-run from an edited filter is not a new request and is not
    logged again. Never fails the search."""
    if not isinstance(text, str) or not text.strip():
        return
    try:
        from assistant.db import get_db
        from assistant.features.account import activity
        source, device, machine = activity.request_device()
        activity.record_photo_search(get_db(), text=text, found=found, source=source,
                                     device=device, machine=machine)
    except Exception:            # noqa: BLE001 — History never fails the search
        import logging
        logging.getLogger(__name__).warning("Photo search not recorded in History", exc_info=True)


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


@blueprint.post("/photos/faces")
def start_faces():
    """Look inside the photos: their faces, and their object vectors (objects.py)."""
    from assistant.photos import objects
    store = PhotoStore()
    if consent.paused(store):
        return _bad("Indexing is paused.", 409)
    if not faces.available() and not objects.available():
        return _bad("The face and object models are not installed on this machine.", 409)
    started = people.run_in_background(store) if faces.available() else False
    looking = objects.run_in_background(store)
    return jsonify({"started": started or looking, **people.state(), "objects": objects.state()}), 202


@blueprint.get("/photos/faces")
def faces_state():
    from assistant.photos import objects
    return jsonify({**people.state(), "objects": objects.state()})


def _more(k: int) -> int:
    """How many to fetch so that, after hiding, k are still left."""
    return min(200, k + max(10, k // 2))


def _fold(store: PhotoStore, photos: list, show_all) -> tuple[list, int]:
    """A burst's near-identical shots folded into its first (`clip.bursts`),
    unless this search asked to show everything; and how many were folded."""
    if show_all in (True, "1", "true"):
        return photos, 0
    from assistant.photos import clip
    return clip.bursts(store, photos)


def _hide(store: PhotoStore, photos: list, show_all) -> tuple[list, int]:
    """Results with photos of someone without a shirt left out, unless the
    setting is off or this search asked to show them; and how many went."""
    from assistant.photos import clip
    if show_all in (True, "1", "true") or not consent.settings(store).get("hide_shirtless", True) \
            or not clip.available():
        return photos, 0
    gone = clip.hidden(store)
    kept = [p for p in photos if p["id"] not in gone]
    return kept, len(photos) - len(kept)


def _form_options(form: dict):
    """A picture search's options, sent as JSON in the form (None for none)."""
    raw = str(form.get("options") or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        raise query.FilterError("Those search options are not valid.") from None


def _words_narrow(store: PhotoStore, text, options=None):
    """Words sent WITH a picture ("last summer at the beach with Dana"): the
    photos they allow (None = no narrowing), the filter read, any names not
    yet given to anyone (asked about, never guessed), and a note.

    The picture says WHO or WHAT; the words only narrow when, where and with
    whom. So "me", "this person" and "my face" are the picture, not a name to
    ask about, and leftover words ("face", "find") narrow nothing. Words that
    would leave no photo at all are set aside and said so: a face search used
    to answer 0 because "find photos with this person" had been read as five
    people in December (2026-12-05)."""
    words = isinstance(text, str) and bool(text.strip())
    if not words and not options:
        return None, None, [], ""
    named = query.people(store)
    raw, _how = query.parse(text, list(named.values())) if words else ({}, "")
    raw["places"] = query.real_places(store, raw.get("places") or [], text or "")
    raw["people"] = [n for n in raw.get("people") or [] if str(n).strip().lower() not in query.SELF_WORDS]
    raw["text"] = ""
    f = query.apply_options(_lenient(raw), options, {s["id"] for s in store.sources()})
    ids, unknown = query.resolve_people(f, named)
    if unknown:
        return None, f.model_dump(), unknown, ""
    allowed = query.narrowed(store, f, ids)
    if allowed is not None and not allowed:
        if options:                            # options picked on screen hold: nothing there, nothing found
            return set(), f.model_dump(), [], ""
        return None, f.model_dump(), [], ("No photo matched your words, so the picture was "
                                          "searched on its own.")
    return allowed, f.model_dump(), [], ""


def _read_words(read: dict | None, allowed, matched_none: bool = False) -> str:
    """One line: what the words narrowed the search to."""
    if not read or (allowed is None and not matched_none):
        return "Your words: nothing to narrow by, so all your photos were searched."
    bits = []
    if read.get("people"):
        bits.append("with " + ", ".join(read["people"]))
    if read.get("date_from") or read.get("date_to"):
        bits.append(f"from {read.get('date_from') or 'the start'} to {read.get('date_to') or 'now'}")
    if read.get("places"):
        bits.append("in " + ", ".join(read["places"]))
    if read.get("tags"):
        bits.append("tagged " + ", ".join(read["tags"]))
    if read.get("sources"):
        n = len(read["sources"])
        bits.append(f"in {n} folder{'s' if n != 1 else ''}")
    if matched_none:
        return (f"Your words: {'; '.join(bits) or 'narrowed'}. No photo matched them, so the "
                "picture was searched on its own.")
    return f"Your words: {'; '.join(bits) or 'narrowed'} ({len(allowed)} photos)."


def _steps(got: dict, read, allowed, note: str, what: str) -> list[str]:
    """What the search did, step by step, for the clients to show."""
    out = [_read_words(read, allowed, matched_none=bool(note))]
    if what == "face":
        out.append("Found the face in your picture.")
        if "faces_compared" in got:
            out.append(f"Compared it with {got['faces_compared']:,} faces in "
                       f"{got['photos_compared']:,} photos.")
        same = sum(p.get("match") == "same person" for p in got["photos"])
        out.append(f"{same} the same person, {len(got['photos']) - same} possibly.")
    else:
        out.append(f"{len(got['photos'])} photos with something like it.")
    left = []
    if got.get("left_out_same"):
        left.append(f"your own picture ({got['left_out_same']})")
    if got.get("undated_left_out"):
        left.append(f"{got['undated_left_out']} with no date")
    if got.get("hidden"):
        left.append(f"{got['hidden']} hidden")
    if left:
        out.append("Left out: " + ", ".join(left) + ".")
    return out


@blueprint.post("/photos/search/object")
def search_object():
    """The photos with the object circled in the picture sent. Read in memory and
    dropped. `job=1`: answered at once with a job whose steps are read while it runs."""
    f = request.files.get("image")
    if f is None:
        return _bad("Send a picture of the object.")
    data, form = f.read(64 * 1024 * 1024 + 1), dict(request.form)
    return _run(lambda emit: _object_work(data, form, emit), form)


def _object_work(data: bytes, form: dict, emit):
    from assistant.photos import face_search, objects
    store = PhotoStore()
    known = {s["id"] for s in store.sources()}
    picked = [x for x in str(form.get("sources") or "").split(",") if x]
    if any(x not in known for x in picked):
        return _fail("No such source.")
    raw = str(form.get("points") or "")
    try:
        points = json.loads(raw) if raw else None
    except ValueError:
        return _fail("points must be a list of [x, y].")
    if points is not None and not isinstance(points, list):
        return _fail("points must be a list of [x, y].")
    k = form.get("k", "10")
    if str(form.get("request") or "").strip():
        emit("Reading your words...")
    try:
        allowed, read, unknown, note = _words_narrow(store, form.get("request"), _form_options(form))
    except query.FilterError as e:
        return _fail(str(e))
    if unknown:
        return 200, {"photos": [], "filter": read, "ask": {"unknown_people": unknown}}
    if read:
        emit(_read_words(read, allowed, matched_none=bool(note)))
    try:
        first, last = face_search.span(str(form.get("period") or ""), str(form.get("since") or ""),
                                       str(form.get("until") or ""))
        want = int(k) if str(k).isdigit() else 0
        emit("Looking for " + ("what you circled" if points else "what is in your picture")
             + " in your photos, then checking the closest ones point by point...")
        got = objects.search(store, data, points, sources=picked, first=first, last=last,
                             k=_more(want) if 1 <= want <= objects.MAX_K else want, allowed=allowed)
    except (face_search.FaceSearchError, objects.ObjectSearchError) as e:
        return _fail(str(e))
    got["filter"] = read
    got["photos"], got["hidden"] = _hide(store, got["photos"], form.get("show_all"))
    got["photos"], got["similar"] = _fold(store, got["photos"], form.get("show_all"))
    got["photos"] = got["photos"][:want]
    for p in got["photos"]:
        p["thumb"] = f"/photos/thumb/{p['id']}"
    got["steps"] = _steps(got, read, allowed, note, "object")
    return 200, got


@blueprint.get("/photos/people")
def list_people():
    store = PhotoStore()
    return jsonify({"people": people.people_list(store), "threshold": people.threshold(store),
                    "min_examples": consent.settings(store)["min_examples"],
                    "evaluation": people.last_evaluation(store)})


@blueprint.get("/photos/who")
def who_cards():
    n = request.args.get("n", type=int)
    if n is not None and not 1 <= n <= 50:
        return _bad("n must be from 1 to 50.")
    return jsonify(people.cards(PhotoStore(), n))


@blueprint.post("/photos/who")
def who_answer():
    body = _body()
    return jsonify(people.answer(PhotoStore(), body.get("face_id"), body.get("action"),
                                 name=body.get("name"), person_id=body.get("person_id")))


@blueprint.get("/photos/full/<photo_id>")
def full(photo_id: str):
    """A photo to look at and share: up to 2048 px a side, upright, as JPEG,
    from its original (a granted folder; consent re-checked) or the copy a
    phone sent. Read on request, never kept."""
    from assistant.photos import objects
    store = PhotoStore()
    row = store.photo(photo_id) if photo_id.isalnum() else None
    if not row:
        return _bad("No such photo.", 404)
    src = next((s for s in store.sources() if s["id"] == row["source_id"]), None)
    if src is None or consent.paused(store):
        return _bad("No such photo.", 404)
    try:
        rgb = objects._image_for(store, {**row, "kind": src["kind"], "path": src["path"]}, side=2048)
    except (imaging.Skip, OSError):
        rgb = None
    if rgb is None:
        return _bad("That photo can no longer be read.", 410)
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "JPEG", quality=88)
    buf.seek(0)
    return send_file(buf, mimetype="image/jpeg", max_age=0, download_name=f"photo-{photo_id[:8]}.jpg")


@blueprint.get("/photos/face/<face_id>")
def face_crop(face_id: str):
    store = PhotoStore()
    path = os.path.join(store.thumbs, face_crop_name(face_id)) if face_id.isalnum() else None
    if not path or not os.path.isfile(path):
        return _bad("No such face.", 404)
    return send_file(path, mimetype="image/jpeg", max_age=0)


def register(app) -> None:
    app.register_blueprint(blueprint)
