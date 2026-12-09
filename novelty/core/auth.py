"""Biometric login (face). Backend only: no GUI code in here.

Face encodings (128 numbers per photo) are stored in data/faces/<user_id>.json and
the user's "face_ref" field points at that file (relative to the data folder).
"""
import json
import os

from ..errors import NoveltyError

TOLERANCE = 0.5   # lower = stricter. 0.6 is the library default; 0.5 cuts false matches
MIN_SAMPLES = 2   # usable photos needed to enrol

_fr = None


def _lib():
    global _fr
    if _fr is None:
        try:
            import face_recognition
        except ImportError as e:
            raise NoveltyError("Face recognition is not installed (see requirements-part3.txt)") from e
        _fr = face_recognition
    return _fr


def encode(frame_rgb):
    """Return the 128-number encoding of the single face in an RGB image (numpy array)."""
    fr = _lib()
    locations = fr.face_locations(frame_rgb)
    if not locations:
        raise NoveltyError("No face found. Face the camera in good light.")
    if len(locations) > 1:
        raise NoveltyError("More than one face in view.")
    return [float(x) for x in fr.face_encodings(frame_rgb, locations)[0]]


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


def identify(store, data_dir, frame_rgb, tolerance=TOLERANCE):
    """Return the user dict whose face matches the frame, or None."""
    import numpy as np
    fr = _lib()
    probe = np.array(encode(frame_rgb))
    best, best_dist = None, tolerance
    for u in store.users:
        ref = u.get("face_ref")
        path = os.path.join(data_dir, ref) if ref else ""
        if not path or not os.path.isfile(path):
            continue
        with open(path) as fh:
            known = np.array(json.load(fh))
        dist = float(fr.face_distance(known, probe).min())
        if dist <= best_dist:
            best, best_dist = u, dist
    return best
