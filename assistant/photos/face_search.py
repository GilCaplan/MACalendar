"""Find a person by a picture of them (Gil, 2026-12-03): "the input is a
picture of my face, find all the images with my face in them", in the folders
picked, in the last month or year or any span.

The query picture is read once, in memory, never stored: its largest face is
embedded with the same models as the index (faces.faces_in, under the model
gate), then compared with every indexed face by cosine similarity. A photo
scores by its closest face, as sent or mirrored. Two measured lines split
"the same person" (SAME_PERSON) from "possibly" (POSSIBLY); below the second a
photo is not returned at all. They are the search's own, not the stricter
auto-tag threshold.

Filters are applied in code over one fixed query, so no SQL is ever built
from what was sent; a photo with no known date is left out of a dated search
and counted, never guessed into one.
"""
from __future__ import annotations

import datetime as _dt

import numpy as np

from assistant.photos import faces, imaging, indexer
from assistant.photos.store import PhotoStore

#: every indexed face with its photo's source and date (filtered in code)
_ALL_FACES = ("SELECT f.photo_id, f.embedding, p.source_id, p.taken_at, p.rel_path "
              "FROM faces f JOIN photos p ON p.id = f.photo_id WHERE f.embedding IS NOT NULL")
#: The search's two lines (cosine of SFace embeddings), measured 2026-12-03 on
#: the user's library: of 17,906 pairs of faces in the SAME photo (so
#: certainly different people), 0.27% score 0.48 or more and 1.03% score 0.40
#: or more. The face model's authors give 0.363 for "same person". The old
#: lines (the auto-tag threshold 0.60, and 0.48 for possibly) dropped most
#: real matches: a search found one photo of a person with ~1,500.
SAME_PERSON = 0.48
POSSIBLY = 0.40
#: periods a search may name, as days back from today
PERIODS = {"week": 7, "month": 31, "year": 366}
MAX_K = 200


class FaceSearchError(ValueError):
    """A refusal said in fixed words."""


def query_hash(image: bytes) -> int | None:
    """The dhash of the picture searched with (to leave the same photo out), or None."""
    try:
        max_bytes, max_pixels = indexer._limits()
        return imaging.dhash(imaging.load_rgb(image, max_bytes=max_bytes, max_pixels=max_pixels, max_side=512))
    except imaging.Skip:
        return None


def query_face(image: bytes, points: list | None = None) -> np.ndarray:
    """The face searched for: the largest face in the picture, embedded as it
    is and mirrored (a front-camera selfie is often stored mirrored), as a 2 x
    128 array; a picture whose face is on its side is turned until one is
    found. FaceSearchError when there is none."""
    if not faces.available():
        raise FaceSearchError("The face models are not installed on this computer.")
    try:
        max_bytes, max_pixels = indexer._limits()             # the same caps as the index
        rgb = imaging.load_rgb(image, max_bytes=max_bytes, max_pixels=max_pixels)
    except imaging.Skip:
        raise FaceSearchError("That picture could not be read.") from None
    # Every way up: a picture that lost its orientation flag still has its face
    # found upright in one of them, and the detector is surest there (sideways,
    # it found a tilted face and matched 14 of 40; upside down, 1 of 40).
    # a line drawn round the person picks which face (a group photo); 0..1 points
    from assistant.photos.objects import mask_from
    mask = mask_from(points, rgb.shape[1], rgb.shape[0]) if points else None
    if points and mask is None:
        raise FaceSearchError("Draw a line all the way round the person.")
    best = None
    for turn in (0, 1, 3, 2):
        found = faces.faces_in(np.ascontiguousarray(np.rot90(rgb, turn)) if turn else rgb)
        if mask is not None:
            m = np.rot90(mask, turn) if turn else mask
            found = [f for f in found if _inside(m, f["box"])]
        if not found:
            continue
        # the box is [x, y, width, height]: the largest face is the widest times the tallest
        # (it was read as corners and could pick a small face in the background)
        face = max(found, key=lambda f: f["box"][2] * f["box"][3])
        if best is None or face["score"] > best["score"] + 0.02:
            best = face
    if best is None:
        raise FaceSearchError("No face was found inside the line." if mask is not None
                              else "No face was found in that picture.")
    biggest = best
    v = np.asarray(biggest["embedding"], dtype=np.float32)
    from assistant import model_protocol
    with model_protocol.hold(model_protocol.BACKGROUND):
        flipped = faces.embed(np.ascontiguousarray(biggest["crop"][:, ::-1]))
    return np.stack([v, np.asarray(flipped, dtype=np.float32)])


