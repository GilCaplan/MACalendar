"""Find a person by a picture of them (Gil, 2026-12-03): "the input is a
picture of my face, find all the images with my face in them", in the folders
picked, in the last month or year or any span.

The query picture is read once, in memory, never stored: its largest face is
embedded with the same models as the index (faces.faces_in, under the model
gate), then compared with every indexed face by cosine similarity. A photo
scores by its closest face. The person's threshold (people.threshold, read off
the user's own labels when there are enough) splits "the same person" from
"possibly"; below a floor a photo is not returned at all.

Filters are applied in code over one fixed query, so no SQL is ever built
from what was sent; a photo with no known date is left out of a dated search
and counted, never guessed into one.
"""
from __future__ import annotations

import datetime as _dt

import numpy as np

from assistant.photos import faces, imaging, indexer, people
from assistant.photos.store import PhotoStore

#: every indexed face with its photo's source and date (filtered in code)
_ALL_FACES = ("SELECT f.photo_id, f.embedding, p.source_id, p.taken_at, p.rel_path "
              "FROM faces f JOIN photos p ON p.id = f.photo_id WHERE f.embedding IS NOT NULL")
#: under this much below the person threshold a photo is not shown at all
POSSIBLE_MARGIN = 0.12
#: periods a search may name, as days back from today
PERIODS = {"week": 7, "month": 31, "year": 366}
MAX_K = 100


class FaceSearchError(ValueError):
    """A refusal said in fixed words."""


def query_hash(image: bytes) -> int | None:
    """The dhash of the picture searched with (to leave the same photo out), or None."""
    try:
        max_bytes, max_pixels = indexer._limits()
        return imaging.dhash(imaging.load_rgb(image, max_bytes=max_bytes, max_pixels=max_pixels, max_side=512))
    except imaging.Skip:
        return None


def query_face(image: bytes) -> np.ndarray:
    """The embedding of the largest face in the picture, or FaceSearchError."""
    if not faces.available():
        raise FaceSearchError("The face models are not installed on this computer.")
    try:
        max_bytes, max_pixels = indexer._limits()             # the same caps as the index
        rgb = imaging.load_rgb(image, max_bytes=max_bytes, max_pixels=max_pixels)
    except imaging.Skip:
        raise FaceSearchError("That picture could not be read.") from None
    found = faces.faces_in(rgb)
    if not found:
        raise FaceSearchError("No face was found in that picture.")
    biggest = max(found, key=lambda f: (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1]))
    return np.asarray(biggest["embedding"], dtype=np.float32)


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
    vec = vec / (float(np.linalg.norm(vec)) or 1.0)
    cut = people.threshold(store)
    best: dict[str, tuple[float, str, str]] = {}
    undated: set[str] = set()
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
        sim = float(np.frombuffer(r["embedding"], dtype=np.float32) @ vec)
        if sim > best.get(r["photo_id"], (-2.0,))[0]:
            best[r["photo_id"]] = (sim, day, r["source_id"])
    ranked = sorted(((s, pid, d, src) for pid, (s, d, src) in best.items() if s >= cut - POSSIBLE_MARGIN),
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
            "threshold": round(cut, 3), "undated_left_out": len(undated), "left_out_same": same}
