"""UC-10 Chat with the System: answer from store information (RAG) when it covers the question, else the LLM.

answer() returns (text, tag). The tag says where the answer came from:
  "via RAG · hours.txt"   matching store information was retrieved and given to the model
  "via LLM · llama3.2"    nothing in the store information matched; the model answered on its own
  "restricted"            the best match is information this user may not see (SR-01, SR-03)

Questions about your account ("my balance", "what have I bought") always get your own account record, even when
it scores below the threshold, and are never refused: they are about your own data.

What the chatbot can draw on, and who may see it:
  data/store_info/*.txt      everyone; a file whose name starts with "finance" or "admin" is SU only
  the catalog                everyone (built live from books.json and ratings.json)
  the finance report         SU only (built live from transactions.csv, users.json and books.json)
  "your account"             only the logged in RC/VC it describes
  "your picks"               VC only: books recommended for them
"""
import os
import re
from collections import defaultdict

from ..errors import NoveltyError, Unavailable
from . import accounts, catalog, llm, rag
from .reviews import weighted_avg

TOP_K = 3                              # store chunks given to the model per question
SU_ONLY_FILES = ("finance", "admin")   # store_info files whose names start with these are SU only
ABOUT_ME = {"i", "me", "my", "mine", "myself", "im", "ive"}
# "me" alone is not enough: "tell me the capital of France" must go to the LLM
ABOUT_ACCOUNT = set(rag.terms("account balance money wallet deposit bought buy purchase spent paid order vip member "
                              "membership discount warning status suspended fined role"))
# VIPs get their own picks; everyone else gets an answer from the whole catalog
ASKS_FOR_PICKS = re.compile(r"\b(recommend|suggest)\w*\b.*\b(books?|read|novels?|titles?)\b"
                            r"|\bshould i (read|buy)\b|\bread next\b|\b(books?|picks) for me\b")

RAG_SYSTEM = ("You are the assistant of Novelty, a small bookstore desktop app. Answer the question using only "
              "the store information below. Keep it short: one to four sentences. If the information does not "
              "answer the question, say that you don't have that information. Never add details that are not there.")
LLM_SYSTEM = ("You are the assistant of Novelty, a small bookstore desktop app. Answer the question directly and "
              "briefly, in one to four sentences. General-knowledge questions are fine: just answer them, with no "
              "disclaimer. You cannot see this store's own records, so ONLY when the question is about this "
              "store's hours, books, prices, stock, sales, money or someone's account, say that you don't have "
              "that information.")
RESTRICTED = "Sorry, that information is only available to the store administrator."

# Public catalog questions ("is Dracula in stock?", "how much is Emma?") are answered straight from books.json.
# Without this, the SU-only finance report ("Inventory: 32 copies in stock...") often scored higher than the
# catalog, so ordinary customers were refused. Questions about sales or money are not handled here.
STOCK_PRICE = re.compile(r"\b(in stock|stock|available|availability|copies|price|prices|cost|costs|how much|"
                         r"for sale|can i (buy|get|order)|do you (have|sell|carry)|have you got)\b")
PRIVATE_MONEY = re.compile(r"\b(sold|sales?|sell(ing)?|revenue|profit|earn\w*|income|worth|value|"
                           r"best ?sellers?|inventory|finances?|transactions?)\b")
# "what is low on stock?", "is Emma almost sold out?": public too, it is the same "Only N left" the cards show
LOW_STOCK = re.compile(r"\b(low (on|in) stock|low stock|stock (is |are )?(running )?low|running (low|out)|"
                       r"(almost|nearly) (out|gone)|few (copies )?left|last copies|selling out)\b")
# "do you have <X> in stock", "is <X> available", "do you carry <X>": X is what the customer is looking for
LOOKING_FOR = (re.compile(r"\bdo you (?:have|sell|carry|stock)\s+(?!in stock)(.+?)(?:\s+(?:in stock|available|for sale|in the store|"
                          r"in your store|at the store|in the catalog))?\s*[?.!]*$"),
               re.compile(r"\bhave you got\s+(.+?)(?:\s+in stock)?\s*[?.!]*$"),
               re.compile(r"\bis\s+(.+?)\s+(?:in stock|available|for sale)\s*[?.!]*$"))
