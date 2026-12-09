"""Keyword search and image search (UC-03 and multimodal search). Backend only."""
import json
import os
import shutil

from ..errors import NoveltyError

_model = None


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


# ---- image search (CLIP) ----
def _get_model():
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:
            raise NoveltyError("Image search is not installed (see requirements-part3.txt)") from e
        _model = SentenceTransformer("clip-ViT-B-32")  # ~600 MB download the first time
    return _model


def _embed_image(path):
    from PIL import Image
    with Image.open(path) as im:
        return _get_model().encode(im.convert("RGB"), normalize_embeddings=True)


def _embed_text(text):
    return _get_model().encode(text, normalize_embeddings=True)


def _cover_file(data_dir, book):
    p = book.get("cover_path") or ""
    if not p:
        return ""
    for candidate in (p, os.path.join(data_dir, p)):
        if os.path.isfile(candidate):
            return candidate
    return ""


def _cover_vectors(store, data_dir):
    """{book_id: vector}. Cached in data/cover_embeddings.json, recomputed if a cover changes."""
    import numpy as np
    cache_path = os.path.join(data_dir, "cover_embeddings.json")
    try:
        with open(cache_path) as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        cache = {}
    vectors, dirty = {}, False
    for b in store.books:
        f = _cover_file(data_dir, b)
        if not f:
            continue
        stamp = os.path.getmtime(f)
        hit = cache.get(b["book_id"])
        if not hit or hit["file"] != f or hit["mtime"] != stamp:
            try:
                v = _embed_image(f)
            except OSError:
                continue  # unreadable image file
            cache[b["book_id"]] = {"file": f, "mtime": stamp, "vec": [float(x) for x in v]}
            dirty = True
        vectors[b["book_id"]] = np.array(cache[b["book_id"]]["vec"])
    if dirty:
        with open(cache_path, "w") as fh:
            json.dump(cache, fh)
    return vectors


def image_search(store, data_dir, query, top_k=5):
    """query is an image file path or a text description.
    Returns [(book, similarity)] best first. Only books with a cover image are searched."""
    import numpy as np
    if not query or not str(query).strip():
        raise NoveltyError("Choose an image or type a description")
    vectors = _cover_vectors(store, data_dir)
    if not vectors:
        raise NoveltyError("No book covers to search yet: add cover images to the catalog first")
    try:
        q = _embed_image(query) if os.path.isfile(query) else _embed_text(str(query))
    except OSError as e:
        raise NoveltyError("Could not read that image") from e
    by_id = {b["book_id"]: b for b in store.books}
    ranked = sorted(((float(np.dot(q, v)), bid) for bid, v in vectors.items()), reverse=True)
    return [(by_id[bid], score) for score, bid in ranked[:top_k]]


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
