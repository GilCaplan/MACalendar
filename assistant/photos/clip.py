"""Words that describe what is IN a photo ("beach", "handwritten notes", "a red
car"): CLIP (OpenAI, MIT; ViT-B/16, the ONNX export), local (DECISION.md (e)).

Every photo gets one 512-number vector from the image encoder, kept in
photos.db (`clip_vecs`, removed with its photo). A search's free words go
through the text encoder, as "a photo of <words>", and photos are ranked by
cosine similarity: a brute-force product over the library's vectors (6,700
photos x 512 is instant; a FAISS index is the step if it ever is not).

The model files are fetched once by the installer into `<photo models>/clip/`,
pinned by SHA-256; nothing here downloads. Runs go through the model gate at
background priority. The words are the user's own text, used only as model
input, never as SQL.
"""
from __future__ import annotations

import hashlib
import os
import threading

import numpy as np

from assistant.photos import consent, imaging
from assistant.photos.store import PhotoStore

VISION = "vision_model.onnx"
TEXT = "text_model.onnx"
TOKENIZER = "tokenizer.json"
SHA256 = {
    VISION: "b5170b47c0ecc667c9af5b42ed460c341377706d1466d177798c65fe49ea1e6b",
    TEXT: "19f40c7988af119fc50dabfe8015da8595c0372000e2c1f1a6289e35930577aa",
    TOKENIZER: "72ed5c96db5729294468543e4bc75fce14ca63f58e37300290189ba1c1e52b85",
}
SIDE = 224
DIM = 512
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
MAX_TOKENS = 77
READERS = 4

_lock = threading.Lock()
_sessions: dict = {}
_run_lock = threading.Lock()
_state: dict = {"running": False, "done": 0, "total": 0, "stopped": None}
_matrix: dict = {}              # store path -> (count, ids, matrix) for searching

_SCHEMA = """CREATE TABLE IF NOT EXISTS clip_vecs (
    photo_id TEXT PRIMARY KEY REFERENCES photos(id) ON DELETE CASCADE,
    vec BLOB NOT NULL
)"""
_PENDING = ("SELECT p.id, p.source_id, p.rel_path, p.thumb, s.kind, s.path FROM photos p "
            "JOIN sources s ON s.id = p.source_id "
            "WHERE p.id NOT IN (SELECT photo_id FROM clip_vecs)")
_ADD = "INSERT OR REPLACE INTO clip_vecs (photo_id, vec) VALUES (?, ?)"
_ALL = "SELECT photo_id, vec FROM clip_vecs"
_COUNT = "SELECT COUNT(*) FROM clip_vecs"


def models_dir() -> str:
    from assistant.photos import gazetteer
    return os.path.join(gazetteer.models_dir(), "clip")


def available() -> bool:
    return all(os.path.isfile(os.path.join(models_dir(), f)) for f in (VISION, TEXT, TOKENIZER))


def ensure_table(store: PhotoStore) -> None:
    with store.conn() as c:
        c.execute(_SCHEMA)


def _session(name: str):
    from assistant.photos.faces import _providers
    providers = _providers()                    # Settings ▸ GPU's choice, now
    with _lock:
        if name in _sessions and _sessions[name][0] != providers:
            del _sessions[name]                 # the page moved it
        if name not in _sessions:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            opts.intra_op_num_threads = 4
            _sessions[name] = (providers, ort.InferenceSession(
                os.path.join(models_dir(), name), opts, providers=providers))
        return _sessions[name][1]


def _tokenizer():
    with _lock:
        if "tok" not in _sessions:
            from tokenizers import Tokenizer
            _sessions["tok"] = Tokenizer.from_file(os.path.join(models_dir(), TOKENIZER))
        return _sessions["tok"]


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n == 0, 1, n)


def _prep(rgb: np.ndarray) -> np.ndarray:
    """CLIP's own preparation: shortest side to 224 (bicubic), centre crop, normalise."""
    from PIL import Image
    img = Image.fromarray(rgb).convert("RGB")
    w, h = img.size
    f = SIDE / min(w, h)
    img = img.resize((max(SIDE, round(w * f)), max(SIDE, round(h * f))), Image.BICUBIC)
    w, h = img.size
    x, y = (w - SIDE) // 2, (h - SIDE) // 2
    a = (np.asarray(img.crop((x, y, x + SIDE, y + SIDE)), dtype=np.float32) / 255.0 - MEAN) / STD
    return a.transpose(2, 0, 1)[None]


