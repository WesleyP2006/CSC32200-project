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


def test_an_illustration_finds_its_book():
    s = Store(DATA)
    ids = {b["book_id"]: b["title"] for b in s.books}
    names = sorted(os.listdir(os.path.join(DATA, "figures")))
    assert names
    with tempfile.TemporaryDirectory() as d:
        photo = os.path.join(d, "photo.jpg")
        for name in names:
            with Image.open(os.path.join(DATA, "figures", name)) as im:
                im.convert("RGB").rotate(12, expand=True, fillcolor=(90, 80, 70)).point(lambda v: v * 0.7).save(photo, quality=70)
            hits = search.image_search(s, DATA, photo)
            assert [h[0]["title"] for h in hits] == [ids[name.split("_")[0]]], (name, hits)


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


def test_browse_filters_work_together():
    s = Store(DATA)
    titles = lambda **f: [b["title"] for b in catalog.browse(s, **f)]  # noqa: E731
    assert titles(keyword="austen", category="Romance") == ["Emma", "Pride and Prejudice"]
    assert titles(keyword="austen", category="Horror") == []           # keyword no longer skips the category
    assert titles(keyword="shelley", author="austen") == []            # ...or the author
    assert titles(keyword="austen", since="2026-10-10") == ["Emma"]    # ...or the date
    assert titles(category="Horror", author="stoker", since="2026-10-05") == ["Dracula"]
    assert titles(category="horror") == ["Frankenstein", "Dracula"]    # category ignores case; store order
    assert titles() == [b["title"] for b in s.books]
    assert titles(since="2027-01-01") == [] and titles(keyword="zzzz") == []


def test_browse_dates_and_sorting():
    s = Store(DATA)
    assert catalog.parse_date(" 2026-1-5 ") == "2026-01-05" and catalog.parse_date("") == ""
    for bad in ("tomorrow", "2026-13-01", "2026-02-30", "10/05/2026", "2026"):
        try:
            catalog.parse_date(bad)
            raise AssertionError(f"expected NoveltyError for {bad!r}")
        except NoveltyError as e:
            assert "YYYY-MM-DD" in str(e)
    try:
        catalog.browse(s, since="soon")
        raise AssertionError("expected NoveltyError")
    except NoveltyError:
        pass
    titles = lambda sort: [b["title"] for b in catalog.browse(s, sort=sort)]  # noqa: E731
    assert titles("Title A-Z")[:2] == ["A Study in Scarlet", "Dracula"]
    assert titles("Newest first")[0] == "A Study in Scarlet" and titles("Newest first")[-1] == "Pride and Prejudice"
    prices = [b["price"] for b in catalog.browse(s, sort="Price: low to high")]
    assert prices == sorted(prices) and [b["price"] for b in catalog.browse(s, sort="Price: high to low")] == prices[::-1]
    assert sorted(titles("Highest rated")) == sorted(titles("Best match"))  # sorting never drops or adds books


def test_book_text_attachment():
    d = tempfile.mkdtemp()
    s = Store(d)
    book = catalog.add_book(s, "My Book", "Me", "Test", 5.0, 1)
    assert book["text_path"] == ""
    good = os.path.join(d, "my.txt")
    with open(good, "w", encoding="utf-8") as f:
        f.write("CHAPTER I\n\nOnce upon a time.")
    catalog.check_text(good)
    catalog.attach_text(s, book, good)
    assert book["text_path"] == f'texts/{book["book_id"]}.txt'
    assert Store(d).books[0]["text_path"] == book["text_path"]  # saved to books.json
    with open(os.path.join(d, book["text_path"]), encoding="utf-8") as f:
        assert "Once upon a time" in f.read()
    for name, content, words in (("empty.txt", b"", "empty"), ("blank.txt", b"  \n ", "empty"),
                                 ("binary.txt", b"\x00\x01\x02abc", "plain text"), ("book.pdf", b"text", ".txt")):
        path = os.path.join(d, name)
        with open(path, "wb") as f:
            f.write(content)
        try:
            catalog.check_text(path)
            raise AssertionError(f"expected NoveltyError for {name}")
        except NoveltyError as e:
            assert words in str(e), (name, str(e))
    try:
        catalog.check_text(os.path.join(d, "missing.txt"))
        raise AssertionError("expected NoveltyError")
    except NoveltyError:
        pass


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
