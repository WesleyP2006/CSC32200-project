# Novelty: development and verification record

Team-facing record of both cleanup sessions (functional fixes, then a visual and functional review). Nothing was committed or pushed. Written so any team member can explain a change during the demonstration.

**How we verified things** (kept separate on purpose):

| Kind | What it means here |
|---|---|
| **Automated tests** | The five `tests/test_*.py` files. The AI parts use a fake Ollama, so they test our logic, not the real models. |
| **Real Ollama runs** | Scripts calling the real `llama3.2` and `nomic-embed-text` on a temporary copy of the data. |
| **Scripted GUI runs** | A script that opens the real Tk window and presses the real buttons / fills the real fields. |
| **Screenshot review** | Real screenshots of the running window, looked at by eye (1280×800 and the smallest window, 840×600). |
| **Human test** | Needs a person: camera, real photos, Windows. **Not done**, procedures in §9. |

Everything was run on a **temporary copy of `data/`** (faces and personal accounts removed, only Ana, Ben and Admin). The real `data/` files were checked by checksum before and after and are unchanged by our work.

---

## 1. Executive summary

- **Tests (re-run after the session 3 changes):** all 5 suites pass, **44 tests** (35 original, 9 added over the two sessions).
- **Confirmed defects fixed: 8.** The two most visible: customers were refused plain stock questions (session 1), and **"What is low on stock?" gave "I don't have that information" to everyone, including the administrator** (found in session 2: session 1 had only changed the suggested wording, which hid the problem).
- Session 2 also found that session 1's "unsupported question" check was **too strict** (it rejected honest paraphrases like "Who is the villain?"), and that the home page claimed books were "often viewed" without data. Both fixed.
- The screenshot review found the look consistent and no overflow or clipping at either window size. Two small cosmetic fixes were made. No page was redesigned.
- Business logic (roles, deposits, purchases, VIP, fines, suspension, ratings, taboo words, order lists) was **not changed**: no defect found, and the tests covering it are intact.

---

## 2. Confirmed defects (things that were wrong)

### D1. Stock and price questions refused (session 1) — req. 3, 9
- **Before:** the SU-only finance text "Inventory: 32 copies in stock…" scored higher than the catalog for any "in stock" question, so customers got "only available to the administrator". A missing book and an out-of-stock book looked the same.
- **Now:** `chat.catalog_answer()` runs first. If the question is about stock or price it answers from `books.json`: a book we have (price, VIP price, copies), **"currently out of stock"**, or **"not in Novelty's catalog"**. Tag `via catalog · books.json`. No model is involved, so it cannot invent a number.
- **Privacy kept:** wording about sales, revenue, inventory value, profit etc. skips this path and stays administrator-only. "My account" questions only return your own record.
- **Files:** `core/chat.py` (`catalog_answer`, `_mentions`, `_asks_about_a_book`, `_book_line`).
- **Tested:** `test_book_stock_and_price_questions_are_public`, `test_stock_questions_do_not_open_private_information`; real Ollama (below).
- **Demo:** log out → Chat → "Do you have Harry Potter in stock?" (not carried) → "Do you have A Study in Scarlet in stock?" (out of stock) → "How much is Dracula?" → "What is the total revenue?" (restricted).
- **Limits:** a missing book is only recognised with stock-like wording; the book must be named by its full title.

### D2. "What is low on stock?" still wrong (found in session 2) — req. 3, 9
- **Before:** the question matched no catalog rule, so it went to the model, which answered **"I don't have that information"** for visitors, customers *and* the administrator. (Session 1 changed the SU suggestion text to "What books are low on stock?" and wrote a test asserting the question was "left to the finance report". That test passed only because the model was faked, so the bug was hidden.)
- **Now:** low-stock wording ("low on stock", "running low", "almost out", "few left", "selling out"…) is answered from the catalog: *"Low on stock (at most 2 copies): "Emma" (2 left). Out of stock: "A Study in Scarlet"."* "Low" is `catalog.LOW_STOCK_COPIES = 2`, the same number that makes a book card say "Only N left", so chat and cards always agree. It is public data, so the same answer is given to every role.
- **Files:** `core/chat.py` (`LOW_STOCK`, new branch in `catalog_answer`), `core/catalog.py` (`LOW_STOCK_COPIES`), `gui.py` (`stock_words` uses the constant).
- **Tested:** new `test_low_stock_and_sold_out_questions_use_the_catalog` (visitor, customer and admin, asserts the model is never called); the old wrong assertion was removed. Real Ollama: all three roles get the catalog answer.
- **Demo:** Chat as admin → "What is low on stock?" → tag `via catalog`.

