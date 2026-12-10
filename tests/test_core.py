"""Run from the repo root:  python3 tests/test_core.py   (also works under pytest)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from novelty.core import accounts, catalog, reviews  # noqa: E402
from novelty.errors import NoveltyError  # noqa: E402
from novelty.store import Store  # noqa: E402


def fresh():
    s = Store(tempfile.mkdtemp())
    s.books.append({"book_id": "b0001", "title": "T", "author": "A", "category": "c", "date_added": "2026-01-01",
                    "price": 10.0, "cover_path": "", "text_path": "", "stock": 5, "copies_sold": 0})
    s.save("books")
    s.save_taboo({"darn", "heck"})
    return s, accounts.register(s, "Ana")


def raises(fn, *args):
    try:
        fn(*args)
    except NoveltyError as e:
        return str(e)
    raise AssertionError("expected NoveltyError")


def test_overdraft_fine_suspend_reopen():
    s, u = fresh()
    assert "fine" in raises(accounts.purchase, s, u, s.books[0])
    assert u["balance"] == -1 and u["status"] == "suspended"
    raises(accounts.reopen, s, u, 0)
    accounts.reopen(s, u, 5)
    assert u["status"] == "active" and u["balance"] == 4


def test_vip_discount_promotion_stock():
    s, u = fresh()
    accounts.deposit(s, u, 100)
    for _ in range(4):
        accounts.purchase(s, u, s.books[0])
    assert u["role"] == "VC" and u["balance"] == 60
    accounts.purchase(s, u, s.books[0])  # 10% off
    assert u["balance"] == 51 and s.books[0]["stock"] == 0
    assert raises(accounts.purchase, s, u, s.books[0]) == "Out of stock"


def test_taboo_filter_and_warnings():
    s, u = fresh()
    assert reviews.filter_taboo("Darn it, heck", s.taboo()) == ("**** it, ****", 2)
    reviews.rate(s, s.books[0], u, 5, "darn good")
    assert s.ratings[0]["comment"] == "**** good"
    bad = "darn heck darn heck"
    for _ in range(3):
        raises(reviews.rate, s, s.books[0], u, 1, bad)
    assert u["warnings"] == 3 and u["status"] == "suspended"
    u["role"], u["status"] = "VC", "active"
    raises(reviews.rate, s, s.books[0], u, 1, bad)
    assert u["role"] == "RC" and u["status"] == "suspended"
    raises(reviews.add_taboo, s, " DARN ")
    reviews.add_taboo(s, "Blah")
    assert "blah" in s.taboo()


def test_demoted_vip_must_earn_it_again():
    s, u = fresh()
    s.books[0]["stock"] = 20
    accounts.deposit(s, u, 200)
    for _ in range(4):
        accounts.purchase(s, u, s.books[0])
    assert u["role"] == "VC"
    raises(reviews.rate, s, s.books[0], u, 1, "darn heck darn heck")
    for _ in range(3):
        assert u["role"] == "RC"
        accounts.purchase(s, u, s.books[0])
    assert u["role"] == "RC" and accounts.vip_progress(s, u) == (3, 30.0)
    accounts.purchase(s, u, s.books[0])
    assert u["role"] == "VC"


def test_recommendations_follow_browsing():
    s, u = fresh()
    s.books = [dict(s.books[0], book_id=f"b{i}", category=c, copies_sold=n)
               for i, (c, n) in enumerate((("x", 9), ("x", 8), ("x", 7), ("sci", 0), ("sci", 0)))]
    top = lambda who: [b["book_id"] for b in catalog.recommend(s, who)]
    assert top(u) == top(None) == ["b0", "b1", "b2"]
    catalog.record_view(s, u, s.books[3])
    s.views = Store(s.dir).views
    assert set(top(u)[:2]) == {"b3", "b4"} and top(None) == ["b0", "b1", "b2"]
    for _ in range(10):
        catalog.record_view(s, None, s.books[4])
    assert top(None)[0] == "b4"


def test_recommendation_reasons_match_the_picks():
    s, u = fresh()
    s.books = [dict(s.books[0], book_id=f"b{i}", category=c, copies_sold=n)
               for i, (c, n) in enumerate((("x", 9), ("x", 1), ("x", 7), ("sci", 0), ("sci", 0)))]
    picks = catalog.recommend_with_reasons(s, None)
    assert [b for b, _ in picks] == catalog.recommend(s, None) and len(picks) == 3
    assert picks[0][1] == "Popular: 9 copies sold, 0 views"  # what the data says, no claim about views we lack
    catalog.record_view(s, u, s.books[3])
    reasons = dict((b["book_id"], why) for b, why in catalog.recommend_with_reasons(s, u))
    assert reasons["b3"] == reasons["b4"] == "Because you buy and browse sci"
    assert reasons["b0"].startswith("Popular")


def test_weighted_avg_and_order_lists():
    s, u = fresh()
    accounts.deposit(s, u, 20)
    accounts.purchase(s, u, s.books[0])
    reviews.rate(s, s.books[0], u, 5, "")  # verified purchaser, weight 2
    for _ in range(3):
        reviews.rate(s, s.books[0], None, 4, "")
    assert reviews.weighted_avg(s, "b0001") == (4.4, 4)
    assert catalog.order_lists(s) == ([s.books[0]], [])


def test_persisted():
    s, u = fresh()
    accounts.deposit(s, u, 7.5)
    again = Store(s.dir)
    assert again.users[0]["balance"] == 7.5
    assert again.transactions("u0001")[0]["amount"] == "7.50"


def test_person2_account_edge_cases():
    s, u = fresh()
    # 1. Duplicate & empty registration validation
    assert raises(accounts.register, s, "   ") == "Name is required"
    assert raises(accounts.register, s, "ana") == "Name already taken"

    # 2. Invalid deposit validation
    assert raises(accounts.deposit, s, u, 0) == "Deposit must be more than $0"
    assert raises(accounts.deposit, s, u, -5) == "Deposit must be more than $0"

    # 3. Overdraft fine WITHOUT suspension (balance remains >= 0)
    accounts.deposit(s, u, 5)  # balance is $5, book is $10
    assert "fine" in raises(accounts.purchase, s, u, s.books[0])
    assert u["balance"] == 4.0 and u["status"] == "active"

    # 4. VIP promotion via > $200 spent (in just 1 purchase)
    s.books.append({"book_id": "b0002", "title": "Expensive", "author": "A", "category": "c",
                    "date_added": "2026-01-01", "price": 210.0, "cover_path": "", "text_path": "",
                    "stock": 2, "copies_sold": 0})
    accounts.deposit(s, u, 250)
    accounts.purchase(s, u, s.books[1])
    assert u["role"] == "VC"
    assert accounts.checkout_price(u, s.books[0]) == 9.0

    # 5. Reopening resets warnings
    u["status"] = "suspended"
    u["warnings"] = 3
    accounts.reopen(s, u, 0)
    assert u["status"] == "active" and u["warnings"] == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
