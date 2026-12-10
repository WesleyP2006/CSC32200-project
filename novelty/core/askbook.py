"""UC-11 Ask-the-Book, our creative feature: answers questions about a book from the book's own text.

The book is split into passages chapter by chapter (see chapters.py). The best matching passages are found
with RAG, like the chatbot does, and sent to the model with the question.
Spoiler guard: the reader picks the last chapter they have read, and only passages up to that chapter are used.
Each answer also comes with the closest sentence in the book, so the reader can check it.
"""
import os
import re

from ..errors import NoveltyError, Unavailable
from . import chapters, llm, rag

VISITOR_LIMIT = 3
TOP_K = 8
NOT_FOUND = "NOT FOUND"
SPOILER_NOTE = ("Spoiler protection is a best effort: the AI is only given passages up to the chapter you picked, "
                "but it may still know the story from its own training, so it cannot be guaranteed.")
# questions about the book as a whole ("who are the main characters?") use words the text itself never needs
ABOUT_THE_BOOK = set(rag.terms("book story novel plot character summary summarize happen narrator protagonist "
                               "theme chapter beginning ending begin end setting main"))
SUGGESTIONS = ("Who are the main characters?", "What has happened in the story so far?", "Where is the story set?")
HEADING = re.compile(r"(CHAPTER|LETTER|STAVE|PART|VOLUME|BOOK)\b")  # as printed in the text: capital letters
_books = {}  # text file -> (chapters, passages)


def has_text(store, book):
    return bool(book.get("text_path")) and os.path.isfile(store.path(book["text_path"]))


def questions_left(user, session):
    """None means unlimited. `session` is a dict the GUI keeps for the current visitor."""
    return None if user else max(VISITOR_LIMIT - session.get("askbook_used", 0), 0)


def chapter_names(store, book):
    return [name for _, name in load(store, book)[0]] if has_text(store, book) else []


def reading_progress(user, session, book):
    return (user or session).get("reading", {}).get(book["book_id"])


def set_reading_progress(store, user, session, book, chapter):
    progress = (user or session).setdefault("reading", {})
    if chapter:
        progress[book["book_id"]] = chapter
    else:
        progress.pop(book["book_id"], None)
    if user:
        store.save("users")


def answer(store, book, question, user, session, read_up_to=None):
    """Returns (answer, tag, source). read_up_to is the last chapter read (None or 0 = the whole book).
    source is (chapter name, sentence) of the closest passage, or None if the book doesn't answer the question."""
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

    guarded = read_up_to and names
    last = names[read_up_to - 1][1] if guarded else ""
    scope = f"the book up to {last}" if guarded else "this book"
    allowed = [p for p in passages if p["chapter"] <= read_up_to] if guarded else passages
    # a question about nothing the allowed text mentions (another book, the weather, a character who only
    # appears in a later chapter) is turned away without bothering the model
    if not rag.terms(question):
        return "Ask a question about the book, for example about its characters, places or events.", "no answer", None
    if not is_covered(question, allowed):
        return (f"I can't find anything about that in {scope}. Try a question about its characters, places "
                "or events."), "no answer · not in the text", None

    # search the whole book (so the saved embeddings cover every chapter), then drop the later chapters
    method, scored = rag.search(question, passages, cache_path(store, book))
    tag = f'via RAG · text of "{book["title"]}"' + (" (keyword match)" if method == "keyword" else "")
    system = (f'You answer questions about the book "{book["title"]}" by {book["author"]}. Use only the '
              "passages below. Keep it short: one to four sentences. If the passages do not answer the "
              f"question, reply with only these two words: {NOT_FOUND}")
    if guarded:
        scored = [(score, p) for score, p in scored if p["chapter"] <= read_up_to]
        tag += f" · spoiler guard: up to {last}"
        system += f" The reader has only read up to the end of {last}. Do not reveal anything that happens later."
    best = [p for _, p in scored[:TOP_K]]
    if not best:
        return f"I can't find anything about that in {scope}.", "no answer · not in the text", None
    prompt = "Passages:\n\n" + "\n---\n".join(p["text"] for p in best) + f"\n\nQuestion: {question}"
    try:
        reply = llm.chat(system, prompt)
    except Unavailable:  # SR-08: still useful without the model
        reply, tag = best[0]["text"], tag + " · Ollama is offline, showing the closest passage"
    if user is None:
        session["askbook_used"] = session.get("askbook_used", 0) + 1
    if reply.strip(" .*\"'").upper() == NOT_FOUND:
        return f"{scope[0].upper() + scope[1:]} doesn't seem to answer that. Try asking it another way.", tag, None
    # the source is the sentence, among the passages the model saw, that shares the most words with the
    # question and the answer: that is the evidence for the answer (not a chapter heading)
    wanted = question + " " + reply
    sentences = [(p, best_sentence(p["text"], wanted)) for p in best]
    passage, sentence = max(sentences, key=lambda ps: (overlap(ps[1], wanted), len(ps[1]) > 40))
    where = names[passage["chapter"] - 1][1] if names and passage["chapter"] else ""
    return reply, tag, (where, sentence)


def is_covered(question, passages):
    """False only when the question is clearly about something the allowed text does not have. True if one of
    its key words appears in the passages, or it asks about the book as a whole. With no word in common, the
    question is still passed on unless it names someone or somewhere (a capitalised word that is not the first
    word, e.g. "Elizabeth Bennet" in Dracula): then the answer cannot be in the text. A paraphrase like "who is
    the villain?" is left to the model, which is told to reply NOT FOUND when the passages do not answer."""
    wanted = set(rag.terms(question))
    if wanted & ABOUT_THE_BOOK or any(wanted & p["terms"] for p in passages):
        return True
    names = [w for w in re.findall(r"[A-Za-z']+", question)[1:] if w[0].isupper() and w != "I"]
    return not names


def overlap(sentence, words):
    return len(set(rag.terms(words)) & set(rag.terms(sentence)))


def best_sentence(passage, question):
    words = set(rag.terms(question))
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(passage.split()))
    sentences = [x for x in sentences if not HEADING.match(x)] or sentences  # a chapter title is no evidence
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
        if found:
            ends = [pos for pos, _ in found[1:]] + [len(text)]
            parts = [(n + 1, text[pos:end]) for n, ((pos, _), end) in enumerate(zip(found, ends))]
        else:
            parts = [(0, text)]
        passages = [{"source": book["title"], "text": t, "roles": list(rag.EVERYONE), "owner": None,
                     "chapter": n, "terms": set(rag.terms(t))} for n, part in parts for t in rag.split(part, 1000, 150)]
        _books[path] = (found, passages)
    return _books[path]