NOT_A_TITLE = {"any", "anything", "some", "something", "many", "more", "enough", "books", "book", "novels", "copies"}


def answer(store, question, user):
    question = question.strip()
    if not question:
        raise NoveltyError("Type a question first")
    found = catalog_answer(store, question, user)
    if found:
        return found
    method, scored = rag.search(question, documents(store, user), cache_path(store))
    limit = rag.THRESHOLD[method]
    words = set(re.findall(r"[a-z]+", question.lower().replace("'", "")))
    about_me = bool(ABOUT_ME & words and ABOUT_ACCOUNT & set(rag.terms(question)))
    mine = "your account" if about_me else None
    picks = ASKS_FOR_PICKS.search(question.lower())
    if picks:
        mine = "your picks" if user and user["role"] == "VC" else "catalog"
    public = _is_public(question)
    if not mine and not public and scored and scored[0][0] >= limit and not can_see(user, scored[0][1]):
        return RESTRICTED, "restricted"  # refused before the model ever sees the hidden text
    hits = [c for s, c in scored if s >= limit and can_see(user, c)][:TOP_K]
    if mine:
        own = [c for _, c in scored if c["source"] == mine and can_see(user, c)]
        hits = own if picks else own + [c for c in hits if c not in own]
    if public and not hits and re.search(r"\b(stock|available)\b", question.lower()):
        hits = catalog_chunks(store)  # the model must not guess what we have
    if not hits:
        return llm.chat(LLM_SYSTEM, question), f"via LLM · {llm.CHAT_MODEL}"

    tag = "via RAG · " + ", ".join(dict.fromkeys(c["source"] for c in hits))
    if method == "keyword":
        tag += " (keyword match)"
    system = RAG_SYSTEM + " Recommend one of these books and say why, from what is written here." if picks else RAG_SYSTEM
    context = "\n\n".join(f"[{c['source']}]\n{c['text']}" for c in hits)
    try:
        return llm.chat(system, f"Store information:\n{context}\n\nQuestion: {question}"), tag
    except Unavailable:  # SR-08: retrieval still works without the model, so show what was found
        return hits[0]["text"], tag + " · Ollama is offline, showing the matching store text"


def catalog_answer(store, question, user):
    """Stock and price of a book, from the catalog records. Returns (text, tag), or None if this is not that
    kind of question (the normal RAG / LLM path then handles it). Everyone may see this: it is public."""
    q = " ".join(re.sub(r"[^a-z0-9' ]", " ", question.lower().replace("’", "'")).split())
    q = re.sub(r"\bsold out\b", "out of stock", q)  # "sold out" is about stock, not about sales
    low = LOW_STOCK.search(q)
    if not store.books or PRIVATE_MONEY.search(q) or not (low or STOCK_PRICE.search(q)):
        return None
    tag = "via catalog · books.json"
    named = [b for b in store.books if _mentions(q, b["title"])]
    if named:
        return "\n".join(_book_line(b, user) for b in named[:3]), tag
    if low:  # no book named: the ones with few copies left, and the ones already out
        few = [b for b in store.books if 0 < b["stock"] <= catalog.LOW_STOCK_COPIES]
        out = [b for b in store.books if not b["stock"]]
        parts = [f'Low on stock (at most {catalog.LOW_STOCK_COPIES} copies): '
                 + "; ".join(f'"{b["title"]}" ({b["stock"]} left)' for b in few) + "." if few else
                 f"No book has {catalog.LOW_STOCK_COPIES} or fewer copies left right now."]
        if out:
            parts.append("Out of stock: " + "; ".join(f'"{b["title"]}"' for b in out) + ".")
        return " ".join(parts), tag
    # a list of the books that are in or out of stock
    listing = re.match(r"(?:which|what|whats|list|show|are there any)\b.*(\bout of stock|\bin stock|\bbooks?\b.*\bavailable)\b",
                       q.replace("'", ""))
    if listing and not _names_a_kind(q, store):
        out = listing.group(1) == "out of stock"
        books = [b for b in store.books if (b["stock"] == 0) == out]
        what = "out of stock" if out else "in stock"
        if not books:
            return f"No books are {what} right now.", tag
        return f"Books {what}: " + "; ".join(
            f'"{b["title"]}"' + ("" if out else f' ({b["stock"]})') for b in books) + ".", tag
    # "do you have X in stock?" where X is not one of our books
    for pattern in LOOKING_FOR:
        m = pattern.search(q)
        if m and m.group(1).split()[0] not in NOT_A_TITLE and _asks_about_a_book(q, m.group(1), store):
            return (f'Sorry, "{m.group(1).title()}" is not in Novelty\'s catalog, so we do not have it. '
                    "You can browse the books we do have on the Browse page."), tag
    return None