def image_vector(rgb: np.ndarray) -> np.ndarray:
    from assistant import model_protocol
    s = _session(VISION)
    with model_protocol.hold(model_protocol.BACKGROUND):
        v = s.run(None, {"pixel_values": _prep(rgb)})[0][0]
    return _unit(v.astype(np.float32))


def text_vector(words: str) -> np.ndarray:
    """The words as CLIP reads them, prompted as 'a photo of ...'."""
    from assistant import model_protocol
    text = " ".join(str(words).split())[:200]
    prompt = text if text.lower().startswith(("a photo", "a picture", "an image")) else f"a photo of {text}"
    ids = _tokenizer().encode(prompt).ids[:MAX_TOKENS]
    if ids and ids[-1] != 49407:                     # keep the end token when cut
        ids[-1] = 49407
    s = _session(TEXT)
    with model_protocol.hold(model_protocol.BACKGROUND):
        v = s.run(None, {"input_ids": np.asarray([ids], dtype=np.int64)})[0][0]
    return _unit(v.astype(np.float32))


# ---------------------------------------------------------------- the index


def state() -> dict:
    return {**_state, "models": available()}


def run(store: PhotoStore) -> dict:
    """Give every photo not yet seen its CLIP vector. Checkpointed; one run at a time."""
    from assistant.checkpoint import Checkpoint
    from assistant.photos.objects import _image_for
    if not available():
        return {"started": False, "reason": "word model not installed"}
    if not _run_lock.acquire(blocking=False):
        return {"started": False, "reason": "already running"}
    try:
        ensure_table(store)
        with store.conn() as c:
            pending = [dict(r) for r in c.execute(_PENDING)]
        _state.update(running=True, done=0, total=len(pending), stopped=None)
        ck = Checkpoint(f"photos_clip_{hashlib.sha256(store.path.encode()).hexdigest()[:16]}", total=len(pending))
        def read(row):
            try:
                return _image_for(store, row, side=640)
            except (imaging.Skip, OSError):
                return None

        # photos are read (HEIC decoding is the slow part, 0.4 s) by four threads
        # while the model embeds the ones already read: about 3x faster than in turn
        from concurrent.futures import ThreadPoolExecutor
        try:
            with ThreadPoolExecutor(max_workers=READERS) as pool:
                for start in range(0, len(pending), 32):
                    if consent.paused(store):
                        _state["stopped"] = "paused"
                        break
                    chunk = pending[start:start + 32]
                    for row, rgb in zip(chunk, pool.map(read, chunk), strict=True):
                        if rgb is not None:
                            with store.conn() as c:
                                c.execute(_ADD, (row["id"], image_vector(rgb).astype(np.float16).tobytes()))
                        ck.record(row["id"], 1 if rgb is not None else 0)
                        _state["done"] += 1
        finally:
            ck.finish()
        return {"started": True, "photos": _state["done"]}
    finally:
        _state["running"] = False
        _run_lock.release()


def _library(store: PhotoStore) -> tuple[list[str], np.ndarray]:
    """Every photo's vector as one matrix, cached until the count changes."""
    ensure_table(store)
    with store.conn() as c:
        n = int(c.execute(_COUNT).fetchone()[0])
    got = _matrix.get(store.path)
    if got and got[0] == n:
        return got[1], got[2]
    with store.conn() as c:
        rows = c.execute(_ALL).fetchall()
    ids = [r[0] for r in rows]
    m = np.stack([np.frombuffer(r[1], dtype=np.float16).astype(np.float32) for r in rows]) if rows \
        else np.zeros((0, DIM), np.float32)
    _matrix[store.path] = (n, ids, m)
    return ids, m


def scores(store: PhotoStore, words: str, ids: list[str] | None = None) -> dict[str, float]:
    """{photo id: cosine} of the words against the photos (all, or `ids`)."""
    all_ids, m = _library(store)
    if not all_ids:
        return {}
    s = m @ text_vector(words)
    if ids is None:
        return dict(zip(all_ids, s.tolist(), strict=True))
    want = set(ids)
    return {i: float(v) for i, v in zip(all_ids, s, strict=True) if i in want}


def best(store: PhotoStore, words: str, *, allowed: set[str] | None = None, k: int = 40) -> list[tuple[str, float]]:
    """The photos that look most like the words, best first, within `allowed` (None = all).
    A photo is kept only if it scores close to the best one (RELATIVE) and above
    an absolute floor, so words matching nothing bring back little."""
    sc = scores(store, words)
    ranked = sorted(((v, i) for i, v in sc.items() if allowed is None or i in allowed), reverse=True)
    if not ranked:
        return []
    top = ranked[0][0]
    return [(i, round(v, 4)) for v, i in ranked[:k] if v >= max(FLOOR, top - RELATIVE)]


