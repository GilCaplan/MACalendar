"""People: cluster the faces, learn the names the user gives, tag carefully.

    faces (faces.py) -> clusters of similar faces -> "Who is this?" cards
      -> the user names a few -> a light classifier over the CLOSED SET of
         named people (one centroid per person, cosine similarity)
      -> auto-tag only above a threshold read off held-out labels, and only
         people with enough examples (DECISION.md (c), (d))

Nothing is named unless the user named it. A face below the threshold, or
too close to two people, stays unknown. Corrections are labels and feed the
next fit, which runs after every answer (it is a few vector means).

The evaluation is recorded LOCALLY in the user's own store (`evaluations`),
never in the repository: held-out labelled faces, n, the number of distinct
people, per-person precision and recall, and the false-tag rate at the chosen
threshold.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import threading
import time

import numpy as np

from assistant.photos import consent, faces, imaging
from assistant.photos.store import PhotoStore, face_crop_name, new_id

logger = logging.getLogger(__name__)

#: a face joins a cluster whose centre is at least this similar
CLUSTER_SIM = 0.45
#: naming a card also names the faces of its cluster this close to it
TIGHT_SIM = 0.75
#: used until an evaluation can choose one: deliberately strict
DEFAULT_THRESHOLD = 0.60
#: an evaluated threshold is never below this, whatever the data say: the
#: held-out labels hold only NAMED people, so a stranger who resembles one is
#: not in them, and the embedder's own same-person cutoff is about 0.36
FLOOR_THRESHOLD = 0.50
#: the best person must beat the second by this much
MARGIN = 0.05
#: a quarter of the labelled faces are held out (by a hash of the face id)
HELD_OUT = 4
LABELLED = ("user", "cluster")

_FACES = ("SELECT id, photo_id, embedding, cluster, person_id, label_source, status, score "
          "FROM faces WHERE embedding IS NOT NULL")
_SET_CLUSTER = "UPDATE faces SET cluster = ? WHERE id = ?"
_CLEAR_MODELS = "DELETE FROM person_model"
_ADD_MODEL = "INSERT INTO person_model (person_id, centroid, examples, fitted_at) VALUES (?, ?, ?, ?)"
_MODELS = "SELECT person_id, centroid, examples FROM person_model"
_PEOPLE = ("SELECT pe.id, pe.name, (SELECT COUNT(*) FROM faces f WHERE f.person_id = pe.id "
           "AND f.label_source IN ('user', 'cluster')) AS examples, (SELECT COUNT(*) FROM faces f "
           "WHERE f.person_id = pe.id AND f.label_source = 'auto') AS auto FROM people pe ORDER BY pe.name")
_PERSON_BY_NAME = "SELECT id FROM people WHERE name = ? COLLATE NOCASE"
_PERSON_BY_ID = "SELECT id FROM people WHERE id = ?"
_ADD_PERSON = "INSERT INTO people (id, name, created_at) VALUES (?, ?, ?)"
_TAG = "UPDATE faces SET person_id = ?, label_source = ?, confidence = ? WHERE id = ?"
_UNTAG = "UPDATE faces SET person_id = NULL, label_source = NULL, confidence = NULL WHERE id = ?"
_SET_STATUS = "UPDATE faces SET status = ? WHERE id = ?"
_FACE = "SELECT id, photo_id, embedding, cluster, person_id, label_source, status FROM faces WHERE id = ?"
_CLUSTER_FACES = ("SELECT id, embedding, person_id, label_source, status FROM faces "
                  "WHERE cluster = ? AND embedding IS NOT NULL")
_ADD_EVAL = "INSERT INTO evaluations (at, report) VALUES (?, ?)"
_PRUNE_EVALS = ("DELETE FROM evaluations WHERE at NOT IN "
                "(SELECT at FROM evaluations ORDER BY at DESC LIMIT 20)")
_LAST_EVAL = "SELECT at, report FROM evaluations ORDER BY at DESC LIMIT 1"
_PENDING = ("SELECT p.id, p.source_id, p.rel_path, p.thumb, s.kind, s.path FROM photos p "
            "JOIN sources s ON s.id = p.source_id WHERE p.faces_done = 0 ORDER BY p.indexed_at")
_DONE = "UPDATE photos SET faces_done = 1 WHERE id = ?"
_ADD_FACE = ("INSERT INTO faces (id, photo_id, box, score, embedding) VALUES (?, ?, ?, ?, ?)")


def _vec(blob) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def _rows(store: PhotoStore) -> list[dict]:
    with store.conn() as c:
        return [dict(r) for r in c.execute(_FACES)]


# ---------------------------------------------------------------- clustering

def cluster(store: PhotoStore) -> int:
    """Give every face without a cluster one: the most similar existing
    cluster centre at CLUSTER_SIM or more, else a new cluster. Returns how
    many faces were placed."""
    rows = _rows(store)
    centres: dict[int, list] = {}
    for r in rows:
        if r["cluster"] is not None:
            centres.setdefault(r["cluster"], []).append(_vec(r["embedding"]))
    ids = list(centres)
    mat = [(_unit(np.mean(v, axis=0))) for v in centres.values()]
    sizes = [len(v) for v in centres.values()]
    nxt = (max(ids) + 1) if ids else 1
    placed = []
    for r in rows:
        if r["cluster"] is not None:
            continue
        v = _vec(r["embedding"])
        best, k = -1.0, None
        if mat:
            sims = np.stack(mat) @ v
            k = int(np.argmax(sims))
            best = float(sims[k])
        if k is not None and best >= CLUSTER_SIM:
            cid = ids[k]
            mat[k] = _unit(mat[k] * sizes[k] + v)
            sizes[k] += 1
        else:
            cid = nxt
            nxt += 1
            ids.append(cid)
            mat.append(v.copy())
            sizes.append(1)
        placed.append((cid, r["id"]))
    if placed:
        with store.conn() as c:
            c.executemany(_SET_CLUSTER, placed)
    return len(placed)


# ---------------------------------------------------------------- the classifier

def _centroids(rows: list[dict]) -> dict[str, tuple[np.ndarray, int]]:
    by: dict[str, list] = {}
    for r in rows:
        if r["person_id"] and r["label_source"] in LABELLED:
            by.setdefault(r["person_id"], []).append(_vec(r["embedding"]))
    return {pid: (_unit(np.mean(v, axis=0)), len(v)) for pid, v in by.items()}


def fit(store: PhotoStore) -> dict:
    models = _centroids(_rows(store))
    now = time.time()
    with store.conn() as c:
        c.execute(_CLEAR_MODELS)
        c.executemany(_ADD_MODEL, [(pid, vec.astype(np.float32).tobytes(), n, now)
                                   for pid, (vec, n) in models.items()])
    return models


def predict(models: dict, v: np.ndarray, exclude: set[str] = frozenset()) -> tuple[str | None, float, float]:
    """(best person, its similarity, margin over the second)."""
    pids = [p for p in models if p not in exclude]
    if not pids:
        return None, 0.0, 0.0
    sims = np.array([float(models[p][0] @ v) for p in pids])
    order = np.argsort(-sims)
    best = float(sims[order[0]])
    second = float(sims[order[1]]) if len(order) > 1 else -1.0
    return pids[order[0]], best, best - second


def _held_out(face_id: str) -> bool:
    return int(hashlib.sha256(face_id.encode()).hexdigest()[:8], 16) % HELD_OUT == 0


def evaluate(store: PhotoStore, target: float | None = None) -> dict:
    """Fit on three quarters of the labelled faces, test on the rest, and
    choose the LOWEST threshold whose false-tag rate stays under `target`.

    The rate is estimated conservatively, (wrong + 1) / (tagged + 2), so a
    handful of lucky tags cannot pass: with no mistakes it needs about 50
    tags before 2% is reachable. When no threshold passes, the threshold
    stays DEFAULT_THRESHOLD and the report says it was not chosen."""
    target = consent._config().false_tag_target if target is None else target
    rows = [r for r in _rows(store) if r["person_id"] and r["label_source"] in LABELLED]
    train = [r for r in rows if not _held_out(r["id"])]
    test = [r for r in rows if _held_out(r["id"])]
    models = _centroids(train)
    preds = []
    for r in test:
        pid, sim, margin = predict(models, _vec(r["embedding"]))
        preds.append((r["person_id"], pid, sim, margin))
    chosen, rate = None, None
    for t in np.round(np.arange(FLOOR_THRESHOLD, 0.96, 0.01), 2):
        tagged = [(true, got) for true, got, sim, m in preds if sim >= t and m >= MARGIN]
        wrong = sum(1 for true, got in tagged if true != got)
        est = (wrong + 1) / (len(tagged) + 2)
        if tagged and est < target:
            chosen, rate = float(t), wrong / len(tagged)
            break
    used = chosen if chosen is not None else DEFAULT_THRESHOLD
    per = {}
    for pid in {r["person_id"] for r in test}:
        tp = sum(1 for true, got, sim, m in preds if got == pid and true == pid and sim >= used and m >= MARGIN)
        fp = sum(1 for true, got, sim, m in preds if got == pid and true != pid and sim >= used and m >= MARGIN)
        n = sum(1 for true, *_ in preds if true == pid)
        per[pid] = {"n": n, "precision": tp / (tp + fp) if tp + fp else None,
                    "recall": tp / n if n else None}
    tagged = [(true, got) for true, got, sim, m in preds if sim >= used and m >= MARGIN]
    report = {"held_out": len(test), "trained_on": len(train), "people": len(per),
              "threshold": used, "chosen_from_data": chosen is not None, "target": target,
              "false_tag_rate": (sum(1 for a, b in tagged if a != b) / len(tagged)) if tagged else None,
              "tagged": len(tagged), "per_person": per}
    if rate is not None:
        report["false_tag_rate"] = rate
    with store.conn() as c:
        c.execute(_ADD_EVAL, (time.time(), json.dumps(report)))
        c.execute(_PRUNE_EVALS)
    return report


def last_evaluation(store: PhotoStore) -> dict | None:
    with store.conn() as c:
        row = c.execute(_LAST_EVAL).fetchone()
    return json.loads(row["report"]) if row else None


def threshold(store: PhotoStore) -> float:
    ev = last_evaluation(store)
    if ev and ev.get("chosen_from_data"):
        return max(FLOOR_THRESHOLD, float(ev["threshold"]))
    return DEFAULT_THRESHOLD


def autotag(store: PhotoStore) -> dict:
    """Tag unlabelled faces with a named person when the classifier is sure;
    clear an earlier automatic tag it is no longer sure of. Never touches a
    face the user labelled or ruled out."""
    min_examples = consent.settings(store)["min_examples"]
    models = {pid: m for pid, m in fit(store).items() if m[1] >= min_examples}
    thr = threshold(store)
    tags, untags = [], []
    for r in _rows(store):
        if r["label_source"] in LABELLED or r["status"] in ("not_person", "never_ask"):
            continue
        rejected = {s[4:] for s in r["status"].split(",") if s.startswith("not:")}
        pid, sim, margin = predict(models, _vec(r["embedding"]), rejected)
        if pid and sim >= thr and margin >= MARGIN:
            if r["person_id"] != pid:
                tags.append((pid, "auto", round(sim, 4), r["id"]))
        elif r["label_source"] == "auto":
            untags.append((r["id"],))
    with store.conn() as c:
        c.executemany(_TAG, tags)
        c.executemany(_UNTAG, untags)
    return {"tagged": len(tags), "cleared": len(untags), "threshold": thr,
            "people_eligible": len(models)}


def retrain(store: PhotoStore) -> dict:
    evaluate(store)
    return autotag(store)


# ---------------------------------------------------------------- "Who is this?"

def people_list(store: PhotoStore) -> list[dict]:
    with store.conn() as c:
        return [dict(r) for r in c.execute(_PEOPLE)]


def cards(store: PhotoStore, n: int | None = None) -> dict:
    """The next session: one card per unnamed cluster, most informative
    first (largest clusters; a cluster the classifier is unsure about is
    worth half again as much). Each card shows its clearest face and up to
    three suggested names."""
    n = n or consent.settings(store)["session_length"]
    rows = _rows(store)
    models = {pid: m for pid, m in _centroids(rows).items()}
    names = {p["id"]: p["name"] for p in people_list(store)}
    thr = threshold(store)
    groups: dict[int, list] = {}
    for r in rows:
        if r["cluster"] is None or r["person_id"] or r["status"] in ("not_person", "never_ask"):
            continue
        groups.setdefault(r["cluster"], []).append(r)
    scored = []
    for cid, members in groups.items():
        centre = _unit(np.mean([_vec(m["embedding"]) for m in members], axis=0))
        sims = sorted(((float(models[p][0] @ centre), p) for p in models), reverse=True)[:3]
        unsure = bool(sims) and thr - 0.15 <= sims[0][0] < thr
        rep = max(members, key=lambda m: m["score"])
        scored.append((len(members) * (1.5 if unsure else 1.0), cid, rep, members, sims))
    scored.sort(key=lambda x: -x[0])
    out = [{"cluster": cid, "face_id": rep["id"], "faces": len(members),
            "suggestions": [{"person_id": p, "name": names.get(p, ""), "similarity": round(s, 3)}
                            for s, p in sims if p in names]}
           for _, cid, rep, members, sims in scored[:n]]
    return {"cards": out, "total": len(scored), "session_length": n,
            "people": [{"id": p["id"], "name": p["name"]} for p in people_list(store)]}


ACTIONS = ("name", "confirm", "reject", "not_person", "skip", "never")


class PeopleError(ValueError):
    """A refused answer. Fixed message; never echoes the input."""


def _person(store: PhotoStore, *, name=None, person_id=None) -> str:
    with store.conn() as c:
        if person_id is not None:
            if not isinstance(person_id, str) or c.execute(_PERSON_BY_ID, (person_id,)).fetchone() is None:
                raise PeopleError("No such person.")
            return person_id
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60 \
                or any(ch in name for ch in "\x00<>"):
            raise PeopleError("Type a name of up to 60 characters.")
        row = c.execute(_PERSON_BY_NAME, (name.strip(),)).fetchone()
        if row:
            return row[0]
        pid = new_id()
        c.execute(_ADD_PERSON, (pid, " ".join(name.split()), time.time()))
        return pid


def answer(store: PhotoStore, face_id: str, action: str, *, name=None, person_id=None) -> dict:
    """One answer to a card. Naming labels the shown face and the faces of its
    cluster very close to it; every answer refits the model."""
    if action not in ACTIONS:
        raise PeopleError("Unknown answer.")
    with store.conn() as c:
        face = c.execute(_FACE, (face_id,)).fetchone() if isinstance(face_id, str) else None
        face = dict(face) if face else None
        members = [dict(r) for r in c.execute(_CLUSTER_FACES, (face["cluster"],))] \
            if face and face["cluster"] is not None else []
    if face is None:
        raise PeopleError("No such face.")
    v = _vec(face["embedding"])
    tight = [m for m in members if m["id"] != face_id and not m["person_id"]
             and m["status"] == "" and float(_vec(m["embedding"]) @ v) >= TIGHT_SIM]
    pid = None
    if action in ("name", "confirm"):
        if person_id is not None:
            pid = _person(store, person_id=person_id)
        elif action == "name":
            pid = _person(store, name=name)
        else:
            pid = face["person_id"]
        if not pid:
            raise PeopleError("Say who it is.")
    with store.conn() as c:
        if pid:
            c.execute(_TAG, (pid, "user", 1.0, face_id))
            c.execute(_SET_STATUS, ("", face_id))
            c.executemany(_TAG, [(pid, "cluster", 1.0, m["id"]) for m in tight])
        elif action == "reject":
            if face["person_id"] and face["label_source"] == "auto":
                c.execute(_UNTAG, (face_id,))
                c.execute(_SET_STATUS, (",".join(filter(None, [face["status"], "not:" + face["person_id"]])),
                                        face_id))
        elif action == "not_person":
            c.executemany(_SET_STATUS, [("not_person", face_id)] + [("not_person", m["id"]) for m in tight])
            c.execute(_UNTAG, (face_id,))
        elif action == "never":
            c.executemany(_SET_STATUS, [("never_ask", m["id"]) for m in members if not m["person_id"]]
                          or [("never_ask", face_id)])
    result = retrain(store) if action != "skip" else {}
    return {"ok": True, "action": action, **result}


# ---------------------------------------------------------------- the pipeline

_run_lock = threading.Lock()
_state: dict = {"running": False, "done": 0, "total": 0, "faces": 0, "stopped": None}


def state() -> dict:
    return {**_state, "models": faces.available()}


def _image_for(store: PhotoStore, row: dict):
    """The pixels to look for faces in: the original for a granted folder
    (consent re-checked), the working copy a phone sent (else its thumbnail)."""
    max_bytes, max_pixels = consent._config().max_file_mb * 1024 * 1024, consent._config().max_pixels
    if row["kind"] == consent.FOLDER:
        import os
        path = os.path.join(row["path"], row["rel_path"])
        if consent.allowed(store, path) is None:
            return None
        with open(path, "rb") as f:
            data = f.read(max_bytes + 1)
    else:
        tp = store.work_path(row["id"]) or store.thumb_path(row["id"])
        if not tp or consent.paused(store):
            return None
        with open(tp, "rb") as f:
            data = f.read()
    return imaging.load_rgb(data, max_bytes=max_bytes, max_pixels=max_pixels)


def run(store: PhotoStore) -> dict:
    """Find and embed the faces of every photo not yet looked at, then
    cluster and auto-tag. Checkpointed; one run at a time."""
    from PIL import Image

    from assistant.checkpoint import Checkpoint
    if not faces.available():
        return {"started": False, "reason": "face model not installed"}
    if not _run_lock.acquire(blocking=False):
        return {"started": False, "reason": "already running"}
    try:
        with store.conn() as c:
            pending = [dict(r) for r in c.execute(_PENDING)]
        _state.update(running=True, done=0, total=len(pending), faces=0, stopped=None)
        ck = Checkpoint(f"photos_faces_{hashlib.sha256(store.path.encode()).hexdigest()[:16]}",
                        total=len(pending))
        try:
            for i, row in enumerate(pending):
                if consent.paused(store):
                    _state["stopped"] = "paused"
                    break
                try:
                    rgb = _image_for(store, row)
                except (imaging.Skip, OSError):
                    rgb = None
                found = faces.faces_in(rgb) if rgb is not None else []
                with store.conn() as c:
                    for f in found:
                        fid = new_id()
                        h, w = rgb.shape[:2]
                        box = [round(f["box"][0] / w, 4), round(f["box"][1] / h, 4),
                               round(f["box"][2] / w, 4), round(f["box"][3] / h, 4)]
                        c.execute(_ADD_FACE, (fid, row["id"], json.dumps(box), round(f["score"], 4),
                                              f["embedding"].astype(np.float32).tobytes()))
                        buf = io.BytesIO()
                        Image.fromarray(f["crop"]).save(buf, "JPEG", quality=85)
                        store.write_private(face_crop_name(fid), buf.getvalue())
                    if rgb is not None:
                        c.execute(_DONE, (row["id"],))
                ck.record(row["id"], len(found))
                _state.update(done=i + 1, faces=_state["faces"] + len(found))
        finally:
            ck.finish()
        placed = cluster(store)
        tagged = autotag(store)
        return {"started": True, "photos": _state["done"], "faces": _state["faces"],
                "clustered": placed, **tagged}
    finally:
        _state["running"] = False
        _run_lock.release()


def run_in_background(store: PhotoStore) -> bool:
    if _state["running"] or not faces.available():
        return False
    _state.update(running=True)
    threading.Thread(target=run, args=(store,), daemon=True, name="photos-faces").start()
    return True
