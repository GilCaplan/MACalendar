"""Find any object by a picture of it, circled (Gil, 2026-12-03: "doesn't need
to be a face, could be any object like a car ... let them circle/hand draw the
object in the image").

Two stages, both local:

1. **Candidates: DINOv2 (ViT-S/14, Apache 2.0).** Every photo gets a few
   384-number vectors in one pass: the whole image (its class token and its
   mean patch) and windows over its patch grid (halves, quarters, a 3x3), so a
   small object in a corner still has a window mostly about it. The circled
   part of the query picture is embedded the same way (its outside greyed),
   and a photo scores by its closest window: cosine similarity.
2. **The same object: SIFT + RANSAC.** The best candidates are re-ranked by
   geometric verification: SIFT keypoints inside the circle are matched with
   each candidate's (Lowe's ratio test), and RANSAC fits one homography
   through them. Many inliers means the same physical thing (that car, that
   poster), not just the same kind of thing, and it moves to the top.

The model file is fetched once by the installer, pinned by SHA-256, into
`<photo models>/objects/`; nothing here downloads. Every run goes through the
model gate at background priority. The query picture is read in memory and
dropped. Filters are applied in code over one fixed query.
"""
from __future__ import annotations

import hashlib
import os
import threading

import numpy as np

from assistant.photos import consent, imaging, vector_index
from assistant.photos.store import PhotoStore

MODEL = "dinov2_small.onnx"
SHA256 = {MODEL: "f22797eabf810a75e41de68d378541ebea372122b25c4ce3ef25ff618250c20a"}
SIDE = 224                      # the model's input; 16x16 patches of 14 px
GRID = SIDE // 14
DIM = 384
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
#: candidates re-ranked by RANSAC, and what counts as the same object
VERIFY_TOP = 60
VERIFY_THREADS = 8
SAME_INLIERS = 15
#: under this similarity a photo is not returned at all
FLOOR = 0.25
MAX_K = 200

_lock = threading.Lock()
_sessions: dict = {}
_run_lock = threading.Lock()
_state: dict = {"running": False, "done": 0, "total": 0, "stopped": None}

_SCHEMA = """CREATE TABLE IF NOT EXISTS object_vecs (
    photo_id TEXT PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    vecs BLOB NOT NULL
)"""
_PENDING = ("SELECT p.id, p.source_id, p.rel_path, p.thumb, s.kind, s.path FROM photos p "
            "JOIN sources s ON s.id = p.source_id "
            "WHERE p.id NOT IN (SELECT photo_id FROM object_vecs)")
_ADD = "INSERT OR REPLACE INTO object_vecs (photo_id, vecs) VALUES (?, ?)"


class ObjectSearchError(ValueError):
    """A refusal said in fixed words."""


def models_dir() -> str:
    from assistant.photos import gazetteer
    return os.path.join(gazetteer.models_dir(), "objects")


def available() -> bool:
    return os.path.isfile(os.path.join(models_dir(), MODEL))


def ensure_table(store: PhotoStore) -> None:
    with store.conn() as c:
        c.execute(_SCHEMA)


def _session():
    from assistant.photos.faces import _providers
    providers = _providers()                    # Settings ▸ GPU's choice, now
    with _lock:
        if "s" in _sessions and _sessions["s"][0] != providers:
            del _sessions["s"]                  # the page moved it
        if "s" not in _sessions:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            opts.intra_op_num_threads = 4
            _sessions["s"] = (providers, ort.InferenceSession(
                os.path.join(models_dir(), MODEL), opts, providers=providers))
        return _sessions["s"][1]


def reset() -> None:
    with _lock:
        _sessions.clear()


# ---------------------------------------------------------------- embedding