#: CLIP cosines for a photo of what was said sit around 0.25-0.35; these keep
#: what is near the best match and drop the tail (set by looking, see RESULTS)
FLOOR = 0.20
RELATIVE = 0.06


# ---------------------------------------------------------------- hiding shirtless photos

#: Gil, 2026-12-03: "perhaps filter over photos which are shirtless". Only a
#: photo with a detected face is checked (without a person, CLIP's two answers
#: are both noise: the first try flagged circuit boards, food and the sea). Its
#: vector is compared with the two sets of descriptions below, averaged, on
#: CLIP's own scale; HIDE_AT was set by looking at the library ranked by score:
#: of the 49 at 0.95 or more, about 45 were shirtless (a dark shot and a
#: magazine cover were not); below, false alarms grow fast. A few borderline
#: shirtless photos stay visible.
SHIRTLESS = ("a photo of a shirtless man", "a photo of a man with no shirt on, bare chest", "a topless person",
             "a man with a bare torso")
DRESSED = ("a photo of a man wearing a shirt", "a photo of a person wearing a t-shirt",
           "a photo of a person wearing a jacket or sweater", "a photo of a person in clothes")
HIDE_AT = 0.95
_FACED = "SELECT DISTINCT photo_id FROM faces"
_hide: dict = {}                # store path -> (count, set of ids)


def shirtless_scores(store: PhotoStore) -> dict[str, float]:
    """{photo id: 0..1}, how surely each photo with a face shows someone without a shirt."""
    ids, m = _library(store)
    if not ids:
        return {}
    with store.conn() as c:
        faced = {r[0] for r in c.execute(_FACED)}
    keep = [i for i, pid in enumerate(ids) if pid in faced]
    if not keep:
        return {}
    sub = m[keep]
    a = sub @ _unit(np.stack([text_vector(t) for t in SHIRTLESS])).T
    b = sub @ _unit(np.stack([text_vector(t) for t in DRESSED])).T
    p = 1 / (1 + np.exp(np.clip(100 * (b.mean(axis=1) - a.mean(axis=1)), -50, 50)))
    return {ids[i]: float(v) for i, v in zip(keep, p, strict=True)}


def hidden(store: PhotoStore) -> set[str]:
    """The photos a search leaves out while Hide shirtless photos is on."""
    ids, _m = _library(store)
    got = _hide.get(store.path)
    if got and got[0] == len(ids):
        return got[1]
    out = {i for i, p in shirtless_scores(store).items() if p >= HIDE_AT}
    _hide[store.path] = (len(ids), out)
    return out


# ---------------------------------------------------------------- folding bursts

#: Near-identical shots: taken within BURST_S seconds of each other and alike by
#: at least BURST_ALIKE. Measured on the owner's 8,576 dated photos (2026-12-22):
#: from 0.96 up every pair looked at was one shot taken twice; between 0.93 and
#: 0.95 some were not (a third person in the frame, two pages of one document);
#: no two photos a day or more apart came above 0.89.
BURST_S = 15
BURST_ALIKE = 0.96


def _when(text):
    import datetime as _dt
    try:
        return _dt.datetime.fromisoformat(str(text)[:19]) if text else None
    except ValueError:
        return None


def bursts(store: PhotoStore, photos: list) -> tuple[list, int]:
    """Results with each burst's later shots folded into its first: the one
    kept says how many (`similar`). And how many were folded. A photo with no
    date or no vector is never folded."""
    if len(photos) < 2:
        return photos, 0
    ids, m = _library(store)
    row = {pid: i for i, pid in enumerate(ids)}
    asked = [str(p["id"]) for p in photos]
    with store.conn() as c:
        when = {r[0]: _when(r[1]) for r in c.execute(
            f"SELECT id, taken_at FROM photos WHERE id IN ({','.join('?' * len(asked))})", asked)}
    kept, out = [], []
    for p in photos:
        i, t = row.get(str(p["id"])), when.get(str(p["id"]))
        if i is not None and t is not None:
            v = _unit(m[i])
            twin = next((k for k in kept if abs((t - k[1]).total_seconds()) <= BURST_S
                         and float(v @ k[0]) >= BURST_ALIKE), None)
            if twin is not None:
                twin[2]["similar"] = int(twin[2].get("similar") or 0) + 1
                continue
            kept.append((v, t, p))
        out.append(p)
    return out, len(photos) - len(out)
