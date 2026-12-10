"""Chat screen (UC-10) and the Ask-the-Book box on the book page (UC-11).

Ollama can take several seconds to answer, so the core call runs on a worker thread and the window keeps
responding. Tk widgets are only touched on the main thread: the worker leaves its result in a queue that the
main thread checks every 150 ms with after().
"""
import queue
import threading
from tkinter import ttk

from . import ui
from .core import askbook, chat, chat_setup, llm
from .errors import NoveltyError
from .ui import px


def session(app):
    """State for whoever is using the app now. Logging in or out starts a fresh one, so nobody sees the
    previous person's chat (an SU's finance answers, say) or inherits their Ask-the-Book count."""
    who = app.user["user_id"] if app.user else None
    if app.ai_session is None or app.ai_session["who"] != who:
        app.ai_session = {"who": who, "chat": [], "busy": False, "refresh": None, "askbook_used": 0}
    return app.ai_session


def in_background(app, fn, args, done):
    """Run fn(*args) on a worker thread, then call done(result, error_text) on the Tk thread."""
    results = queue.Queue()

    def work():
        try:
            results.put((fn(*args), None))
        except NoveltyError as e:
            results.put((None, str(e)))
        except Exception as e:  # SR-07: report it, never crash the window
            results.put((None, f"Something went wrong: {e}"))

    def poll():
        try:
            result, error = results.get_nowait()
        except queue.Empty:
            app.after(150, poll)
            return
        done(result, error)

    threading.Thread(target=work, daemon=True).start()
    app.after(150, poll)


_setup = {"running": False, "text": "", "fraction": None}  # the one chat setup; it goes on if the person leaves the screen


def setup_bar(app, parent, gap=0, ready_note=False):
    """A "Set up chat" button with progress. Shows nothing when chat already works (or, with ready_note, a
    one-line "ready" note). While Ollama is checked it says so."""
    bar = ui.put(ui.frame(parent), 0)
    checking = []

    def say(words, color=ui.SOFT):
        return ui.put(ui.text(bar, words, color=color))

    def check():
        if ready_note and not bar.winfo_children():
            checking.append(say("Checking that the AI model is ready…"))
        in_background(app, chat_setup.status, (), show)

    def show(status, error):
        if not bar.winfo_exists():
            return
        if _setup["running"]:
            return progress()
        while checking:
            checking.pop().destroy()
        if error:
            return
        if status["ready"]:
            if ready_note:
                say(f"AI model ready: {llm.CHAT_MODEL} runs on this computer through Ollama.")
            return
        if gap:
            ui.put(ui.frame(bar, height=gap))
        if status["problem"]:
            return say(status["problem"], ui.RED)
        size = f'It downloads about {status["models_gb"]:.1f} GB' + ("." if status["installed"] else ", plus the free Ollama app.")
        if status["warning"]:
            say(status["warning"], ui.RED)
        if not status["running"] and status["installed"]:
            say("Ollama is installed but not running. Start the Ollama app, or press Set up chat to start it.", ui.RED)
        else:
            say(f"Chat is not set up on this computer yet. {size}")
        ui.put(ui.Button(bar, "Set up chat", start), fill="none", anchor="w")
        ui.put(ui.frame(bar, height=6))

    def start():
        if not _setup["running"]:
            _setup.update(running=True, text="Checking this computer…", fraction=None)
            in_background(app, chat_setup.run, (lambda text, fraction: _setup.update(text=text, fraction=fraction),),
                          lambda _, error: _setup.update(running=False, text=error or ""))
        progress()

    def progress():
        for w in bar.winfo_children():
            w.destroy()
        label = say("")
        meter = ttk.Progressbar(bar, maximum=1.0, length=px(240))

        def tick():
            if not bar.winfo_exists():
                return
            if _setup["running"]:
                label.configure(text=_setup["text"])
                if _setup["fraction"] is not None:
                    meter.pack(anchor="w", pady=px((2, 8)))
                    meter.configure(value=_setup["fraction"])
                return app.after(300, tick)
            meter.destroy()
            if _setup["text"]:
                label.configure(text=_setup["text"], fg=ui.RED)
                check()  # shows the button again
            else:
                label.configure(text="Chat is ready.")

        tick()

    if _setup["running"]:
        progress()
    else:
        check()


def source_note(tag):
    """The small line under an answer, saying where it came from."""
    if tag == "restricted":
        return "restricted · only the administrator can see this information"
    if tag.startswith("via LLM"):
        return tag + " · general AI answer, not from store records"
    return tag


