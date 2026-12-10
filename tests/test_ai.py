"""Chatbot (UC-10) and Ask-the-Book (UC-11) tests. No Ollama needed: a fake stands in for it.

Run from the repo root:  python3 tests/test_ai.py   (also works under pytest)
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from novelty.core import accounts, askbook, chapters, chat, llm, rag  # noqa: E402
from novelty.errors import NoveltyError, Unavailable  # noqa: E402
from novelty.store import Store  # noqa: E402

REPO = os.path.join(os.path.dirname(__file__), "..")
REAL_EMBED, REAL_CHAT = llm.embed, llm.chat

# The fake "embedding" is which of these words a text contains, so the tests control what matches what.
TOPICS = ["hour", "desk", "revenue", "balance", "dracula", "stoker", "capital", "france", "harker", "castle", "bought", "sold", "copies"]


class FakeOllama:
    def __init__(self, embed_ok=True, chat_ok=True):
        self.embed_ok, self.chat_ok = embed_ok, chat_ok
        self.embedded, self.prompts = [], []
        llm.embed, llm.chat = self.embed, self.chat
        llm.EMBED_MODEL, llm.CHAT_MODEL = "fake-embed", "fake-chat"

    def embed(self, texts, model=None):
        if not self.embed_ok:
            raise Unavailable('The AI model "fake-embed" is not installed.')
        self.embedded += texts
        topics = [rag.terms(t)[0] for t in TOPICS]  # compare stems: "revenue" is stored as "revenu"
        return [[1.0 if t in set(rag.terms(text)) else 0.0 for t in topics] for text in texts]

    def chat(self, system, prompt, model=None):
        if not self.chat_ok:
            raise Unavailable("Ollama is not running.")
        self.prompts.append(system + "\n" + prompt)
        return "fake answer"


def fresh():
    """A copy of the committed demo data (store_info included) in a temp folder."""
    d = os.path.join(tempfile.mkdtemp(), "data")
    shutil.copytree(os.path.join(REPO, "data"), d, ignore=shutil.ignore_patterns("rag_cache", "texts"))
    with open(os.path.join(d, "transactions.csv"), "w") as f:  # demo sales made while trying the app must not leak into tests
        f.write("transaction_id,user_id,type,book_id,amount,timestamp\n")
    s = Store(d)
    users = {u["name"]: u for u in s.users}
    return s, users["Ana"], users["Ben"], users["Admin"]


def raises(fn, *args):
    try:
        fn(*args)
    except NoveltyError as e:
        return str(e)
    raise AssertionError("expected NoveltyError")


def test_split():
    text = "Short one.\n\nShort two.\n\n" + " ".join(f"word{i}" for i in range(400))
    chunks = rag.split(text, size=300, overlap=60)
    assert all(len(c) <= 300 for c in chunks) and chunks[0].startswith("Short one.\nShort two.")
    words = [w for c in chunks for w in c.split()]
    assert words[4:9] == ["word0", "word1", "word2", "word3", "word4"] and words[-1] == "word399"
    assert len(words) > 402  # windows overlap, so some words appear twice
    assert rag.split("") == [] and rag.split("\n\n  \n") == []


def test_store_question_via_rag():
    s, *_ = fresh()
    fake = FakeOllama()
    text, tag = chat.answer(s, "What are the help desk hours?", None)
    assert text == "fake answer" and tag.startswith("via RAG · hours.txt"), tag
    assert "9 am to 6 pm" in fake.prompts[0]


def test_general_question_goes_to_llm():
    s, *_ = fresh()
    fake = FakeOllama()
    assert chat.answer(s, "What is the capital of France?", None) == ("fake answer", "via LLM · fake-chat")
    assert "Store information" not in fake.prompts[0] and "capital of France" in fake.prompts[0]
    assert raises(chat.answer, s, "   ", None) == "Type a question first"


def test_me_and_my_do_not_block_the_llm():
    s, ana, ben, admin = fresh()
    FakeOllama()
    for user in (None, ana, ben, admin):
        for q in ("Tell me the capital of France", "Help me with my math homework", "Can I ask what a sonnet is?"):
            assert chat.answer(s, q, user) == ("fake answer", "via LLM · fake-chat"), (user, q)
    for q in ("What is my balance?", "How much money do I have?", "Am I a VIP?", "What have I bought?"):
        assert chat.answer(s, q, ana)[1].startswith("via RAG · your account"), q
    assert chat.answer(s, "Tell me the total revenue", ana) == (chat.RESTRICTED, "restricted")


def test_finance_only_for_su():
    s, ana, _, admin = fresh()
    accounts.deposit(s, ana, 20)
    accounts.purchase(s, ana, s.books[3])  # Dracula, $9.00
    fake = FakeOllama()
    text, tag = chat.answer(s, "What is the total revenue?", admin)
    assert tag == "via RAG · finance report" and "$9.00 revenue from 1 book sale(s)" in fake.prompts[0]
    for user in (ana, None):
        assert chat.answer(s, "What is the total revenue?", user) == (chat.RESTRICTED, "restricted")
    # refused even though Ana's own balance chunk also passes the threshold: the hidden report matched best
    assert chat.answer(s, "What is the revenue and the balance?", ana) == (chat.RESTRICTED, "restricted")
    assert len(fake.prompts) == 1  # the model never saw the finance report for them


def test_book_stock_and_price_questions_are_public():
    s, ana, ben, admin = fresh()
    fake = FakeOllama()
    s.books[0]["stock"] = 4  # the demo data may have been changed by hand: set what the test relies on
    s.books[7]["stock"] = 0
    for user in (None, ana, ben, admin):
        for q in ("Do you have Dracula in stock?", "Is Dracula available?", "How much is Dracula?", "dracula price"):
            text, tag = chat.answer(s, q, user)
            assert tag == "via RAG · catalog" and '"Dracula" by Bram Stoker' in text and "6 in stock" in text, (q, text)
    assert "$9.00" in chat.answer(s, "How much is Dracula?", ana)[0] and "$8.10" in chat.answer(s, "How much is Dracula?", ana)[0]
    assert "$8.10 for you as a VIP" in chat.answer(s, "How much is Dracula?", ben)[0]
    # a book that exists but has no copies is not the same as a book we do not have
    text, tag = chat.answer(s, "Do you have A Study in Scarlet in stock?", None)
    assert "currently out of stock" in text and "not in Novelty" not in text
    text, tag = chat.answer(s, "Do you have Harry Potter in stock?", None)
    assert 'not in Novelty\'s catalog' in text and "restricted" not in tag and "administrator" not in text
    assert "not in Novelty" in chat.answer(s, "do you have harry potter in stock", ana)[0]
    assert "not in Novelty" in chat.answer(s, "Is Harry Potter in stock?", None)[0]
    for q in ("What do you have in stock?", "What's in stock?", "Which books are available?"):
        text, _ = chat.answer(s, q, None)
        assert text.startswith("Books in stock") and "A Study in Scarlet" not in text, (q, text)
    assert "Books out of stock" in chat.answer(s, "Which books are out of stock?", None)[0]
    assert not fake.prompts  # all of these came from the catalog records, not the model


def test_stock_questions_do_not_open_private_information():
    s, ana, _, admin = fresh()
    fake = FakeOllama()
    for q in ("How many copies of Dracula have been sold?", "What is the revenue from Dracula?",
              "How much is the inventory worth?"):
        for user in (None, ana):
            text, tag = chat.answer(s, q, user)
            assert tag == "restricted" or "finance report" not in tag, (q, tag)
            assert "sale(s)" not in "".join(fake.prompts) and "Customer accounts" not in "".join(fake.prompts), q
    assert chat.answer(s, "What is my balance?", ana)[1].startswith("via RAG · your account")
    assert chat.answer(s, "What is Ben's balance?", ana)[1].startswith("via RAG · your account")
    assert "300.00" not in fake.prompts[-1]
    # services and kinds of books are not mistaken for missing titles; general questions still reach the model
    for q in ("Is the help desk available?", "Is Harry Potter available?", "Is Wi-Fi available?", "Is the CEO available?", "Do you have Audiobooks?",
              "Do you sell gift cards?", "What help is available on Sunday?", "What Jane Austen books do you have in stock?",
              "Recommend me something in stock", "How much does a return cost?"):
        asked = len(fake.prompts)
        text, tag = chat.answer(s, q, None)
        assert len(fake.prompts) > asked and tag != "restricted", (q, text, tag)
        assert "sale(s)" not in fake.prompts[-1] and "Inventory:" not in fake.prompts[-1], q
    assert "not in Novelty" not in chat.answer(s, "Do you have horror books?", None)[0]
    assert chat.answer(s, "What is the capital of France?", None) == ("fake answer", "via LLM · fake-chat")


def test_low_stock_and_sold_out_questions_use_the_catalog():
    """'What is low on stock?' used to reach the model and get "I don't have that information"; 'sold out' was
    mistaken for a sales question. Both are plain catalog questions (the same "Only N left" the cards show)."""
    s, ana, _, admin = fresh()
    for b, copies in zip(s.books, (4, 4, 3, 6, 2, 8, 5, 0)):  # set what the test relies on (demo data may change)
        b["stock"] = copies
    fake = FakeOllama()
    for user in (None, ana, admin):
        for q in ("What is low on stock?", "Which books are almost sold out?", "Are there any books running low?"):
            text, tag = chat.answer(s, q, user)
            assert tag == "via RAG · catalog" and "Emma" in text and "A Study in Scarlet" in text, (q, text, tag)
    # a book with plenty of copies is not "sold out", whatever the model might say
    text, tag = chat.answer(s, "Is Dracula sold out?", None)
    assert "6 in stock" in text and tag == "via RAG · catalog", text
    assert "currently out of stock" in chat.answer(s, "Is A Study in Scarlet sold out?", None)[0]
    assert "currently out of stock" in chat.answer(s, "Can I buy A Study in Scarlet right now?", None)[0]
    assert not fake.prompts  # none of it went to the model
    # sales questions that use the word "sold" are still private
    assert chat.catalog_answer(s, "How many copies of Dracula have been sold?", None) is None


def test_customer_sees_only_own_account():
    s, ana, ben, _ = fresh()
    fake = FakeOllama()
    text, tag = chat.answer(s, "How many books have I bought?", ana)
    assert tag.startswith("via RAG · your account"), tag
    assert "Your balance: Ana" in fake.prompts[0] and "$25.50" in fake.prompts[0]
    assert "Ben" not in fake.prompts[0] and "300.00" not in fake.prompts[0]
    # "my ..." questions always get the asker's own record, even when nothing scores above the threshold
    text, tag = chat.answer(s, "Is my account in good standing?", ana)
    assert tag.startswith("via RAG · your account") and "Your balance: Ana" in fake.prompts[-1], tag
    # ...and are not refused when the SU's report matches best, but the report is never shown
    text, tag = chat.answer(s, "What is the revenue on my account?", ana)
    assert tag.startswith("via RAG · your account") and "revenue from" not in fake.prompts[-1], tag
    # a visitor asking about "my" account has none: plain LLM, which has no store records
    assert chat.answer(s, "Is my account in good standing?", None)[1] == "via LLM · fake-chat"


def test_vip_gets_personal_picks():
    s, ana, ben, admin = fresh()
    fake = FakeOllama()
    q = "What should I read next?"
    assert chat.answer(s, q, ben)[1].startswith("via RAG · your picks") and "Books picked for Ben" in fake.prompts[-1]
    for user in (ana, None, admin):
        chat.answer(s, q, user)
        assert "picked for" not in fake.prompts[-1]
    assert chat.answer(s, "What is the capital of France?", ben)[1].startswith("via LLM")


def test_catalog_question():
    s, *_ = fresh()
    fake = FakeOllama()
    text, tag = chat.answer(s, "Who wrote Dracula?", None)
    assert tag == "via RAG · catalog" and '"Dracula" by Bram Stoker' in fake.prompts[0]


def test_embeddings_are_cached():
    s, *_ = fresh()
    fake = FakeOllama()
    chat.answer(s, "When is the help desk open?", None)
    first = len(fake.embedded)
    assert first > 5 and os.path.exists(chat.cache_path(s))
    fake.embedded.clear()
    chat.answer(s, "When is the help desk open?", None)
    assert len(fake.embedded) == 1  # only the question
    with open(s.path("store_info/hours.txt"), "a") as f:
        f.write("\nThe help desk is also open on Sunday from 12 pm to 2 pm.\n")
    fake.embedded.clear()
    chat.answer(s, "When is the help desk open?", None)
    assert len(fake.embedded) == 2  # the changed chunk and the question
    assert "Sunday from 12 pm" in fake.prompts[-1]


def test_works_without_embedding_model_or_ollama():
    s, *_ = fresh()
    fake = FakeOllama(embed_ok=False)
    text, tag = chat.answer(s, "What are the help desk hours?", None)
    assert tag.startswith("via RAG · hours.txt") and tag.endswith("(keyword match)"), tag
    offline = FakeOllama(embed_ok=False, chat_ok=False)  # Ollama not running at all
    text, tag = chat.answer(s, "What are the help desk hours?", None)
    assert "9 am to 6 pm" in text and "Ollama is offline" in tag
    assert "not running" in raises(chat.answer, s, "What is the capital of France?", None)
    assert len(fake.prompts) == 1 and not offline.prompts


def test_ask_the_book():
    s, ana, _, _ = fresh()
    fake = FakeOllama()
    dracula = s.books[3]
    assert "not available" in raises(askbook.answer, s, dracula, "Who is Harker?", None, {})
    os.makedirs(s.path("texts"))
    filler = "\n\n".join(f"Paragraph {i} is about the weather and the long road east." for i in range(60))
    with open(s.path("texts/b0004.txt"), "w") as f:
        f.write(filler + "\n\nJonathan Harker travelled to the castle of the Count.\n\n" + filler)
    dracula["text_path"] = "texts/b0004.txt"

    session = {}
    text, tag, source = askbook.answer(s, dracula, "Where did Harker go?", None, session)
    assert tag == 'via RAG · text of "Dracula"' and "Jonathan Harker travelled" in fake.prompts[-1]
    assert source == ("", "Jonathan Harker travelled to the castle of the Count.")
    assert askbook.questions_left(None, session) == 2
    askbook.answer(s, dracula, "Who is Harker?", None, session)
    askbook.answer(s, dracula, "Tell me about the castle", None, session)
    assert "Visitors can ask 3" in raises(askbook.answer, s, dracula, "One more?", None, session)
    for _ in range(5):  # logged-in customers are unlimited
        askbook.answer(s, dracula, "Who is Harker?", ana, session)
    assert askbook.questions_left(ana, session) is None
    assert raises(askbook.answer, s, dracula, " ", ana, session) == "Type a question first"
    assert os.path.exists(s.path("rag_cache/book_b0004.json"))

    FakeOllama(chat_ok=False)
    text, tag, _ = askbook.answer(s, dracula, "Where did Harker go?", ana, session)
    assert "Jonathan Harker travelled" in text and "Ollama is offline" in tag


def test_chapters_of_the_demo_books():
    expected = {"b0001": (61, "Chapter 1"), "b0002": (28, "Letter 1"), "b0003": (135, "Chapter 1"),
                "b0004": (27, "Chapter I"), "b0005": (55, "Volume I, Chapter I"), "b0006": (34, "Part One, Chapter 1"),
                "b0007": (16, "Chapter I"), "b0008": (14, "Part I, Chapter I")}
    for book_id, (count, first) in expected.items():
        with open(os.path.join(REPO, "data", "texts", book_id + ".txt"), encoding="utf-8") as f:
            names = [name for _, name in chapters.find(f.read())]
        assert len(names) == count and names[0] == first, (book_id, len(names), names[:2])
    assert chapters.find("A text without any chapters.") == []


def test_spoiler_guard():
    s, ana, _, _ = fresh()
    fake = FakeOllama()
    os.makedirs(s.path("texts"))
    filler = "\n\n".join(f"Paragraph {i} is about the weather and the long road east." for i in range(20))
    with open(s.path("texts/b0004.txt"), "w", encoding="utf-8") as f:
        f.write(f"DRACULA\n\nCHAPTER I\n\n{filler}\n\nHarker reached the inn at night.\n\n"
                f"CHAPTER II\n\n{filler}\n\nCHAPTER III\n\n{filler}\n\nHarker found out the castle was a prison.")
    book = s.books[3]
    book["text_path"] = "texts/b0004.txt"
    assert askbook.chapter_names(s, book) == ["Chapter I", "Chapter II", "Chapter III"]

    askbook.answer(s, book, "What happened to Harker?", ana, {})
    assert "castle was a prison" in fake.prompts[-1]
    text, tag, source = askbook.answer(s, book, "What happened to Harker?", ana, {}, read_up_to=1)
    assert "castle was a prison" not in fake.prompts[-1] and "reached the inn" in fake.prompts[-1]
    assert tag.endswith("spoiler guard: up to Chapter I")
    assert source == ("Chapter I", "Harker reached the inn at night.")

    keyword_only = FakeOllama(embed_ok=False)
    askbook.answer(s, book, "Harker castle prison", ana, {}, read_up_to=2)
    assert "castle was a prison" not in keyword_only.prompts[-1]


def test_no_source_when_the_book_does_not_answer():
    s, ana, _, _ = fresh()
    FakeOllama()
    os.makedirs(s.path("texts"))
    with open(s.path("texts/b0004.txt"), "w", encoding="utf-8") as f:
        f.write("CHAPTER I\n\nHarker left and wrote a letter.\n\nCHAPTER II\n\nHe arrived.\n\nCHAPTER III\n\nHe stayed.")
    s.books[3]["text_path"] = "texts/b0004.txt"
    for reply in ("NOT FOUND", "Not found.", "**NOT FOUND**"):
        llm.chat = lambda *a, reply=reply: reply
        text, _, source = askbook.answer(s, s.books[3], "Why did Harker leave?", ana, {}, read_up_to=1)
        assert source is None and "up to Chapter I doesn't" in text, text
    llm.chat = lambda *a: "The letter was not found by Harker."
    assert askbook.answer(s, s.books[3], "Where was the letter?", ana, {})[2]


def test_unsupported_question_is_not_sent_to_the_model():
    s, ana, _, _ = fresh()
    fake = FakeOllama()
    os.makedirs(s.path("texts"))
    with open(s.path("texts/b0004.txt"), "w", encoding="utf-8") as f:
        f.write("CHAPTER I\n\nHarker reached the inn at night.\n\nCHAPTER II\n\nHarker met the Count at the castle.\n\nCHAPTER III\n\nHe left.")
    book = s.books[3]
    book["text_path"] = "texts/b0004.txt"
    visit = {}
    text, tag, source = askbook.answer(s, book, "Who is Elizabeth Bennet?", None, visit)
    assert source is None and tag.startswith("no answer") and "can't find anything about that in this book" in text
    assert not fake.prompts and askbook.questions_left(None, visit) == 3  # no model call, so no question used
    assert askbook.answer(s, book, "?!", ana, {})[1] == "no answer" and not fake.prompts
    # a character that only appears in a later chapter is unknown to a reader who has not got there yet
    text, tag, _ = askbook.answer(s, book, "Who is the Count?", ana, {}, read_up_to=1)
    assert "up to Chapter I" in text and not fake.prompts
    assert askbook.answer(s, book, "Who is the Count?", ana, {}, read_up_to=2)[0] == "fake answer"
    # a reasonable question in other words ("villain" is not in the text) is not turned away: the model decides
    text, tag, _ = askbook.answer(s, book, "Who is the villain?", ana, {}, read_up_to=1)
    assert text == "fake answer" and len(fake.prompts) == 2
    assert "spoiler" in askbook.SPOILER_NOTE.lower() and "cannot be guaranteed" in askbook.SPOILER_NOTE


def test_only_chapters_up_to_the_reading_progress_reach_the_model():
    s, ana, _, _ = fresh()
    fake = FakeOllama()
    os.makedirs(s.path("texts"))
    with open(s.path("texts/b0004.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n".join(f"CHAPTER {n}\n\nHarker went to place number {n} and wrote about the Count."
                            for n in ("I", "II", "III")))
    book = s.books[3]
    book["text_path"] = "texts/b0004.txt"
    for upto, later in ((1, ("place number II", "place number III")), (2, ("place number III",))):
        askbook.answer(s, book, "Where did Harker go?", ana, {}, read_up_to=upto)
        assert not any(w in fake.prompts[-1] for w in later), (upto, fake.prompts[-1])
    askbook.answer(s, book, "Where did Harker go?", ana, {})
    assert "place number III" in fake.prompts[-1]  # the whole book when no chapter is chosen


def test_reading_progress_is_saved():
    s, ana, _, _ = fresh()
    book, visit = s.books[3], {}
    askbook.set_reading_progress(s, None, visit, book, 2)
    assert askbook.reading_progress(None, visit, book) == 2 and "reading" not in ana
    askbook.set_reading_progress(s, ana, visit, book, 1)
    saved = {u["name"]: u for u in Store(s.dir).users}["Ana"]
    assert askbook.reading_progress(saved, {}, book) == 1
    askbook.set_reading_progress(s, ana, visit, book, 0)
    assert askbook.reading_progress(ana, {}, book) is None


def test_best_sentence():
    passage = "The night was cold. Lucy walked to the churchyard alone, and the wind was loud. Mina followed her."
    assert askbook.best_sentence(passage, "Where did Lucy walk?").startswith("Lucy walked to the churchyard")
    heading = "CHAPTER I JONATHAN HARKER'S JOURNAL (_Kept in shorthand._) _3 May. Harker left the town of Bistritz at dawn."
    assert askbook.best_sentence(heading, "Where did Jonathan Harker go?").startswith("Harker left the town")  # not the title


def test_gutenberg_license_is_stripped():
    spec = importlib.util.spec_from_file_location("fetch", os.path.join(REPO, "scripts", "fetch_gutenberg.py"))
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    raw = ("The Project Gutenberg eBook\r\n*** START OF THE PROJECT GUTENBERG EBOOK DRACULA ***\r\n\r\n"
           "Produced by Some Volunteers\r\n\r\nCHAPTER I\r\nIt was dark.\r\n\r\n"
           "*** END OF THE PROJECT GUTENBERG EBOOK DRACULA ***\r\nLicense text")
    assert fetch.strip_license(raw) == "CHAPTER I\nIt was dark.\n"
    assert fetch.strip_license("Just a book.") == "Just a book.\n"


class FakeOllamaServer(BaseHTTPRequestHandler):
    batches = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["model"] == "missing":
            return self.reply(404, {"error": 'model "missing" not found, try pulling it first'})
        if self.path == "/api/embed":
            FakeOllamaServer.batches.append(len(body["input"]))
            return self.reply(200, {"embeddings": [[0.1, 0.2]] * len(body["input"])})
        if self.path == "/api/chat":
            assert body["stream"] is False and body["messages"][0]["role"] == "system"
            return self.reply(200, {"message": {"role": "assistant", "content": "  Hello there. "}})
        self.reply(404, {"error": "unknown endpoint"})

    def reply(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def test_ollama_http_client():
    llm.embed, llm.chat = REAL_EMBED, REAL_CHAT
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllamaServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    old = os.environ.get("OLLAMA_HOST")
    try:
        os.environ["OLLAMA_HOST"] = f"127.0.0.1:{server.server_port}"
        assert llm.chat("system", "hi") == "Hello there."
        assert len(llm.embed([f"t{i}" for i in range(130)])) == 130 and FakeOllamaServer.batches == [64, 64, 2]
        try:
            llm.embed(["x"], model="missing")
            raise AssertionError("expected Unavailable")
        except Unavailable as e:
            assert "ollama pull missing" in str(e)
        os.environ["OLLAMA_HOST"] = "0.0.0.0:11434"
        assert llm.host() == "http://127.0.0.1:11434"
    finally:
        server.shutdown()
        server.server_close()
    os.environ["OLLAMA_HOST"] = f"127.0.0.1:{server.server_port}"  # nothing listens there now
    try:
        llm.chat("system", "hi")
        raise AssertionError("expected Unavailable")
    except Unavailable as e:
        assert "not running" in str(e)
    finally:
        if old is None:
            os.environ.pop("OLLAMA_HOST", None)
        else:
            os.environ["OLLAMA_HOST"] = old


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
