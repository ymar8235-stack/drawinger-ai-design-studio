"""Shared model singletons: face landmarks, selfie segmentation, U^2-Net alpha, Real-ESRGAN.

All models are CPU-friendly and commercially licensed (see MODEL_SELECTION.md).
"""
from __future__ import annotations

import os
import cv2
import numpy as np

_MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")

_landmarker = None
_segmenter = None
_ort_sessions: dict[str, "object"] = {}

# Low-memory hosts (e.g. Render free 512 MB): U^2-Net cannot fit (session +
# activations peak ~480-820 MB), so alpha comes from the bundled 16 MB
# MediaPipe selfie multiclass segmenter instead, and ONNX sessions use
# thread/arena-thrifty options. Quality note: MediaPipe alpha is good for
# people and clear subjects, rougher on fine detail than U^2-Net.
LOW_MEM = os.environ.get("DRAWINGER_LOW_MEM") == "1"


def unload():
    """Free all cached models (call between pipeline stages in one process)."""
    global _landmarker, _segmenter
    _ort_sessions.clear()
    _landmarker = None
    _segmenter = None
    import gc
    gc.collect()


def models_dir() -> str:
    return _MODELS_DIR


# ---------------------------------------------------------------- face landmarks
def face_landmarks(bgr: np.ndarray):
    """478-point face landmarks as (N,2) float pixel coords, or None.

    Uses MediaPipe Face Landmarker (Apache-2.0). Landmark indices follow the
    canonical MediaPipe face-mesh topology.
    """
    global _landmarker
    import mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision
    if _landmarker is None:
        opts = vision.FaceLandmarkerOptions(
            base_options=mpp.BaseOptions(model_asset_path=os.path.join(_MODELS_DIR, "face_landmarker.task")),
            num_faces=1)
        _landmarker = vision.FaceLandmarker.create_from_options(opts)
    rgb = cv2.cvtColor(bgr[..., :3], cv2.COLOR_BGR2RGB)
    res = _landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not res.face_landmarks:
        return None
    h, w = bgr.shape[:2]
    pts = np.array([[l.x * w, l.y * h] for l in res.face_landmarks[0]], np.float32)
    return pts


# MediaPipe canonical region indices (subset, stable across versions)
LM = {
    "lips_outer": [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146],
    "left_eye": [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7],
    "right_eye": [263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249],
    "left_brow": [70, 63, 105, 66, 107, 55, 65, 52, 53, 46],
    "right_brow": [300, 293, 334, 296, 336, 285, 295, 282, 283, 276],
    "nose_tip": [1, 2, 98, 327, 4, 5, 195, 197],
    "forehead": [10, 151, 9, 107, 66, 105, 336, 296, 334, 299],
    "face_oval": [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365,
                  379, 378, 400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93,
                  234, 127, 162, 21, 54, 103, 67, 109],
    "left_cheek": [205, 50, 187, 201, 200, 199, 208, 216],
    "right_cheek": [425, 280, 411, 421, 420, 424, 428, 436],
}


def region_mask(shape, pts: np.ndarray, indices: list[int], dilate: int = 0) -> np.ndarray:
    """Binary (uint8 0/255) convex-hull mask of a landmark region."""
    h, w = shape[:2]
    m = np.zeros((h, w), np.uint8)
    poly = pts[indices].astype(np.int32)
    hull = cv2.convexHull(poly)
    cv2.fillConvexPoly(m, hull, 255)
    if dilate > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate, dilate))
        m = cv2.dilate(m, k)
    return m


# ---------------------------------------------------------------- selfie segmentation (multiclass)
def selfie_segment(bgr: np.ndarray) -> np.ndarray:
    """Per-pixel class map from MediaPipe Selfie Multiclass (Apache-2.0).

    Classes: 0 background, 1 hair, 2 body-skin, 3 face-skin, 4 clothes, 5 others.
    Returns float32 array (H,W,6) of per-class confidence at original size.
    """
    global _segmenter
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision
    import mediapipe as mp
    if _segmenter is None:
        opts = vision.ImageSegmenterOptions(
            base_options=mpp.BaseOptions(model_asset_path=os.path.join(_MODELS_DIR, "selfie_multiclass.tflite")),
            output_category_mask=False, output_confidence_masks=True)
        _segmenter = vision.ImageSegmenter.create_from_options(opts)
    rgb = cv2.cvtColor(bgr[..., :3], cv2.COLOR_BGR2RGB)
    res = _segmenter.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    conf = res.confidence_masks
    h, w = bgr.shape[:2]
    out = np.stack([cv2.resize(c.numpy_view(), (w, h)) for c in conf], axis=-1).astype(np.float32)
    return out