def chat_screen(app):
    s = session(app)
    role = app.role()
    app.heading("Chat with Novelty", {
        "VS": "Ask about the store, our books, or anything else",
        "SU": "Ask about the store, the books, sales and finances, or anything else",
    }.get(role, "Ask about the store, our books, your account, or anything else"))

    main, side = ui.columns(app.body)
    setup_bar(app, main, ready_note=True)
    log = ui.put(ui.frame(main), 0)
    row = ui.put(ui.frame(main), 20)
    question = ui.Field(row, "Your question", "Type a question")
    question.pack(side="left", fill="x", expand=True, padx=px((0, 12)))
    send = ui.Button(row, "Send", lambda: ask())
    send.pack(side="left", anchor="s")

    box = ui.panel(side)
    ui.put(ui.h2(box, "Try asking"))
    for example in {"VS": ("When is the help desk open?", "Who wrote Dracula?", "How do I become a VIP?"),
                    "SU": ("How much have we sold?", "What books are low on stock?", "When is the help desk open?"),
                    "VC": ("What should I read next?", "What is my balance?", "Who wrote Dracula?"),
                    }.get(role, ("What is my balance?", "Who wrote Dracula?", "How do I become a VIP?")):
        ui.put(ui.Button(box, example, lambda q=example: ask(q), "line"))
    ui.put(ui.rich(box, ("via RAG", " means the answer came from the store's information. ",
                         "via catalog", " means it came from the book records (stock and prices). ",
                         "via LLM", " means the AI answered on its own. ",
                         "restricted", " means only the administrator can see it.")))
    ui.put(ui.Button(box, "Clear chat", lambda: clear(), "line"))

    def render():
        for w in log.winfo_children():
            w.destroy()
        if not s["chat"]:
            ui.put(ui.bubble(log, "Hi! What would you like to know?"))
        for kind, words, source in s["chat"]:
            ui.put(ui.bubble(log, words, kind == "you", source_note(source), kind == "error"), 12)
        if s["busy"]:
            ui.put(ui.bubble(log, "Thinking… the first answer can take a little longer."), 12)
        send.enable(not s["busy"])
        if s["chat"]:  # keep the newest message and the question box in view
            app.update_idletasks()  # end the view at the question box (in a narrow window the side panel is below it)
            end = row.winfo_rooty() - app.page.winfo_rooty() + row.winfo_height() + px(32)
            app.canvas.yview_moveto(max(end - app.canvas.winfo_height(), 0) / app.page.winfo_height())

    def clear():
        if not s["busy"]:
            s["chat"].clear()
            render()

    def refresh():
        if log.winfo_exists():  # the person may have moved to another screen meanwhile
            render()

    def ask(words=None):
        text = words or question.get().strip()
        if not text or s["busy"]:
            return
        if not words:
            question.var.set("")
        s["chat"].append(("you", text, ""))
        s["busy"] = True

        def done(result, error):
            s["busy"] = False
            s["chat"].append(("bot", result[0], result[1]) if result else ("error", error, ""))
            if s["refresh"]:
                s["refresh"]()

        in_background(app, chat.answer, (app.store, text, app.user), done)
        render()

    s["refresh"] = refresh
    app.bind("<Return>", lambda e: ask())
    question.entry.focus_set()
    render()


