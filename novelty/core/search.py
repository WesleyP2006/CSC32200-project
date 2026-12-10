"""Keyword search and image search (UC-03 and multimodal search). Backend only."""
import glob
import os
import shutil

from ..errors import NoveltyError
from ..paths import BUNDLED


def keyword_search(store, q):
    """Every word must appear in the title, author or category. Title hits rank first."""
    tokens = q.lower().split()
    if not tokens:
        return []
    scored = []
    for b in store.books:
        fields = ((b["title"].lower(), 3), (b["author"].lower(), 2), (b["category"].lower(), 1))
        score = 0
        for t in tokens:
            hit = sum(w for text, w in fields if t in text)
            if not hit:
                score = 0
                break
            score += hit
        if score:
            scored.append((score, b))
    scored.sort(key=lambda p: (-p[0], p[1]["title"].lower()))
    return [b for _, b in scored]


# ---- image search (OpenCV) ----
MIN_MATCHES = 25  # test photos: the right book scored 260+ when clear, a wrong or unrelated one at most 18


def _features(path):
    """The picture's distinctive spots: their positions and descriptions."""
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    try:
        with Image.open(path) as im:
            gray = np.asarray(ImageOps.contain(im.convert("L"), (800, 800)))
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise NoveltyError("Could not read that image") from e
    points, descriptions = cv2.ORB_create(1500).detectAndCompute(gray, None)
    return [p.pt for p in points], descriptions


def _matches(cover, photo):
    """How many spots on the cover also appear in the photo, laid out the same way."""
    import cv2
    import numpy as np
    if cover[1] is None or photo[1] is None:
        return 0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(cover[1], photo[1], k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.75 * p[1].distance]
    if len(good) < MIN_MATCHES:
        return 0
    _, same_layout = cv2.findHomography(np.float32([cover[0][m.queryIdx] for m in good]),
                                        np.float32([photo[0][m.trainIdx] for m in good]), cv2.RANSAC, 5)
    return 0 if same_layout is None else int(same_layout.sum())


def cover_file(data_dir, book):
    p = book.get("cover_path") or ""
    if not p:
        return ""
    for candidate in (p, os.path.join(data_dir, p)):
        if os.path.isfile(candidate):
            return candidate
    return ""


def picture_files(data_dir, book):
    """The book's cover, and the illustrations from inside it."""
    figures = sorted(glob.glob(os.path.join(BUNDLED, "figures", f'{book["book_id"]}_*.jpg')))
    cover = cover_file(data_dir, book)
    return [cover] * bool(cover) + figures


def image_search(store, data_dir, photo, top_k=5):
    """Find the books whose cover or illustration is in the photo. Returns [(book, matches)], best first; empty if none."""
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        import PIL  # noqa: F401
    except ImportError as e:
        raise NoveltyError("Image search needs: pip install -r requirements.txt") from e
    wanted = _features(photo)
    found = []
    # shortcut: reads every picture on each search, cache the features if the store grows to hundreds of books
    for b in store.books:
        n = 0
        for f in picture_files(data_dir, b):
            try:
                n = max(n, _matches(_features(f), wanted))
            except NoveltyError:
                continue  # unreadable picture file
        if n >= MIN_MATCHES:
            found.append((b, n))
    return sorted(found, key=lambda p: -p[1])[:top_k]


# ---- cover upload (used by the Add Book form) ----
def check_cover(path):
    """Raise NoveltyError unless path is a readable image. Call BEFORE adding the book."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.verify()
    except (OSError, ValueError) as e:
        raise NoveltyError("That cover is not a readable image") from e


def attach_cover(store, data_dir, book, src_path):
    """Copy the image to data/covers/<book_id>.<ext> and point the book's cover_path at it."""
    ext = os.path.splitext(src_path)[1].lower() or ".jpg"
    os.makedirs(os.path.join(data_dir, "covers"), exist_ok=True)
    rel = f'covers/{book["book_id"]}{ext}'
    shutil.copyfile(src_path, os.path.join(data_dir, rel))
    book["cover_path"] = rel
    store.save("books")
