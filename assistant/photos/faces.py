"""Faces: detection (YuNet, MIT) and a 128-number embedding (SFace, Apache 2.0).

Both are ONNX files the installer downloads once into the machine's
photo-models folder (`<MACALENDAR_PHOTO_MODELS>/faces/`), checked against a
pinned SHA-256; nothing here fetches anything. Without them there is no face
work and the tab says so. Licences are recorded in DECISION.md.

Where it runs (DECISION.md (b)): `photos.face_device: cuda` uses the CUDA
provider on `photos.gpu_index` ONLY (the PC keeps its second GPU idle) when
onnxruntime has it, else the CPU. Every model run happens inside
`model_protocol.hold()` at BACKGROUND priority, so face work never delays a
voice command.

The detector's output is decoded here (anchor-free, strides 8/16/32, as the
model's authors describe it), and a face is aligned to the standard 112x112
five-point template before it is embedded.
"""
from __future__ import annotations

import os
import threading

import numpy as np

DETECTOR = "face_detection_yunet_2023mar.onnx"
EMBEDDER = "face_recognition_sface_2021dec.onnx"
SHA256 = {
    DETECTOR: "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    EMBEDDER: "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}
INPUT = 640
STRIDES = (8, 16, 32)
SCORE_MIN = 0.8
NMS_IOU = 0.3
MIN_FACE_PX = 24
#: the five-point template the embedder was trained on (eyes, nose, mouth corners)
TEMPLATE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                     [41.5493, 92.3655], [70.7299, 92.2041]], dtype=np.float64)

_lock = threading.Lock()
_sessions: dict = {}


def models_dir() -> str:
    from assistant.photos import gazetteer
    return os.path.join(gazetteer.models_dir(), "faces")


def available() -> bool:
    return all(os.path.isfile(os.path.join(models_dir(), f)) for f in (DETECTOR, EMBEDDER))


def _providers():
    import onnxruntime as ort

    from assistant.gpu import placement
    from assistant.photos.consent import _config
    cfg = _config()
    device, index, _why = placement.device_for("app:photos", cfg.face_device, int(cfg.gpu_index))
    if device == "cuda" and "CUDAExecutionProvider" in ort.get_available_providers():
        return [("CUDAExecutionProvider", {"device_id": index}), "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _session(name: str):
    providers = _providers()
    with _lock:
        if name in _sessions and _sessions[name][0] != providers:
            del _sessions[name]                 # Settings ▸ GPU moved it
        if name not in _sessions:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.log_severity_level = 3
            opts.intra_op_num_threads = 2
            _sessions[name] = (providers, ort.InferenceSession(
                os.path.join(models_dir(), name), opts, providers=providers))
        return _sessions[name][1]


def reset() -> None:
    with _lock:
        _sessions.clear()


# ---------------------------------------------------------------- detection

def letterbox(rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """The image scaled to fit INPUT x INPUT (top-left, zero padding), as the
    detector's NCHW BGR float input, and the scale used."""
    from PIL import Image
    h, w = rgb.shape[:2]
    scale = INPUT / max(h, w)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    small = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.BILINEAR))
    canvas = np.zeros((INPUT, INPUT, 3), dtype=np.float32)
    canvas[:nh, :nw] = small[:, :, ::-1]
    return canvas.transpose(2, 0, 1)[None], scale


def decode(outputs: dict, scale: float, score_min: float = SCORE_MIN) -> list[dict]:
    """The detector's raw outputs as faces in ORIGINAL image pixels."""
    found = []
    for s in STRIDES:
        cols = INPUT // s
        cls = np.clip(outputs[f"cls_{s}"][0, :, 0], 0, 1)
        obj = np.clip(outputs[f"obj_{s}"][0, :, 0], 0, 1)
        score = np.sqrt(cls * obj)
        keep = np.nonzero(score >= score_min)[0]
        if not len(keep):
            continue
        bbox = outputs[f"bbox_{s}"][0, keep]
        kps = outputs[f"kps_{s}"][0, keep]
        r, c = keep // cols, keep % cols
        cx, cy = (c + bbox[:, 0]) * s, (r + bbox[:, 1]) * s
        bw, bh = np.exp(bbox[:, 2]) * s, np.exp(bbox[:, 3]) * s
        for i in range(len(keep)):
            pts = np.stack([(kps[i, 0::2] + c[i]) * s, (kps[i, 1::2] + r[i]) * s], axis=1)
            found.append({"box": [float((cx[i] - bw[i] / 2) / scale), float((cy[i] - bh[i] / 2) / scale),
                                  float(bw[i] / scale), float(bh[i] / scale)],
                          "kps": (pts / scale).tolist(), "score": float(score[keep[i]])})
    return nms(found)


def _iou(a, b) -> float:
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def nms(faces: list[dict], iou: float = NMS_IOU) -> list[dict]:
    out: list[dict] = []
    for f in sorted(faces, key=lambda f: -f["score"]):
        if all(_iou(f["box"], g["box"]) < iou for g in out):
            out.append(f)
    return out


def detect(rgb: np.ndarray) -> list[dict]:
    sess = _session(DETECTOR)
    blob, scale = letterbox(rgb)
    names = [o.name for o in sess.get_outputs()]
    outs = dict(zip(names, sess.run(names, {sess.get_inputs()[0].name: blob})))
    return [f for f in decode(outs, scale) if min(f["box"][2], f["box"][3]) >= MIN_FACE_PX]


# ---------------------------------------------------------------- alignment + embedding

def similarity_transform(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """The 2x3 similarity (rotation, uniform scale, shift) taking src points
    onto dst points in the least-squares sense (Umeyama)."""
    src, dst = np.asarray(src, np.float64), np.asarray(dst, np.float64)
    ms, md = src.mean(0), dst.mean(0)
    s0, d0 = src - ms, dst - md
    cov = d0.T @ s0 / len(src)
    u, d, vt = np.linalg.svd(cov)
    sign = np.eye(2)
    if np.linalg.det(u) * np.linalg.det(vt) < 0:
        sign[1, 1] = -1
    rot = u @ sign @ vt
    var = (s0 ** 2).sum() / len(src)
    scale = (d * np.diag(sign)).sum() / var if var > 0 else 1.0
    m = np.zeros((2, 3))
    m[:, :2] = scale * rot
    m[:, 2] = md - scale * rot @ ms
    return m


def align(rgb: np.ndarray, kps) -> np.ndarray:
    """A 112x112 RGB crop with the five points on the template."""
    from PIL import Image
    m = similarity_transform(np.asarray(kps), TEMPLATE)
    full = np.vstack([m, [0, 0, 1]])
    inv = np.linalg.inv(full)[:2]
    img = Image.fromarray(rgb).transform((112, 112), Image.AFFINE, tuple(inv.ravel()),
                                         resample=Image.BILINEAR)
    return np.asarray(img)


def embed(face112: np.ndarray) -> np.ndarray:
    sess = _session(EMBEDDER)
    blob = face112.astype(np.float32).transpose(2, 0, 1)[None]
    vec = sess.run(None, {sess.get_inputs()[0].name: blob})[0][0].astype(np.float32)
    n = float(np.linalg.norm(vec))
    return vec / n if n > 0 else vec


def faces_in(rgb: np.ndarray) -> list[dict]:
    """Every face in an RGB image: box, score, a 112px crop and the embedding.
    The model runs under the gate at background priority."""
    from assistant import model_protocol
    with model_protocol.hold(model_protocol.BACKGROUND):
        found = detect(rgb)
        for f in found:
            crop = align(rgb, f["kps"])
            f["crop"] = crop
            f["embedding"] = embed(crop)
    return found