### D3. "Is Dracula sold out?" gave a wrong answer; "almost sold out" was refused (session 2) — req. 3, 9
- **Before:** the word "sold" counted as a *sales* question. "Which books are almost sold out?" → "only available to the administrator". "Is Dracula sold out?" went to RAG and the model said *"Yes, sold out, as it has only 6 in stock"* (self-contradictory).
- **Now:** "sold out" is read as "out of stock" before the privacy check. "How many copies have been sold?" is still private.
- **Files / tests:** same as D2 (`catalog_answer`; asserts `"6 in stock"` for Dracula, "currently out of stock" for *A Study in Scarlet*, and that the "sold" sales question stays private). "Can I buy X?" was also added to the stock wording.

### D4. Keyword search ignored the other filters (session 1) — req. 5
- **Before:** typing a keyword skipped category, author and date.
- **Now:** `catalog.browse(category, author, since, keyword, sort)` applies every filled filter together. `parse_date()` accepts `YYYY-MM-DD` (also `2026-1-5`); anything else shows "use the date format YYYY-MM-DD". Sort: best match, newest, title, price low/high, highest rated. Image search unchanged.
- **Files:** `core/catalog.py`, `gui.py` (`browse`). **Tested:** `test_browse_filters_work_together`, `test_browse_dates_and_sorting`; scripted GUI + screenshots (austen + Romance → 2 of 8; austen + Horror → "0 of 8 books" message; bad date → red message).
- **Demo:** Browse → keyword `austen`, category Romance (2 books), switch to Horror (none), type `12/25/2026` in Added since (format message), Reset filters.

### D5. Ask-the-Book safeguard was too strict (session 2, a flaw in session 1's change) — req. 9, 10
- **Before:** session 1 refused any question sharing *no word* with the allowed chapters. Real run: **"Who is the villain?"** and **"Who is the wealthy new neighbour?"** were rejected without the model ever being asked, although the book can answer them.
- **Now (`askbook.is_covered`):** a question is turned away early **only if it names someone or somewhere** (a capitalised word that is not the first word) that is not in the allowed text, e.g. "Who is Elizabeth Bennet?" in Dracula, "Who is Van Helsing?" at Chapter 1, "weather in Paris". Anything else goes to the model, which is told to answer `NOT FOUND` if the passages do not help. Such early refusals still do not use up a visitor's 3 questions.
- **Tested:** `test_unsupported_question_is_not_sent_to_the_model` extended (a "villain" question reaches the model). Real Ollama: see §6.
- **Limits:** a question that names an unknown person but is really about the whole book would also be refused; a misspelled name is "not found"; capitalised words are the only signal.

### D6. Home page claimed books were "often viewed" without data (session 2) — req. 2
- **Before:** every non-personal pick said "Popular: N copies sold **and often viewed**", true or not. Customers' reason said "Because you **read** and buy…", but the app only knows what they *open*.
- **Now:** `recommend_with_reasons` shows the real numbers: **"Popular: 15 copies sold, 3 views"** (copies from `books.json`, views from `views.json`, the same two numbers the ranking uses), and **"Because you buy and browse Horror"** for personalised picks.
- **Files:** `core/catalog.py`. **Tested:** `test_recommendation_reasons_match_the_picks` (exact string `Popular: 9 copies sold, 0 views`).

### D7. `.gitignore` did not exclude virtual environments (session 1)
Added `.venv/`, `venv/`, `env/`, `.DS_Store`, `.pytest_cache/`.

