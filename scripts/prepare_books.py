"""Gets every book ready for Ask-the-Book before a demo, so no question has to wait while a book is read.

    python3 scripts/prepare_books.py               # for the app run from this folder
    python3 scripts/prepare_books.py --installed   # for the installed app (open it once first)

Ollama must be running. The first run takes a few minutes per book; after that it takes seconds.
The results stay on this computer (data/rag_cache), so run it on the computer you demo on.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from novelty.core import askbook, rag  # noqa: E402
from novelty.errors import Unavailable  # noqa: E402
from novelty.store import Store  # noqa: E402

if "--installed" in sys.argv:  # the folder the installed app copies its data to (see novelty/paths.py)
    if sys.platform == "win32":
        DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Novelty")
    else:
        DATA_DIR = os.path.expanduser("~/Library/Application Support/Novelty")
else:
    DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")

if not os.path.isfile(os.path.join(DATA_DIR, "books.json")):
    sys.exit(f"No Novelty data in {DATA_DIR}. Open the installed app once, then try again.")

store = Store(DATA_DIR)
for book in store.books:
    if not askbook.has_text(store, book):
        continue
    names, passages = askbook.load(store, book)
    print(f"{book['title']}: {len(names)} chapters, {len(passages)} passages ... ", end="", flush=True)
    start = time.time()
    try:
        rag.prepare(passages, askbook.cache_path(store, book))
    except Unavailable as e:
        sys.exit(f"\n{e}")
    print(f"done in {time.time() - start:.0f} s")
print("All books are ready.")
