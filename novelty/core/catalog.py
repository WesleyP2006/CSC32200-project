"""UC-01 recommend, UC-02 browse, UC-12 add book, UC-15 order lists."""
import os
import shutil
from datetime import date, datetime

from ..errors import NoveltyError
from . import search
from .accounts import purchases
from .reviews import weighted_avg


LOW_STOCK_COPIES = 2  # "Only N left" on the book cards, and what "low on stock" means in the chat
SORTS = ("Best match", "Newest first", "Title A-Z", "Price: low to high", "Price: high to low", "Highest rated")


def parse_date(text):
    """'2026-10-05' (or '2026-1-5') -> '2026-10-05'. Empty means no date filter. Raises NoveltyError if invalid."""
    text = text.strip()
    if not text:
        return ""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise NoveltyError("Added since: use the date format YYYY-MM-DD, like 2026-10-05") from None


def browse(store, category="", author="", since="", keyword="", sort="Best match"):
    """Books that match every filter that is filled in: keyword, category, author and added-since date."""
    since = parse_date(since)
    books = search.keyword_search(store, keyword) if keyword.strip() else list(store.books)  # best match first
    books = [b for b in books
             if (not category or b["category"].lower() == category.lower())
             and (not author.strip() or author.strip().lower() in b["author"].lower())
             and (not since or b["date_added"] >= since)]
    keys = {"Newest first": lambda b: b["date_added"], "Title A-Z": lambda b: b["title"].lower(),
            "Price: low to high": lambda b: b["price"], "Price: high to low": lambda b: -b["price"],
            "Highest rated": lambda b: -(weighted_avg(store, b["book_id"])[0] or 0)}
    if sort in keys:
        books.sort(key=keys[sort], reverse=sort == "Newest first")
    return books


def record_view(store, user, book):
    seen = store.views.setdefault(user["user_id"] if user else "visitor", {})
    seen[book["book_id"]] = seen.get(book["book_id"], 0) + 1
    store.save("views")


def recommend(store, user):
    """The top 3 books. Customers: from the categories they buy (counts 3 times) and browse most. Others: the
    most purchased and browsed books."""
    return [b for b, _ in recommend_with_reasons(store, user)]


def recommend_with_reasons(store, user):
    """The same top 3 as recommend(), each with a short reason: [(book, "Popular: 13 copies sold"), ...]."""
    def popularity(b):
        return b.get("copies_sold", 0) + sum(seen.get(b["book_id"], 0) for seen in store.views.values())

    def popular_reason(b):  # only what the data says: copies sold and how many times the book was opened
        sold, seen_n = b.get("copies_sold", 0), sum(seen.get(b["book_id"], 0) for seen in store.views.values())
        return (f"Popular: {sold} cop{'y' if sold == 1 else 'ies'} sold, "
                f"{seen_n} view{'' if seen_n == 1 else 's'}")

    popular = sorted(store.books, key=popularity, reverse=True)
    if not user or user["role"] not in ("RC", "VC"):
        return [(b, popular_reason(b)) for b in popular[:3]]
    bought = [t["book_id"] for t in purchases(store, user)]
    opened = store.views.get(user["user_id"], {})
    interest = {}
    for b in store.books:
        points = 3 * bought.count(b["book_id"]) + opened.get(b["book_id"], 0)
        interest[b["category"]] = interest.get(b["category"], 0) + points
    picks = [b for b in store.books if interest[b["category"]] and b["book_id"] not in bought]
    picks.sort(key=lambda b: (interest[b["category"]], weighted_avg(store, b["book_id"])[0] or 0), reverse=True)
    top = [(b, f"Because you buy and browse {b['category']}") for b in picks]
    return (top + [(b, popular_reason(b)) for b in popular if b not in picks])[:3]


def order_lists(store):
    to_order, no_order = [], []
    for b in store.books:
        avg, n = weighted_avg(store, b["book_id"])
        if n > 3 and avg > 4:
            to_order.append(b)
        elif n > 3 and avg < 2:
            no_order.append(b)
    return to_order, no_order


def add_book(store, title, author, category, price, stock):
    if not (title.strip() and author.strip() and category.strip()):
        raise NoveltyError("Title, author and category are required")
    if price <= 0 or stock < 0:
        raise NoveltyError("Price must be above 0 and stock 0 or more")
    book = {"book_id": store.next_id("b", store.books, "book_id"), "title": title.strip(),
            "author": author.strip(), "category": category.strip(), "date_added": date.today().isoformat(),
            "price": round(price, 2), "cover_path": "", "text_path": "", "stock": stock, "copies_sold": 0}
    store.books.append(book)
    store.save("books")
    return book


# ---- book text upload (used by the Add Book form; powers Ask-the-Book) ----
MAX_TEXT_MB = 30


def check_text(path):
    """Raise NoveltyError unless path is a plain-text (.txt) file we can use. Call BEFORE adding the book."""
    if not path.lower().endswith(".txt"):
        raise NoveltyError("The book text must be a plain text file (.txt)")
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            start = f.read(4096)
    except OSError:
        raise NoveltyError("Could not read that text file") from None
    if size == 0 or not start.strip():
        raise NoveltyError("That text file is empty")
    if size > MAX_TEXT_MB * 1024 * 1024:
        raise NoveltyError(f"That text file is too big (the limit is {MAX_TEXT_MB} MB)")
    if b"\0" in start:
        raise NoveltyError("That does not look like a plain text file")


def attach_text(store, book, src_path):
    """Copy the text to data/texts/<book_id>.txt and point the book's text_path at it."""
    rel = f'texts/{book["book_id"]}.txt'
    os.makedirs(store.path("texts"), exist_ok=True)
    shutil.copyfile(src_path, store.path(rel))
    book["text_path"] = rel
    store.save("books")