### D8. `test_ai.py` depended on the live data (session 1)
It copied the live `data/` folder, so one purchase made while trying the app broke a test. Its temporary copy now starts with an empty `transactions.csv`. **Coverage check (session 2):** this is the only fixture change; `test_core.py` (deposits, purchases, fines, suspension, VIP, taboo words, demotion, ratings, order lists) was only *added to*, nothing removed or loosened, and test_ai's finance assertions still pass.

---

## 3. Requirement improvements (worked, but better now)

### R1. Ask-the-Book layout and sources (session 1) — req. 10
- **Before:** answers appeared in a narrow 352 px side panel. The "source" was sometimes a chapter heading.
- **Now:** a full-width section on the book page: chapter picker + status card ("Reading up to Chapter I · spoiler protection ON", or OFF), three suggested questions, then a separate **Answer** card (with its tag) and **Closest supporting passage** card (the closest sentence among the passages the model saw, headings skipped, with its chapter). The screen states that spoiler protection is *best effort*.
- **Files:** `gui_chat.py` (`ask_book_box`), `gui.py` (`book`), `core/askbook.py` (`best_sentence`, `overlap`).
- **How it works:** the book is split by chapter; the question is matched to passages with the same RAG code as the chat; passages after the chosen chapter are deleted **before** the prompt is built; the model must answer only from the rest.
- **Tested:** `test_only_chapters_up_to_the_reading_progress_reach_the_model` (checks the actual prompt text), `test_best_sentence`; real Ollama and screenshots.
- **Limits:** spoiler protection is best effort (the model may know the plot from training). The source line is the "closest sentence", not proof. Answer quality depends on the small local model.

### R2. Administrator text attachment (session 1) — req. 5, 10
The Add Book form has "Book text" (`.txt`). `catalog.check_text()` rejects empty, binary, non-`.txt` or >30 MB files *before* the book is created; `catalog.attach_text()` copies the file to `data/texts/<id>.txt` and sets `text_path`. **Tested:** `test_book_text_attachment`; real form in a scripted GUI run. **Limit:** the first question on a new book embeds the whole text once (can take 1–2 minutes for a novel; `scripts/prepare_books.py` does it ahead of time).

### R3. Recommendation reasons (session 1, corrected in D6) — req. 2
Home shows exactly three picks, each with "#N PICK · reason". Logic of `recommend()` is unchanged.

### R4. Catalog labels, documented — req. 3, 9
Three answer sources, always labelled: **`via catalog`** (a plain lookup in `books.json`: exact stock/price), **`via RAG`** (store text is retrieved and the LLM answers *from it*, with the file name as the source), **`via LLM`** (nothing matched: the model answers a general question and says it cannot see store records). The catalog step only fires on stock/price wording; everything else still goes through the professor-required RAG + LLM. It is not a replacement: it exists because an LLM must not guess a stock count.

---

## 4. Optional UI improvements

Same logo, fonts, colours and navigation; only existing components were used. Compared with the original, the new UI **is** an improvement: three picks with reasons instead of a bare grid; status colour ("Out of stock" in red, "Only 2 left") on every card; clear empty/error messages; Ask-the-Book readable at full width.

- **Book cards:** category, ★ rating (count), price, stock words.
- **Home:** three stacked picks, "Ask me" card (Home only), side panel by role (visitor intro / balance + VIP progress / admin shortcut), **category shortcuts**.
- **Browse:** sort field, Reset, results count ("2 of 8 books"), no-results and bad-date messages.
- **Chat:** status line, bubbles ≤ 620 px, source tags with a legend, "Clear chat", restricted answers say who can see them.
- **My account:** history with year and signed amounts, status and warnings, plain explanation of fines and suspension.
- **Session 2 cosmetic fixes (from the screenshot review):**
  1. **Category shortcuts:** "Science Fiction" touched its button edges in the two-column layout → one column (`gui.home`, `n=1`).
  2. **Chat in a small window:** after an answer the page jumped to the very bottom (past the question box, onto the "Try asking" panel), hiding the newest message → it now scrolls to the question box (`gui_chat.render`).

