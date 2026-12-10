"""UC-01 recommend, UC-02 browse, UC-12 add book, UC-15 order lists."""
from datetime import date

from ..errors import NoveltyError
from .accounts import purchases
from .reviews import weighted_avg


def browse(store, category="", author="", since=""):
    return [b for b in store.books
            if (not category or b["category"].lower() == category.lower())
            and (not author or author.lower() in b["author"].lower())
            and (not since or b["date_added"] >= since)]


def record_view(store, user, book):
    seen = store.views.setdefault(user["user_id"] if user else "visitor", {})
    seen[book["book_id"]] = seen.get(book["book_id"], 0) + 1
    store.save("views")


def recommend(store, user):
    """The top 3. Customers: from the categories they buy (counts 3 times) and browse most. Others: the most
    purchased and browsed books."""
    def popularity(b):
        return b.get("copies_sold", 0) + sum(seen.get(b["book_id"], 0) for seen in store.views.values())

    popular = sorted(store.books, key=popularity, reverse=True)
    if not user or user["role"] not in ("RC", "VC"):
        return popular[:3]
    bought = [t["book_id"] for t in purchases(store, user)]
    opened = store.views.get(user["user_id"], {})
    interest = {}
    for b in store.books:
        points = 3 * bought.count(b["book_id"]) + opened.get(b["book_id"], 0)
        interest[b["category"]] = interest.get(b["category"], 0) + points
    picks = [b for b in store.books if interest[b["category"]] and b["book_id"] not in bought]
    picks.sort(key=lambda b: (interest[b["category"]], weighted_avg(store, b["book_id"])[0] or 0), reverse=True)
    return (picks + [b for b in popular if b not in picks])[:3]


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