def skin_mask(bgr: np.ndarray, face_pts: np.ndarray | None = None,
              extra_protect: bool = True) -> tuple[np.ndarray, dict]:
    """Float32 skin mask in [0,1] with facial features protected.

    Returns (mask, info) where info holds region masks for QA and relighting.
    """
    h, w = bgr.shape[:2]
    seg = selfie_segment(bgr)
    skin = seg[..., 2] + seg[..., 3]                      # body + face skin
    hair = seg[..., 1]
    mask = np.clip(skin - 0.5 * hair, 0, 1)
    info: dict = {"seg": seg}
    if face_pts is not None:
        oval = region_mask((h, w), face_pts, LM["face_oval"], dilate=0)
        # keep only skin inside the (slightly expanded) face oval + body skin below
        oval_soft = cv2.GaussianBlur(oval.astype(np.float32) / 255, (0, 0), 5)
        face_skin = mask * oval_soft
        body_skin = mask * (1 - oval_soft) * (seg[..., 2] > 0.35)
        mask = np.clip(face_skin + body_skin, 0, 1)
        protect = np.zeros((h, w), np.uint8)
        for key in ("lips_outer", "left_eye", "right_eye", "left_brow", "right_brow"):
            protect |= region_mask((h, w), face_pts, LM[key], dilate=max(2, h // 200))
        # nostrils small protection
        nose = region_mask((h, w), face_pts, LM["nose_tip"], dilate=0)
        info.update({"protect": protect, "oval": oval, "nose": nose,
                     "pts": face_pts})
        mask *= (1 - protect.astype(np.float32) / 255 * 0.97)
    mask = cv2.GaussianBlur(mask, (0, 0), 2)
    return np.clip(mask, 0, 1).astype(np.float32), info


# ---------------------------------------------------------------- U^2-Net alpha
def _ort_session(name: str):
    import onnxruntime as ort
    if name not in _ort_sessions:
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        so.enable_mem_pattern = False
        so.enable_cpu_mem_arena = False
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        _ort_sessions[name] = ort.InferenceSession(
            os.path.join(_MODELS_DIR, name), sess_options=so,
            providers=["CPUExecutionProvider"])
    return _ort_sessions[name]


def mediapipe_alpha(bgr: np.ndarray) -> np.ndarray:
    """Low-memory foreground alpha from MediaPipe selfie multiclass (16 MB):
    foreground = 1 - background confidence, edges softened."""
    conf = selfie_segment(bgr)
    a = 1.0 - conf[..., 0]
    a = cv2.GaussianBlur(a, (0, 0), 2)
    return np.clip(a, 0, 1).astype(np.float32)


def u2net_alpha(bgr: np.ndarray, human: bool = False, input_size: int = 320) -> np.ndarray:
    """Foreground alpha in [0,1] float32 at original resolution (U^2-Net, Apache-2.0)."""
    if LOW_MEM:
        return mediapipe_alpha(bgr)
    model = "u2net_human_seg.onnx" if human else "u2net.onnx"
    sess = _ort_session(model)
    img = bgr[..., :3]
    h, w = img.shape[:2]
    x = cv2.resize(img, (input_size, input_size)).astype(np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    x = x.transpose(2, 0, 1)[None]
    y = sess.run(None, {sess.get_inputs()[0].name: x})[0][0, 0]
    y = (y - y.min()) / (y.max() - y.min() + 1e-8)
    return cv2.resize(y, (w, h)).astype(np.float32)


# ---------------------------------------------------------------- Real-ESRGAN
def realesr_x4(tile_bgr: np.ndarray, denoise_strength: float = 1.0) -> np.ndarray:
    """4x super-resolve one tile (uint8 BGR -> uint8 BGR)."""
    sess = _ort_session("realesr-general-x4v3.onnx")
    x = tile_bgr[..., :3].astype(np.float32)[:, :, ::-1] / 255.0   # BGR->RGB
    x = x.transpose(2, 0, 1)[None]
    y = sess.run(None, {sess.get_inputs()[0].name: x})[0][0].transpose(1, 2, 0)
    y = np.clip(y, 0, 1)[:, :, ::-1]                                # RGB->BGR
    return (y * 255.0 + 0.5).astype(np.uint8)


def upscale4_tiled(bgr: np.ndarray, tile: int = 192, pad: int = 12,
                   progress=None) -> np.ndarray:
    """Tiled 4x upscale that stays inside the 2 GB RAM budget."""
    img = bgr[..., :3]
    h, w = img.shape[:2]
    out = np.zeros((h * 4, w * 4, 3), np.uint8)
    step = tile - 2 * pad
    done = 0
    total = ((h + step - 1) // step) * ((w + step - 1) // step)
    for y0 in range(0, h, step):
        for x0 in range(0, w, step):
            ys, xs = max(0, y0 - pad), max(0, x0 - pad)
            ye, xe = min(h, y0 + step + pad), min(w, x0 + step + pad)
            up = realesr_x4(img[ys:ye, xs:xe])
            oy, ox = (y0 - ys) * 4, (x0 - xs) * 4
            ch, cw = (min(ye, y0 + step) - y0) * 4, (min(xe, x0 + step) - x0) * 4
            out[y0 * 4:y0 * 4 + ch, x0 * 4:x0 * 4 + cw] = up[oy:oy + ch, ox:ox + cw]
            done += 1
            if progress:
                progress(done, total)
    return out