---

## 4b. Usability corrections after physical acceptance testing (session 3)

Small changes only; no navigation framework was added.

### U1. No way back from a book's page — optional usability, found by hand testing
- **Before:** after opening a book from Home or Browse there was no button to return; the person had to use the menu, and a search (keyword, filters, sort, image results) was lost.
- **Now:** an outlined **"←  Back to …"** button sits above the book title (same style as the other secondary buttons). Its label says where it goes: *Back to Home*, *Back to Browse*, or *Back to search results* (when a keyword/filter or an image search was active). Back reopens that page **with the same keyword, category, author, date, sort and results** (image-search results come back in the same order). The menu highlights Home or Browse to match where you came from. Works the same for visitor, customer, VIP and administrator.
- **How it works (simple):** `App` keeps two small values. `browse_state` is updated every time Browse runs a search (its filters) or an image search finishes (the list of book ids). `back` is set once, in `open_book()`, from the screen the click came from. The Back button calls `go_back()`, which hands `browse_state` to Browse through the existing `browse_start` hand-off (the one the home category shortcuts already used) and reopens it. A purchase, review or Ask-the-Book question redraws the book page without calling `open_book()`, so `back` is untouched and the button stays correct.
- **Files / functions:** `novelty/gui.py` (`__init__`, `open_book`, `go_back`, `book`, `browse`, nav highlight in `show`), `novelty/gui_search.py` (`show_image_hits`, image result handling).
- **Tested:** scripted GUI run for all four roles: Home → book → Back; Browse → book → Back; filtered + sorted search → book → buy (customers) → post a review → Ask-the-Book question (real Ollama, customer) → Back, with the filters, sort and result order checked after each; image-search results (the result list is injected exactly as the image search stores it, since a real photo needs a person) → book → Back; home category shortcut → book → Back keeps the category; small window (840×600). Screenshots: `20_book_back_from_home`, `21_book_back_from_search`, `22_book_back_from_image`, `23_image_results_restored`, `24_book_back_small`.
- **Demo:** Browse → `austen` + Romance, sort by price → click a book → Back to search results (filters and order are still there). Do the same from a Home pick.
- **Limits:** the scroll position of the results is not restored (you return to the top). Only one level of "back" is remembered (the page the book was opened from). Image search with a real photo is still a human test.

### U2. Wording corrections
- **Visitor home page** said "Register to buy books, rate them…", implying visitors cannot rate. Visitors can rate and comment, so it now reads "Visitors can browse, search, chat, rate books and ask 3 questions about a book. Register to buy books and get picks based on what you read." (`gui.py`, `home`).
- **Ask-the-Book source** claimed the shown sentence was where the answer was found. It is the closest passage the search retrieved, which supports the answer but may not be the exact place. The card is now titled **"CLOSEST SUPPORTING PASSAGE"** with the note "It supports the answer, but may not be the exact place the answer came from", and the intro says "…together with the closest passage found for your question." (`gui_chat.py`, `ask_book_box`). This matches what `askbook.best_sentence` really does.
- **Tested:** screenshots of the book page and the Ask-the-Book answer; the automated suites do not check this text.

### U3. Buy button on an out-of-stock book (session 3)
- **Before:** an out-of-stock book still showed "Buy for $X" (customers, VIPs) or "Log in to buy" (visitors). Pressing Buy only produced an "Out of stock" error.
- **Now:** when `stock` is 0, the page shows a disabled **"Unavailable"** button (the existing `Button` with `enable(False)`, so the usual greyed style) for visitors, regular customers and VIPs. Visitors are no longer asked to log in for a book they could not buy. The stock line ("Out of stock", red), Ask-the-Book, reviews and the Back button are unchanged. The administrator never had a buy button.
- **Always current:** the choice is made every time `App.book()` draws the page, so buying the last copy redraws it as "Unavailable" straight away.
- **Backend kept:** `accounts.purchase` still raises "Out of stock" (checked again).
- **Files:** `novelty/gui.py` (`book`).
- **Tested:** scripted GUI run: out-of-stock book as visitor, customer and VIP shows only a disabled "Unavailable" and still has Ask-the-Book, reviews and Back; in-stock book still shows "Log in to buy" / "Buy for $X" / "Buy … (VIP 10% off)"; a customer and a VIP buying the last copy of *Emma* turn the button to "Unavailable"; the core refusal still raises; the administrator page has no buy button. Screenshots `30_unavailable_customer`, `31_unavailable_visitor`, `32_unavailable_vip`. All 5 suites pass (44 tests).
- **Demo:** open *A Study in Scarlet* as visitor, customer and VIP.

