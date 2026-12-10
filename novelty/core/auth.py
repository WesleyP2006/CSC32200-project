"""Biometric login (face). Backend only: no GUI code in here.

YOLO finds the face, then OpenCV's SFace model turns it into numbers that identify the person.

Face encodings (128 numbers per photo) are stored in data/faces/<user_id>.json and
the user's "face_ref" field points at that file (relative to the data folder).
"""
import json
import os

from ..errors import NoveltyError

MATCH = 0.55      # cosine similarity needed. In our tests the same person scored 0.56+, two different people up to 0.50
MIN_SAMPLES = 2   # usable photos needed to enrol
FACE_CONFIDENCE = 0.5   # how sure YOLO must be that something is a face
MODELS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models"))  # YOLO: lindevs/yolov8-face; the rest: OpenCV model zoo

_models = None


def _lib():
    """Return (cv2, YOLO face finder, face aligner, face recognizer), loaded once."""
    global _models
    if _models is None:
        try:
            import cv2
            import numpy as np
        except ImportError as e:
            raise NoveltyError("Face recognition is not installed (see requirements.txt)") from e

        def model(name):  # read it here: on Windows, OpenCV cannot open a path with an accent in it
            with open(os.path.join(MODELS, name), "rb") as fh:
                return np.frombuffer(fh.read(), np.uint8)

        no_config = np.empty(0, np.uint8)
        try:
            _models = (cv2,
                       cv2.dnn.readNetFromONNX(model("yolov8n-face.onnx")),
                       cv2.FaceDetectorYN.create("onnx", model("face_detection_yunet_2023mar.onnx"), no_config,
                                                 (320, 320), 0.6),
                       cv2.FaceRecognizerSF.create("onnx", model("face_recognition_sface_2021dec.onnx"), no_config))
        except (OSError, cv2.error) as e:
            raise NoveltyError("The face recognition models are missing from novelty/models") from e
    return _models


def find_faces(bgr):
    """YOLO: return [(x, y, width, height)] for every face in the image."""
    cv2, yolo, _, _ = _lib()
    h, w = bgr.shape[:2]
    side = max(h, w)
    square = cv2.copyMakeBorder(bgr, 0, side - h, 0, side - w, cv2.BORDER_CONSTANT)
    yolo.setInput(cv2.dnn.blobFromImage(square, 1 / 255, (640, 640), swapRB=True))
    rows = yolo.forward()[0].T  # one row per guess: centre x, centre y, width, height, confidence
    rows = rows[rows[:, 4] >= FACE_CONFIDENCE]
    boxes = [[int(v * side / 640) for v in (cx - bw / 2, cy - bh / 2, bw, bh)] for cx, cy, bw, bh, _ in rows]
    keep = cv2.dnn.NMSBoxes(boxes, rows[:, 4].tolist(), FACE_CONFIDENCE, 0.45)  # drop repeats of the same face
    return [boxes[int(i)] for i in keep]


def encode(frame_rgb):
    """Return the 128-number encoding of the single face in an RGB image (numpy array)."""
    cv2, _, aligner, recognizer = _lib()
    bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
    faces = find_faces(bgr)
    if not faces:
        raise NoveltyError("No face found. Face the camera in good light.")
    if len(faces) > 1:
        raise NoveltyError("More than one face in view.")
    x, y, w, h = faces[0]
    pad = max(w, h) // 3
    crop = bgr[max(y - pad, 0):y + h + pad, max(x - pad, 0):x + w + pad].copy()
    aligner.setInputSize((crop.shape[1], crop.shape[0]))
    points = aligner.detect(crop)[1]  # eyes, nose and mouth, used to straighten the face
    if points is None:
        raise NoveltyError("No clear face found. Look straight at the camera in good light.")
    face = max(points, key=lambda p: p[2] * p[3])
    v = recognizer.feature(recognizer.alignCrop(crop, face))[0]
    return (v / cv2.norm(v)).tolist()  # length 1, so a dot product is the cosine similarity


def encode_frames(frames):
    """Encode several frames, skipping unusable ones. Raises if too few are usable."""
    encodings = []
    for frame in frames:
        try:
            encodings.append(encode(frame))
        except NoveltyError:
            continue
    if len(encodings) < MIN_SAMPLES:
        raise NoveltyError("Could not get a clear view of one face. Try again.")
    return encodings


def save_enrollment(store, data_dir, user, encodings):
    os.makedirs(os.path.join(data_dir, "faces"), exist_ok=True)
    ref = f'faces/{user["user_id"]}.json'
    with open(os.path.join(data_dir, ref), "w") as fh:
        json.dump(encodings, fh)
    user["face_ref"] = ref
    store.save("users")


def enroll(store, data_dir, user, frames):
    """Capture-to-disk in one call: encode the frames and attach them to the user."""
    save_enrollment(store, data_dir, user, encode_frames(frames))


def has_face(data_dir, user):
    return bool(user.get("face_ref")) and os.path.isfile(os.path.join(data_dir, user["face_ref"]))


def _matches(store, data_dir, probes):
    """Every user whose face matches one of the probes, best match first."""
    import numpy as np
    found = []
    for u in store.users:
        if not has_face(data_dir, u):
            continue
        with open(os.path.join(data_dir, u["face_ref"])) as fh:
            known = np.array(json.load(fh))
        score = float((known @ np.array(probes).T).max())
        if score >= MATCH:
            found.append((score, u))
    return [u for _, u in sorted(found, key=lambda f: -f[0])]


def identify(store, data_dir, frame_rgb):
    """Return the customer whose face matches best, and the administrator if it matches too: at most two users."""
    users = _matches(store, data_dir, [encode(frame_rgb)])
    best = {u["role"] == "SU": u for u in reversed(users)}
    return [u for u in users if u in best.values()]


def check_new_face(store, data_dir, encodings):
    """One customer account per face. The administrator may have one too."""
    if any(u["role"] != "SU" for u in _matches(store, data_dir, encodings)):
        raise NoveltyError("This face already has an account. Log in instead.")
