# CSC32200-project — Novelty

For easy install please use the github page website and use the install buttons : https://wesleyp2006.github.io/CSC32200-project/#install 
AI enabled desktop bookstore for CSC 32200. Python 3.9+. Install what it needs first: `pip install -r requirements.txt`.

- Run the app: `python3 -m novelty.gui`
- Run the tests (each file on its own, from the repo root): `python3 tests/test_core.py`, `python3 tests/test_ai.py`, `python3 tests/test_chat_setup.py`, `python3 tests/test_auth.py` and `python3 tests/test_search.py`
- Reset the demo data: `git checkout -- data`
- Design: [docs/DESIGN.md](docs/DESIGN.md)

- Enrol a demo user's face: `python3 -m novelty.enroll_cli Admin`

Everyone logs in with their face, so make your own customer account on the Register screen. The first time, press **Set up administrator** on the Log in screen to give Admin your face. The same face can have one customer account as well as Admin, and the app then asks which one to use.

## AI features (chatbot and Ask-the-Book)

Press **Set up chat** on the Chat screen: it checks the computer, opens the Ollama download page if needed, and
downloads the two free models. Or do it by hand with [Ollama](https://ollama.com) running on the same computer:

```
ollama pull llama3.2           # answers questions (2 GB)
ollama pull nomic-embed-text   # finds the matching store text (300 MB)
```

- Ask-the-Book (our creative feature) reads `data/texts/` (the 8 demo books from Project Gutenberg are included). For a book the SU adds: `python3 scripts/fetch_gutenberg.py b0009=<Gutenberg ebook number>`
  - **Spoiler guard:** pick the last chapter you have read on the book page, and answers only use the book up to there.
  - The book page shows the chosen chapter and whether spoiler protection is on. It is a best effort, not a guarantee: the AI may still know the story from its own training.
  - **Source:** each answer is followed by a separate card with the **closest supporting passage** the search retrieved (with its chapter). It supports the answer but may not be the exact place the answer came from. A question that names a person or place the chosen chapters never mention (another book's character, a place in another country) gets "I can't find that in the book" without asking the AI; other questions go to the AI, which says so when the passages do not answer.
  - **New books:** the administrator can attach a plain `.txt` file in the Add Book form (or use `fetch_gutenberg.py` below).
  - **Before a demo:** `python3 scripts/prepare_books.py` (Ollama running) reads every book once, so no question waits 1-3 minutes. Run it on the demo computer; add `--installed` for the installed app.

- Picture search finds a book from a photo of its cover or of an illustration inside it. The illustrations in `data/figures/` are public-domain drawings from Project Gutenberg (ebooks 1342, 120 and 42324), named `<book_id>_<number>.jpg`
- Try the chatbot without the GUI: `python3 scripts/chat_cli.py --as Admin --debug`
- Questions about a book's **stock or price** are answered straight from the catalog (`via RAG · catalog`): a book we have, a book that is out of stock, a title we don't carry, or "What is low on stock?" (2 copies or fewer). Everything else still uses the RAG + LLM path. Sales and money questions stay administrator only.
- What the chatbot knows: `data/store_info/*.txt` (edit them; files starting with `finance` are SU only), plus the live catalog, an SU-only finance report and the logged-in customer's own account.
- Without Ollama the rest of the app works as before; the chat shows what to start or install.
- Other models: `NOVELTY_CHAT_MODEL=mistral python3 -m novelty.gui`
