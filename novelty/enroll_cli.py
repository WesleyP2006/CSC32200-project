"""Enrol a face for an account that already exists (e.g. the seeded Super-User).

Run from the repo root:  python3 -m novelty.enroll_cli "Admin"
Look at the camera; it takes 5 photos over about 2 seconds.
"""
import os
import sys
import time

from .core import auth
from .errors import NoveltyError
from .store import Store

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def main(name):
    import cv2
    store = Store(DATA_DIR)
    user = next((u for u in store.users if u["name"].lower() == name.strip().lower()), None)
    if user is None:
        sys.exit(f'No account named "{name}". Existing: {", ".join(u["name"] for u in store.users)}')
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        sys.exit("Could not open the camera.")
    time.sleep(1.0)  # let the camera adjust its exposure
    frames = []
    for _ in range(auth.MIN_SAMPLES + 3):
        ok, bgr = cap.read()
        if ok:
            frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        time.sleep(0.4)
    cap.release()
    try:
        auth.enroll(store, DATA_DIR, user, frames)
    except NoveltyError as e:
        sys.exit(str(e))
    print(f'Face enrolled for {user["name"]} ({user["role"]}).')


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit('Usage: python3 -m novelty.enroll_cli "Account name"')
    main(sys.argv[1])