---

## 5. Professor requirements

| # | Requirement | Status |
|---|---|---|
| 1 | VS, RC, VC, SU | Unchanged; navigation per role seen in screenshots |
| 2 | Top-3 recommendations | Exactly 3 shown; reasons now come from real data |
| 3 | Role-dependent chatbot | Public stock/price/low-stock from the catalog; finance, other customers' data and sales stay restricted (visitor, customer and admin all run with real Ollama) |
| 4 | Face/voice biometrics | Not changed; `test_auth.py` passes; **camera not tested** |
| 5 | Admin add/browse/keyword + image search | Filters combine; text attachment; image search unchanged and covered by synthetic-photo tests only |
| 6 | Balances, $1 fines, suspension, reopening | No defect; core tests pass |
| 7 | Weighted ratings, taboo words, warnings, demotions, order lists | No defect; core tests pass |
| 8 | VIP promotion and 10% discount | No defect; VIP price shown on book page and in chat |
| 9 | Local RAG + LLM fallback with sources | Sources/tags clearer; catalog step documented as a complement |
| 10 | Creative feature | Ask-the-Book: full-width, spoiler status (best effort), unsupported/paraphrase handling, text attachment |

---

## 6. Test results

### Automated (fake Ollama; run from the repo `.venv`)
| Suite | Passed |
|---|---|
| `tests/test_core.py` | 9 |
| `tests/test_ai.py` | 23 |
| `tests/test_chat_setup.py` | 3 |
| `tests/test_auth.py` | 2 |
| `tests/test_search.py` | 7 |
| **Total** | **44, 0 failures** |

Added over both sessions: reasons test (core), stock/price public, no-private-leak, low-stock/sold-out, unsupported question, chapter limit, text attachment (ai/search), two browse tests (search).

### Real Ollama (`llama3.2` + `nomic-embed-text`, temp data copy)
- **Chatbot, 23 questions as visitor / Ana / Ben / Admin.** Correct: Harry Potter → not in catalog; Emma → 2 left; Moby-Dick $10.00; The Time Machine; Frankenstein VIP $6.75; *A Study in Scarlet* → out of stock; capital of France → LLM; Sunday hours and return policy → RAG; revenue / "how many sold" / Ben's balance as visitor or customer → restricted; Ana's own balance → her account; Admin revenue and best seller → finance report. **Wrong before the fixes:** "What is low on stock?", "Is Dracula sold out?", "Which books are almost sold out?", "Are there any books running low?" → all fixed (D2, D3).
- **Ask-the-Book on Dracula and Pride and Prejudice, 16 questions.** Chapter 1 limit held: "Who kills Dracula?", "How does the book end?", "Does Elizabeth marry Darcy?" revealed nothing; with "the whole book" the model did answer them. "Who is Van Helsing?" at Chapter 1 → "can't find that". Paraphrases ("villain", "wealthy new neighbour") now reach the model and get sensible answers.
- **Known weak spot:** "What does the Count look like?" returned "doesn't seem to answer that" while "What is Count Dracula like?" answered. This is retrieval + a small model, not our filter.

### Scripted GUI + screenshots (macOS only)
Every screen below was opened through the real window, in both sizes, with an automatic check that no widget extends past the right edge (none did): visitor, customer and VIP Home; Browse (all, filtered, empty, bad date); Book page; Ask-the-Book before / answered / unsupported; Chat before / after (catalog, restricted, LLM, RAG labels) as visitor and customer; Register; Log in (**camera replaced by a placeholder so no camera was opened**); My account with history; all four Administration tabs.

