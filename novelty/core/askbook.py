"""UC-11 Ask-the-Book, our creative feature: answers questions about a book from the book's own text.

The book is split into passages chapter by chapter (see chapters.py). The best matching passages are found
with RAG, like the chatbot does, and sent to the model with the question.
Spoiler guard: the reader picks the last chapter they have read, and only passages up to that chapter are used.
Each answer also comes with the sentence it is based on, so the reader can check it.
"""
import os
import re

from ..errors import NoveltyError, Unavailable
from . import chapters, llm, rag

VISITOR_LIMIT = 3  # visitors can try 3 questions; logged in users can ask as many as they like
TOP_K = 4          # passages sent to the model
_books = {}        # text file -> (chapters, passages), so each book is only split once


def has_text(store, book):
    return bool(book.get("text_path")) and os.path.isfile(store.path(book["text_path"]))


def questions_left(user, session):
    """None means unlimited. `session` is a dict the GUI keeps for the current visitor."""
    return None if user else max(VISITOR_LIMIT - session.get("askbook_used", 0), 0)


def chapter_names(store, book):
    return [name for _, name in load(store, book)[0]] if has_text(store, book) else []


def reading_progress(user, session, book):
    """The last chapter this reader has read (1, 2, ...), or None for the whole book."""
    return (user or session).get("reading", {}).get(book["book_id"])


def set_reading_progress(store, user, session, book, chapter):
    """Saved in users.json for customers; visitors keep it until they leave."""
    progress = (user or session).setdefault("reading", {})
    if chapter:
        progress[book["book_id"]] = chapter
    else:
        progress.pop(book["book_id"], None)
    if user:
        store.save("users")


def answer(store, book, question, user, session, read_up_to=None):
    """Returns (answer, tag, source). read_up_to is the last chapter read (None or 0 = the whole book).
    source is (chapter name, sentence): where the best passage comes from."""
    question = question.strip()
    if not question:
        raise NoveltyError("Type a question first")
    if questions_left(user, session) == 0:
        raise NoveltyError(f"Visitors can ask {VISITOR_LIMIT} questions. Register or log in to ask as many "
                           "as you like.")
    if not has_text(store, book):
        raise NoveltyError(f'Sorry, the text of "{book["title"]}" is not available, so this book cannot '
                           "answer questions yet.")
    names, passages = load(store, book)
    if not passages:
        raise NoveltyError(f'The text file of "{book["title"]}" is empty.')

    # search the whole book (so the saved embeddings cover every chapter), then drop the later chapters
    method, scored = rag.search(question, passages, cache_path(store, book))
    tag = f'via RAG · text of "{book["title"]}"' + (" (keyword match)" if method == "keyword" else "")
    system = (f'You answer questions about the book "{book["title"]}" by {book["author"]}. Use only the '
              "passages below. Keep it short: one to four sentences. If the passages do not answer the "
              "question, say so.")
    if read_up_to and names:
        scored = [(score, p) for score, p in scored if p["chapter"] <= read_up_to]
        last = names[read_up_to - 1][1]
        tag += f" · spoiler guard: up to {last}"
        system += f" The reader has only read up to the end of {last}. Do not reveal anything that happens later."
    best = [p for _, p in scored[:TOP_K]]
    prompt = "Passages:\n\n" + "\n---\n".join(p["text"] for p in best) + f"\n\nQuestion: {question}"
    try:
        reply = llm.chat(system, prompt)
    except Unavailable:  # SR-08: still useful without the model
        reply, tag = best[0]["text"], tag + " · Ollama is offline, showing the closest passage"
    if user is None:
        session["askbook_used"] = session.get("askbook_used", 0) + 1
    where = names[best[0]["chapter"] - 1][1] if names else ""
    return reply, tag, (where, best_sentence(best[0]["text"], question))


def best_sentence(passage, question):
    """The sentence of the passage that shares the most words with the question."""
    words = set(rag.terms(question))
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(passage.split()))
    best = max(sentences, key=lambda s: (len(words & set(rag.terms(s))), len(s) > 40))
    return best if len(best) <= 250 else best[:250] + "…"


def cache_path(store, book):
    return os.path.join(store.path("rag_cache"), f'book_{book["book_id"]}.json')


def load(store, book):
    """(chapters, passages) of a book. Each passage knows its chapter number (0 if the book has none)."""
    path = store.path(book["text_path"])
    if path not in _books:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        found = chapters.find(text)
        if found:  # chapter by chapter; the title page and contents before chapter 1 are left out
            ends = [pos for pos, _ in found[1:]] + [len(text)]
            parts = [(n + 1, text[pos:end]) for n, ((pos, _), end) in enumerate(zip(found, ends))]
        else:
            parts = [(0, text)]
        passages = [{"source": book["title"], "text": t, "roles": list(rag.EVERYONE), "owner": None,
                     "chapter": n} for n, part in parts for t in rag.split(part, 1000, 150)]
        _books[path] = (found, passages)
    return _books[path]