def _inside(mask: np.ndarray, box) -> bool:
    """Whether a face's middle is inside the drawn line."""
    x, y = int(box[0] + box[2] / 2), int(box[1] + box[3] / 2)
    return 0 <= y < mask.shape[0] and 0 <= x < mask.shape[1] and bool(mask[y, x])


def span(period: str = "", since: str = "", until: str = "", today: _dt.date | None = None):
    """(first day, last day) a search covers, either from a period or two days; (None, None) for all."""
    today = today or _dt.date.today()
    if period and period != "all":
        if period not in PERIODS:
            raise FaceSearchError("The period is week, month, year or all.")
        return today - _dt.timedelta(days=PERIODS[period]), today
    try:
        first = _dt.date.fromisoformat(since) if since else None
        last = _dt.date.fromisoformat(until) if until else None
    except ValueError:
        raise FaceSearchError("Dates are days, YYYY-MM-DD.") from None
    return first, last


def search(store: PhotoStore, vec: np.ndarray, *, sources: list[str] | None = None, first=None, last=None,
           k: int = 10, allowed: set[str] | None = None, exclude_hash: int | None = None) -> dict:
    """The photos whose closest face is nearest the query face, best first."""
    if not 1 <= k <= MAX_K:
        raise FaceSearchError(f"k is a whole number from 1 to {MAX_K}.")
    vecs = np.atleast_2d(np.asarray(vec, dtype=np.float32))
    vecs = vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9)
    cut = SAME_PERSON
    best: dict[str, tuple[float, str, str]] = {}
    undated: set[str] = set()
    compared = 0
    wanted = set(sources or [])
    with store.conn() as c:
        rows = c.execute(_ALL_FACES).fetchall()
    for r in rows:
        if wanted and r["source_id"] not in wanted:
            continue
        if allowed is not None and r["photo_id"] not in allowed:    # what the words allow
            continue
        day = str(r["taken_at"] or "")[:10]
        if first or last:
            if not day:
                undated.add(r["photo_id"])
                continue
            if (first and day < first.isoformat()) or (last and day > last.isoformat()):
                continue
        e = np.frombuffer(r["embedding"], dtype=np.float32)
        compared += 1
        sim = float((vecs @ (e / (float(np.linalg.norm(e)) or 1.0))).max())     # as sent or mirrored
        if sim > best.get(r["photo_id"], (-2.0,))[0]:
            best[r["photo_id"]] = (sim, day, r["source_id"])
    ranked = sorted(((s, pid, d, src) for pid, (s, d, src) in best.items() if s >= POSSIBLY),
                    reverse=True)[:k + 5]
    same = 0
    if exclude_hash is not None:               # the picture searched with is not an answer
        keep = []
        for x in ranked:
            h = store.thumb_hash(x[1])
            if h is not None and imaging.same_picture(h, exclude_hash):
                same += 1
                continue
            keep.append(x)
        ranked = keep
    ranked = ranked[:k]
    return {"photos": [{"id": pid, "similarity": round(s, 3), "taken": d or None, "source": src,
                        "match": "same person" if s >= cut else "possibly"} for s, pid, d, src in ranked],
            "threshold": round(cut, 3), "undated_left_out": len(undated), "left_out_same": same,
            "faces_compared": compared, "photos_compared": len(best)}