def _is_public(question):
    """True for a question about stock or prices. Those are never refused; private text is left out of the answer."""
    q = question.lower().replace("sold out", "out of stock")
    return bool(re.search(r"\b(stock|available|for sale|prices?|costs?)\b", q) and not PRIVATE_MONEY.search(q)
                and not re.search(r"\b(customers?|users?|accounts?|balances?|deposit\w*|fines?)\b", q))


def _mentions(q, title):
    """True if the question names the book: its whole title, ignoring case and punctuation. The title's
    leading 'The' or 'A' is optional ("is time machine in stock?"), but a lone word like 'Emma' needs a match
    of its own word so "Emmanuel" does not count."""
    t = " ".join(re.sub(r"[^a-z0-9' ]", " ", title.lower()).split())
    short = re.sub(r"^(the|a|an) ", "", t)
    return any(re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", q) for name in {t, short} if len(name) > 3)


def _names_a_kind(words, store):
    """True if the words name a category or an author, as in "horror books"."""
    return bool(set(words.split()) & {w for b in store.books for w in (b["category"] + " " + b["author"]).lower().split()})


def _asks_about_a_book(q, subject, store):
    """Only call something a missing book when the question clearly looks for a book, not a store service
    ("is Wi-Fi available?") or a whole kind of books ("do you have horror books?")."""
    if _names_a_kind(subject, store) or set(subject.split()) & {"books", "novels"}:
        return False
    return bool(re.search(r"\b(in stock|for sale|copies)\b", q))


def _book_line(b, user):
    """One book as plain text: price (VIP price for VIPs), stock, and the real difference between 'out of
    stock' and 'not in the catalog'."""
    vip = b["price"] * (1 - accounts.VIP_DISCOUNT)
    price = (f"${vip:.2f} for you as a VIP (list price ${b['price']:.2f})" if user and user["role"] == "VC"
             else f"${b['price']:.2f} (VIP customers pay ${vip:.2f})")
    stock = f'{b["stock"]} in stock' if b["stock"] else "currently out of stock"
    return f'"{b["title"]}" by {b["author"]}: {price}, {stock}.'


def can_see(user, chunk):
    role = user["role"] if user else "VS"
    return role in chunk["roles"] and chunk["owner"] in (None, user and user["user_id"])


def cache_path(store):
    return os.path.join(store.path("rag_cache"), "store.json")


def documents(store, user):
    """Every chunk the chatbot can search, each tagged with who may see it."""
    chunks = []
    if user and user["role"] in ("RC", "VC"):
        chunks += account_chunks(store, user)  # first, so "my ..." questions prefer it on a tie
    folder = store.path("store_info")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".txt"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        roles = ("SU",) if name.lower().startswith(SU_ONLY_FILES) else rag.EVERYONE
        chunks += rag.make_chunks(name, text, roles)
    chunks += catalog_chunks(store)
    chunks += finance_chunks(store)
    return chunks


def _chunk(source, text, roles=rag.EVERYONE, owner=None):
    return {"source": source, "text": text, "roles": list(roles), "owner": owner}


def catalog_chunks(store):
    """One chunk per book, plus a summary, so "who wrote Dracula?" finds exactly that book."""
    books = store.books
    if not books:
        return []
    out = [_chunk("catalog", f"Novelty's catalog has {len(books)} books in these categories: "
                             f"{', '.join(sorted({b['category'] for b in books}))}. Authors: "
                             f"{', '.join(sorted({b['author'] for b in books}))}.")]
    for b in books:
        avg, n = weighted_avg(store, b["book_id"])
        vip = b["price"] * (1 - accounts.VIP_DISCOUNT)
        out.append(_chunk("catalog", (
            f'"{b["title"]}" by {b["author"]}. Category: {b["category"]}. Price ${b["price"]:.2f} '
            f"(VIP customers pay ${vip:.2f}). "
            + (f'{b["stock"]} in stock.' if b["stock"] else "Out of stock.")
            + (f" Rated {avg} out of 5 from {n} review(s)." if n else " No reviews yet.")
            + f' Added to the store on {b["date_added"]}.')))
    return out


def finance_chunks(store):
    """SU only. Built fresh for every question, so the numbers are never out of date."""
    tx = store.transactions()
    count, total = defaultdict(int), defaultdict(float)
    sold, revenue = defaultdict(int), defaultdict(float)
    for t in tx:
        amount = float(t["amount"] or 0)
        count[t["type"]] += 1
        total[t["type"]] += amount
        if t["type"] == "purchase":
            sold[t["book_id"]] += 1
            revenue[t["book_id"]] += amount
    customers = [u for u in store.users if u["role"] in ("RC", "VC")]
    texts = [
        f"Store finances, from the transaction records: ${total['purchase']:.2f} revenue from "
        f"{count['purchase']} book sale(s). Customers deposited ${total['deposit']:.2f} in "
        f"{count['deposit']} deposit(s). Overdraft fines collected: ${total['fine']:.2f} from "
        f"{count['fine']} fine(s). Money held in customer balances: "
        f"${sum(u['balance'] for u in customers):.2f}.",
    ]
    if store.books:
        best = sorted(store.books, key=lambda b: (-revenue[b["book_id"]], -b.get("copies_sold", 0)))
        texts.append("Sales by book, best sellers first: " + "; ".join(
            f'"{b["title"]}" {sold[b["book_id"]]} sold in recorded transactions for '
            f'${revenue[b["book_id"]]:.2f}, {b.get("copies_sold", 0)} copies sold in total' for b in best) + ".")
        low = [f'"{b["title"]}" ({b["stock"]} left)' for b in store.books if b["stock"] <= 2]
        texts.append(f"Inventory: {sum(b['stock'] for b in store.books)} copies in stock, worth "
                     f"${sum(b['stock'] * b['price'] for b in store.books):.2f} at list price. Low or out of "
                     f"stock: {', '.join(low) or 'none'}.")
    if customers:
        texts.append("Customer accounts: " + "; ".join(
            f'{u["name"]} ({u["role"]}) balance ${u["balance"]:.2f}, {u["status"]}, {u["warnings"]} warning(s)'
            for u in customers) + ".")
    return [_chunk("finance report", t, roles=("SU",)) for t in texts]


def account_chunks(store, user):
    """The logged-in customer's own account, one short chunk per topic; nobody else's is ever built."""
    count, spent = accounts.vip_progress(store, user)
    titles = {b["book_id"]: b["title"] for b in store.books}
    purchases = accounts.purchases(store, user)
    bought = [titles.get(t["book_id"], t["book_id"]) for t in purchases]
    total = sum(float(t["amount"]) for t in purchases)
    name = user["name"]
    texts = [
        f"Your balance: {name}, your account balance is ${user['balance']:.2f}. Your account is "
        f"{user['status']} and has {user['warnings']} warning(s).",
        f"Your purchases: {name}, you have bought {len(bought)} book(s) for ${total:.2f} in total: {', '.join(bought)}."
        if bought else f"Your purchases: {name}, you have not bought any books yet.",
        f"Your membership: {name}, you are a VIP customer, so you get 10% off every book and personal book "
        f"picks in this chat."
        if user["role"] == "VC" else
        f"Your membership: {name}, you are a registered customer. You become a VIP customer (10% off every "
        f"book) after more than {accounts.VIP_MIN_PURCHASES} purchases or more than "
        f"${accounts.VIP_MIN_SPENT:.0f} spent. So far: {count} purchase(s), ${spent:.2f} spent.",
    ]
    chunks = [_chunk("your account", t, roles=(user["role"],), owner=user["user_id"]) for t in texts]
    if user["role"] == "VC":
        picks = "; ".join(f'"{b["title"]}" by {b["author"]}, {b["category"]}, ${accounts.checkout_price(user, b):.2f} '
                          f'with your VIP discount' + ("" if b["stock"] else " (out of stock)")
                          for b in catalog.recommend(store, user))
        chunks.append(_chunk("your picks", f"Books picked for {name}, based on what {name} has bought and browsed: "
                                           f"{picks}.", roles=("VC",), owner=user["user_id"]))
    return chunks