#: the windows over the 16x16 patch grid a photo keeps a vector for:
#: (row0, row1, col0, col1) in patches; the whole grid first
def _windows() -> list[tuple[int, int, int, int]]:
    g, h, t = GRID, GRID // 2, GRID // 3
    out = [(0, g, 0, g), (0, h, 0, g), (h, g, 0, g), (0, g, 0, h), (0, g, h, g),
           (g // 4, g - g // 4, g // 4, g - g // 4)]
    out += [(r, r + h, c, c + h) for r in (0, h) for c in (0, h)]
    out += [(r * t, min(g, r * t + t + 1), c * t, min(g, c * t + t + 1)) for r in range(3) for c in range(3)]
    return out


WINDOWS = _windows()


def _prep(rgb: np.ndarray) -> np.ndarray:
    from PIL import Image
    img = Image.fromarray(rgb).convert("RGB").resize((SIDE, SIDE), Image.BICUBIC)
    x = (np.asarray(img, dtype=np.float32) / 255.0 - MEAN) / STD
    return x.transpose(2, 0, 1)[None]


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n == 0, 1, n)


def _tokens(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(class token, patch grid GRID x GRID x DIM) of one image, under the model gate."""
    from assistant import model_protocol
    s = _session()
    with model_protocol.hold(model_protocol.BACKGROUND):
        out = s.run(None, {s.get_inputs()[0].name: _prep(rgb)})[0][0]
    return out[0], out[1:].reshape(GRID, GRID, DIM)


def photo_vectors(rgb: np.ndarray) -> np.ndarray:
    """A photo's vectors: its class token, then one per window (mean patch), unit length."""
    cls, grid = _tokens(rgb)
    vecs = [cls] + [grid[r0:r1, c0:c1].mean(axis=(0, 1)) for r0, r1, c0, c1 in WINDOWS]
    return _unit(np.stack(vecs)).astype(np.float16)


def mask_from(points: list, w: int, h: int) -> np.ndarray | None:
    """The circled area as a boolean mask, from points given as 0..1 of the
    width and height; None when there are fewer than three usable points."""
    from PIL import Image, ImageDraw
    pts = []
    for p in points[:2000] if isinstance(points, list) else []:
        if isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p):
            pts.append((min(max(float(p[0]), 0.0), 1.0) * (w - 1), min(max(float(p[1]), 0.0), 1.0) * (h - 1)))
    if len(pts) < 3:
        return None
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    mask = np.asarray(m) > 0
    return mask if mask.sum() >= 64 else None


def query_vector(rgb: np.ndarray, mask: np.ndarray | None) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """The circled object's vector, and the crop (and its mask) RANSAC matches from."""
    if mask is not None:
        ys, xs = np.nonzero(mask)
        pad = max(4, int(0.05 * max(rgb.shape[:2])))
        y0, y1 = max(0, ys.min() - pad), min(rgb.shape[0], ys.max() + pad + 1)
        x0, x1 = max(0, xs.min() - pad), min(rgb.shape[1], xs.max() + pad + 1)
        crop, cmask = rgb[y0:y1, x0:x1].copy(), mask[y0:y1, x0:x1]
        grey = (MEAN * 255).astype(np.uint8)
        crop[~cmask] = grey                                    # only the object is embedded
    else:
        crop, cmask = rgb, None
    cls, grid = _tokens(crop)
    if cmask is not None:
        from PIL import Image
        small = np.asarray(Image.fromarray(cmask.astype(np.uint8) * 255).resize((GRID, GRID))) > 127
        inside = grid[small] if small.any() else grid.reshape(-1, DIM)
        vec = inside.mean(axis=0)
    else:
        vec = grid.reshape(-1, DIM).mean(axis=0)
    q = _unit(_unit(vec) + _unit(cls))
    return q.astype(np.float32), crop, cmask


# ---------------------------------------------------------------- RANSAC


def _grey(rgb: np.ndarray, side: int = 1024) -> np.ndarray:
    import cv2
    h, w = rgb.shape[:2]
    f = min(1.0, side / max(h, w))
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return cv2.resize(g, (int(w * f), int(h * f))) if f < 1 else g


def query_features(crop: np.ndarray, cmask: np.ndarray | None):
    """SIFT keypoints and descriptors inside the circle, or (None, None)."""
    import cv2
    g = _grey(crop)
    m = None
    if cmask is not None:
        m = cv2.resize(cmask.astype(np.uint8) * 255, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST)
    kp, des = cv2.SIFT_create(nfeatures=1500).detectAndCompute(g, m)
    return (kp, des) if des is not None and len(kp) >= 8 else (None, None)


def inliers(q, rgb: np.ndarray) -> int:
    """How many keypoint matches one homography explains (RANSAC); 0 for none."""
    import cv2
    kq, dq = q
    if dq is None:
        return 0
    kp, des = cv2.SIFT_create(nfeatures=3000).detectAndCompute(_grey(rgb), None)
    if des is None or len(kp) < 8:
        return 0
    good = []
    for pair in cv2.BFMatcher(cv2.NORM_L2).knnMatch(dq, des, k=2):
        if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance:
            good.append(pair[0])
    if len(good) < 8:
        return 0
    src = np.float32([kq[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    dst = np.float32([kp[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    _h, ok = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    return int(ok.sum()) if ok is not None else 0


# ---------------------------------------------------------------- the index


def _image_for(store: PhotoStore, row: dict, side: int = 1600):
    """The pixels of a photo: the original of a granted folder (consent
    re-checked), else the working copy a phone sent (else its thumbnail)."""
    max_bytes, max_pixels = consent._config().max_file_mb * 1024 * 1024, consent._config().max_pixels
    if row["kind"] == consent.FOLDER:
        path = os.path.join(row["path"], row["rel_path"])
        if consent.allowed(store, path) is None:
            return None
        with open(path, "rb") as f:
            data = f.read(max_bytes + 1)
    else:
        tp = store.work_path(row["id"]) or store.thumb_path(row["id"])
        if not tp:
            return None
        with open(tp, "rb") as f:
            data = f.read()
    return imaging.load_rgb(data, max_bytes=max_bytes, max_pixels=max_pixels, max_side=side)


def state() -> dict:
    return {**_state, "models": available()}


def run(store: PhotoStore) -> dict:
    """Give every photo not yet looked at its object vectors. Checkpointed; one run at a time."""
    from assistant.checkpoint import Checkpoint
    if not available():
        return {"started": False, "reason": "object model not installed"}
    if not _run_lock.acquire(blocking=False):
        return {"started": False, "reason": "already running"}
    try:
        ensure_table(store)
        with store.conn() as c:
            pending = [dict(r) for r in c.execute(_PENDING)]
        _state.update(running=True, done=0, total=len(pending), stopped=None)
        ck = Checkpoint(f"photos_objects_{hashlib.sha256(store.path.encode()).hexdigest()[:16]}",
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
                if rgb is not None:
                    vecs = photo_vectors(rgb)
                    with store.conn() as c:
                        rowid = c.execute(_ADD, (row["id"], vecs.tobytes())).lastrowid
                    vector_index.add(store, rowid, vecs.astype(np.float32))    # searchable at once
                ck.record(row["id"], 1 if rgb is not None else 0)
                _state["done"] = i + 1
        finally:
            ck.finish()
        return {"started": True, "photos": _state["done"]}
    finally:
        _state["running"] = False
        _run_lock.release()


def run_in_background(store: PhotoStore) -> bool:
    if _state["running"] or not available():
        return False
    _state.update(running=True)
    threading.Thread(target=run, args=(store,), daemon=True, name="photos-objects").start()
    return True


# ---------------------------------------------------------------- search


def search(store: PhotoStore, image: bytes, points: list | None, *, sources=(), first=None, last=None,
           k: int = 10, allowed: set[str] | None = None) -> dict:
    """The photos with the circled object, best first: each 'same object'
    (RANSAC agrees) or 'similar', with its similarity and inlier count."""
    if not available():
        raise ObjectSearchError("The object model is not installed on this computer.")
    if not 1 <= k <= MAX_K:
        raise ObjectSearchError(f"k is a whole number from 1 to {MAX_K}.")
    try:
        max_bytes, max_pixels = consent._config().max_file_mb * 1024 * 1024, consent._config().max_pixels
        rgb = imaging.load_rgb(image, max_bytes=max_bytes, max_pixels=max_pixels)
    except imaging.Skip:
        raise ObjectSearchError("That picture could not be read.") from None
    mask = mask_from(points or [], rgb.shape[1], rgb.shape[0]) if points else None
    if points and mask is None:
        raise ObjectSearchError("Circle the object with a line around it.")
    q, crop, cmask = query_vector(rgb, mask)
    ensure_table(store)
    picked = set(sources or ())
    scored, left_out = [], 0
    # nearest windows from the FAISS index (vector_index), then the filters in code
    near = vector_index.search(store, q, DIM)
    for sim, r in near:
        if sim < FLOOR:
            break
        if picked and r["source_id"] not in picked:
            continue
        if allowed is not None and r["photo_id"] not in allowed:      # what the words allow
            continue
        if first or last:
            day = str(r["taken_at"] or "")[:10]
            if not day:
                left_out += 1
                continue
            if (first and day < first.isoformat()) or (last and day > last.isoformat()):
                continue
        scored.append((sim, r))
    feats = query_features(crop, cmask)
    # the picture searched with, if it is in the library, is not an answer (Gil:
    # "it shouldn't find a duplicate"): its thumbnail hashes the same
    mine = imaging.dhash(rgb)
    same = [n for n, (_s, r) in enumerate(scored[:max(VERIFY_TOP, k) + 5])
            if (h := store.thumb_hash(r["photo_id"])) is not None and imaging.same_picture(h, mine)]
    scored = [x for n, x in enumerate(scored) if n not in set(same)]
    top = scored[:max(VERIFY_TOP, k)]

    def check(item):
        n, (sim, r) = item
        if n >= VERIFY_TOP or feats[1] is None:
            return 0
        try:
            img = _image_for(store, r | {"id": r["photo_id"]}, side=1024)
            return inliers(feats, img) if img is not None else 0
        except (imaging.Skip, OSError):
            return 0

    # the candidates are opened and matched side by side: OpenCV and the image
    # decoders let go of the GIL, so 60 checks take about a second, not ten
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=VERIFY_THREADS) as pool:
        found = list(pool.map(check, enumerate(top)))
    out = []
    for (sim, r), hits in zip(top, found, strict=True):
        score = sim + 0.5 * min(hits, 60) / 60
        out.append({"id": r["photo_id"], "taken": r["taken_at"] or "", "similarity": round(sim, 3),
                    "inliers": hits, "score": round(score, 3),
                    "match": "same object" if hits >= SAME_INLIERS else "similar"})
    out.sort(key=lambda p: -p["score"])
    return {"photos": out[:k], "undated_left_out": left_out, "looked_at": len(near), "left_out_same": len(same),
            "circled": mask is not None}