def ask_book_box(app, box, book):
    """The whole width of the book page: reading progress and spoiler status, the question, then the answer
    in one card and the passage it came from in another."""
    ui.put(ui.h2(box, "Ask the book"))
    if not askbook.has_text(app.store, book):  # UC-11: tell the user the text is missing
        ui.put(ui.text(box, "The full text of this book is not available yet, so it can't answer questions. "
                            "The administrator can attach a plain-text file when adding a book.", color=ui.SOFT), 6)
        return
    ui.put(ui.text(box, "Answers come from the book's own text, together with the closest passage found for your question.",
                   color=ui.SOFT), 4)
    setup_bar(app, box, 6)
    s = session(app)

    names = askbook.chapter_names(app.store, book)
    top = ui.put(ui.frame(box), 18)
    top.columnconfigure(0, weight=2, uniform="ask")
    top.columnconfigure(1, weight=3, uniform="ask")
    pick = None
    if names:
        choices = ["The whole book"] + [f"{i}. {n}" if names.count(n) > 1 else n for i, n in enumerate(names, 1)]
        pick = ui.Field(top, "I've read up to", choices=choices, changed=lambda: (
            askbook.set_reading_progress(app.store, app.user, s, book, pick.index()), spoiler_status()))
        pick.grid(row=0, column=0, sticky="new", padx=px((0, 18)))
        saved = askbook.reading_progress(app.user, s, book)
        pick.var.set(choices[saved if saved and saved <= len(names) else 0])
    status = ui.Box(top, ui.PALE, None, radius=12, padx=16, pady=12)
    status.grid(row=0, column=1, sticky="new")
    status_title = ui.put(ui.text(status.inside, "", 17, "Bold"), 0)
    status_body = ui.put(ui.text(status.inside, "", 15, color=ui.SOFT), 4)
    ui.put(ui.text(status.inside, askbook.SPOILER_NOTE, 14, color=ui.SOFT), 6)

    def spoiler_status():
        i = pick.index() if pick else 0
        if i:
            status_title.configure(text=f"Reading up to {names[i - 1]} · spoiler protection ON")
            status_body.configure(text="Only passages from the start of the book through "
                                       f"{names[i - 1]} are used to answer.")
        elif names:
            status_title.configure(text="Whole book · spoiler protection OFF")
            status_body.configure(text="Every chapter can be used. Pick the chapter you have reached to hide the rest.")
        else:
            status_title.configure(text="Whole book · spoiler protection not available")
            status_body.configure(text="This text has no chapter headings, so the whole book is always used.")

    spoiler_status()

    ui.put(ui.text(box, "Try asking", 15, "Semi", wrap=False), 18)
    for words in askbook.SUGGESTIONS:
        ui.put(ui.link(box, words, lambda w=words: ask(w)), 6, fill="none", anchor="w")

    row = ui.put(ui.frame(box), 16)
    question = ui.Field(row, "Your question", f"Ask about {book['title']}")
    question.pack(side="left", fill="x", expand=True, padx=px((0, 12)))
    button = ui.Button(row, "Ask the book", lambda: ask())
    button.pack(side="left", anchor="s")
    note = ui.put(ui.text(box, "", 15, color=ui.SOFT), 8)
    log = ui.frame(box)

    def limit_note():
        left = askbook.questions_left(app.user, s)
        if left is None:
            note.pack_forget()
        elif left == 0:
            button.enable(False)
            note.configure(text="You have used your 3 free questions. Register or log in to ask as many as you like.")
        else:
            note.configure(text=f"Visitors can ask {askbook.VISITOR_LIMIT} questions: {left} left.")

    def card(fill, edge, heading, words, small=""):
        """A rounded card: a small heading, the text, and an optional note under it."""
        card = ui.Box(log, fill, edge, radius=14, padx=18, pady=14)
        ui.put(card, 12)
        ui.put(ui.text(card.inside, heading, 14, "Bold", ui.SOFT), 0)
        ui.put(ui.text(card.inside, words, 18), 6)
        if small:
            ui.put(ui.text(card.inside, small, 14, color=ui.SOFT), 8)

    def show(asked, result=None, error="", wait=False):
        for w in log.winfo_children():
            w.destroy()
        log.pack(fill="x", pady=px((10, 0)))
        ui.put(ui.text(log, f"You asked: {asked}", 16, "Semi"), 0)
        if wait:
            ui.put(ui.text(log, "Reading the book… The first question about a book takes longer.", color=ui.SOFT), 12)
        elif error:
            ui.put(ui.text(log, error, color=ui.RED), 12)
        else:
            answer, tag, source = result
            card(ui.PALE, None, "ANSWER", answer, tag)
            if source:
                where, sentence = source
                card(ui.WHITE, ui.EDGE, "CLOSEST SUPPORTING PASSAGE" + (f" · {where}" if where else ""), f"“{sentence}”",
                     "The closest passage the search found for your question. It supports the answer, but may not be the exact place the answer came from.")

    def ask(words=None):
        text = words or question.get().strip()
        if not text or not button.enabled:
            return
        button.enable(False)
        question.var.set("")
        show(text, wait=True)
        read_up_to = pick.index() if pick else None

        def done(result, error):
            if not log.winfo_exists():
                return
            button.enable()
            show(text, result, error)
            limit_note()

        in_background(app, askbook.answer, (app.store, book, text, app.user, s, read_up_to), done)

    question.entry.bind("<Return>", lambda e: ask())
    limit_note()