### Screenshot findings by page
| Page | Result |
|---|---|
| Home (visitor / customer / VIP) | Good. Fixed the cramped "Science Fiction" button. Reasons now factual. |
| Browse, filtered, empty, bad date | Good. Counts, messages and Reset are clear. Cards of different heights because "No ratings yet" wraps; left as is. |
| Book details | Good. Price, stock, Buy/Log in to buy, then Ask the book, then Reviews. |
| Ask-the-Book | Good before and after: Answer card, Source card, spoiler status, visitor-limit note. |
| Chat | Good. Fixed the scroll position in a small window. |
| Register / Log in | Layout fine; the camera preview itself **not** assessed. |
| My account | Good. Signed amounts, status, VIP progress. |
| Admin (4 tabs) | Good, unchanged. |

---

## 7. Remaining manual tests (need a person)

1. **Face login / registration with a real camera**, including "Set up administrator" and the same-face two-account choice. Run the app, press Register, follow the prompts, log out, log in with your face, then try someone else's face (should be refused).
2. **Image search with a real phone photo** of a cover: Browse → "Search with a cover image" → pick the photo → the right book appears; try a non-cover photo (should find nothing).
3. **Windows**: run `python -m novelty.gui` and the installer in `installer/`; check fonts, the logo and that data is found.
4. **Full customer story:** register → deposit → buy until VIP → blocked review → warning/demotion → overdraft fine → suspension → admin reopen.
5. **Before the demo:** start Ollama, run `python3 scripts/prepare_books.py`, and do one Ask-the-Book question so the first answer is not slow.

## 8. Known limitations

- The small local model sometimes gives a weak answer or "doesn't seem to answer that" even when the book has it; the source line is the closest sentence, not proof.
- Spoiler protection is best effort (the model may know the plot).
- The "unknown name" check is simple: it relies on capital letters.
- Catalog lookup needs the book's full title; author/category stock questions go to RAG/LLM.
- A visitor asking "How many copies of Dracula have been sold?" gets "I don't have that information" rather than the restricted notice (nothing private is shown; same as before).
- The home page can recommend an out-of-stock book (e.g. *A Study in Scarlet*, the best seller); the card says "Out of stock" in red. Left as is (original ranking logic).
- **Version-control warning:** `data/` already differs from what is committed (a personal account, Admin's face reference and demo purchases). Do not commit those by accident, and note `git checkout -- data` would erase them.

## 9. Files changed (both sessions)

`.gitignore`, `README.md`, `docs/DESIGN.md`, `docs/FINAL_REPORT.md` (new) · `novelty/core/chat.py`, `core/catalog.py`, `core/askbook.py` · `novelty/gui.py`, `gui_chat.py`, `gui_search.py`, `ui.py` · `tests/test_core.py`, `test_ai.py`, `test_search.py`. (`data/*` shows as modified in git from the team's own use of the app, not from these changes.)

Review screenshots (outside the repo): `~/Documents/novelty-review-shots/` (names `NN_page.png`, `_small` = 840×600). No faces or personal accounts appear in them.

## 10. Recommended demo sequence (about 6 minutes)

1. **Home as visitor:** three picks with reasons (copies sold, views), category shortcuts.
2. **Browse:** `austen` + Romance → Horror (empty) → bad date → Reset; image search with a cover photo.
3. **Chat:** Harry Potter (not carried) → Scarlet (out of stock) → **"What is low on stock?"** → Dracula price → revenue (restricted) → capital of France (LLM) → help desk hours (RAG). Point at `via catalog / RAG / LLM / restricted`.
4. **Ask-the-Book:** *Dracula*, Chapter 1 → suggested question → Answer + Source → "Who is Van Helsing?" (not found yet) → switch to whole book to show the difference; explain it is best effort.
5. **Customer then Admin:** log in with face, buy a book, show balance/VIP progress; as Admin: Add Book with a `.txt` file and ask it a question; chat "What was our total revenue?" (works only for Admin).
