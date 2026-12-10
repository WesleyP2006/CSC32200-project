"""Image search. Run: python3 tests/test_search.py  (needs requirements.txt)"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from novelty.core import catalog, search  # noqa: E402
from novelty.errors import NoveltyError  # noqa: E402
from novelty.store import Store  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "..", "data")


def test_every_cover_is_found_in_a_tilted_dim_photo():
    s = Store(DATA)
    with tempfile.TemporaryDirectory() as d:
        photo = os.path.join(d, "photo.jpg")
        for b in s.books:
            with Image.open(os.path.join(DATA, b["cover_path"])) as im:
                im = im.convert("RGB")
                im.thumbnail((700, 700))
                im.rotate(12, expand=True, fillcolor=(90, 80, 70)).point(lambda v: v * 0.7).save(photo, quality=70)
            hits = search.image_search(s, DATA, photo)
            assert [h[0]["title"] for h in hits] == [b["title"]], (b["title"], hits)


def test_unrelated_pictures_find_nothing():
    s = Store(DATA)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "picture.png")
        noise = np.random.default_rng(0).integers(0, 255, (600, 400, 3), np.uint8)
        for pixels in (np.zeros((50, 50, 3), np.uint8), noise):
            Image.fromarray(pixels).save(path)
            assert search.image_search(s, DATA, path) == []
        with open(path, "w") as f:
            f.write("not a picture")
        for bad in (path, os.path.join(d, "missing.png")):
            try:
                search.image_search(s, DATA, bad)
                assert False, "must be refused"
            except NoveltyError as e:
                assert "Could not read" in str(e)


def test_only_books_with_a_readable_cover_are_searched():
    src = os.path.join(DATA, Store(DATA).books[0]["cover_path"])
    with tempfile.TemporaryDirectory() as d:
        s = Store(d)
        assert search.image_search(s, d, src) == []  # no books
        added, no_cover, missing, broken = (catalog.add_book(s, t, "Author", "Category", 5, 1) for t in "ABCD")
        assert search.image_search(s, d, src) == []  # no covers
        search.attach_cover(s, d, added, src)
        missing["cover_path"] = "covers/gone.jpg"
        broken["cover_path"] = "covers/broken.jpg"
        with open(os.path.join(d, "covers", "broken.jpg"), "w") as f:
            f.write("not a picture")
        assert [b["title"] for b, _ in search.image_search(s, d, src)] == ["A"]


def test_keyword_search():
    s = Store(DATA)
    titles = lambda q: [b["title"] for b in search.keyword_search(s, q)]  # noqa: E731
    assert titles("dracula STOKER") == ["Dracula"]
    assert titles("austen") == ["Emma", "Pride and Prejudice"]
    assert titles("dracula austen") == titles("  ") == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
