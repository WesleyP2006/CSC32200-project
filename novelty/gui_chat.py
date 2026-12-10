"""Chat screen (UC-10) and the Ask-the-Book box on the book page (UC-11).

Ollama can take several seconds to answer, so the core call runs on a worker thread and the window keeps
responding. Tk widgets are only touched on the main thread: the worker leaves its result in a queue that the
main thread checks every 150 ms with after().
"""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from .core import askbook, chat, chat_setup
from .errors import NoveltyError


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


def setup_bar(app, parent):
    """A "Set up chat" button with progress. Shows nothing when chat already works."""
    bar = ttk.Frame(parent)
    bar.pack(fill="x")

    def say(text, **kw):
        label = ttk.Label(bar, text=text, wraplength=640, justify="left", **kw)
        label.pack(anchor="w")
        return label

    def check():
        in_background(app, chat_setup.status, (), show)

    def show(status, error):
        if not bar.winfo_exists():
            return
        if _setup["running"]:
            return progress()
        if error or status["ready"]:
            return
        if status["problem"]:
            return say(status["problem"], foreground="firebrick")
        size = f'It downloads about {status["models_gb"]:.1f} GB' + ("." if status["installed"] else ", plus the free Ollama app.")
        if status["warning"]:
            say(status["warning"], foreground="firebrick")
        say(f"Chat is not set up on this computer yet. {size}", style="Sub.TLabel")
        ttk.Button(bar, text="Set up chat", command=start).pack(anchor="w", pady=(2, 8))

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
        meter = ttk.Progressbar(bar, maximum=1.0, length=400)

        def tick():
            if not bar.winfo_exists():
                return
            if _setup["running"]:
                label.configure(text=_setup["text"])
                if _setup["fraction"] is not None:
                    meter.pack(anchor="w", pady=(2, 8))
                    meter.configure(value=_setup["fraction"])
                return app.after(300, tick)
            meter.destroy()
            if _setup["text"]:
                label.configure(text=_setup["text"], foreground="firebrick")
                check()  # shows the button again
            else:
                label.configure(text="Chat is ready.")

        tick()

    if _setup["running"]:
        progress()
    else:
        check()


def chat_screen(app):
    s = session(app)
    role = app.role()
    app.heading("Chat with Novelty", {
        "VS": "Ask about the store, our books, or anything else.",
        "SU": "Ask about the store, the books, sales and finances, or anything else.",
    }.get(role, "Ask about the store, our books, your account, or anything else."))

    setup_bar(app, app.body)
    frame = ttk.Frame(app.body)
    frame.pack(fill="both", expand=True)
    log = tk.Text(frame, wrap="word", height=16, padx=10, pady=8, relief="flat", borderwidth=0,
                  highlightthickness=1, highlightbackground="gray75", cursor="arrow",
                  font="TkDefaultFont")  # same font as the rest of the app (Text defaults to a typewriter font)
    bar = ttk.Scrollbar(frame, orient="vertical", command=log.yview)
    log.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    log.pack(side="left", fill="both", expand=True)
    log.tag_configure("you", font=("TkDefaultFont", 11, "bold"), spacing1=12)
    log.tag_configure("bot", spacing1=4)
    log.tag_configure("source", foreground="gray45", font=("TkDefaultFont", 9, "italic"), spacing3=4)
    log.tag_configure("error", foreground="firebrick", spacing1=4)

    row = ttk.Frame(app.body)
    row.pack(fill="x", pady=(8, 0))
    question = tk.StringVar()
    entry = ttk.Entry(row, textvariable=question)
    entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    send = ttk.Button(row, text="Send", command=lambda: ask())
    send.pack(side="left")
    ttk.Label(app.body, text='"via RAG" = answered from the store\'s own files and records.   '
                             '"LLM" = answered by the AI model on its own.', style="Sub.TLabel").pack(anchor="w")

    examples = {"VS": "“When is the help desk open?”  “Who wrote Dracula?”  “How do I become a VIP?”",
                "SU": "“How much revenue have we made?”  “Which books are low on stock?”  "
                      "“When is the help desk open?”"}

    def render():
        log.configure(state="normal")
        log.delete("1.0", "end")
        if not s["chat"]:
            log.insert("end", "Try asking: " + examples.get(
                role, "“What is my balance?”  “Who wrote Dracula?”  “How do I become a VIP?”") + "\n", "source")
        for kind, text, source in s["chat"]:
            if kind == "you":
                log.insert("end", f"You: {text}\n", "you")
            elif kind == "bot":
                log.insert("end", text + "\n", "bot")
                log.insert("end", f"[{source}]\n", "source")
            else:
                log.insert("end", text + "\n", "error")
        if s["busy"]:
            log.insert("end", "Novelty is thinking…\n", "source")
        log.configure(state="disabled")
        log.see("end")
        send.state(["disabled"] if s["busy"] else ["!disabled"])

    def refresh():
        if log.winfo_exists():  # the person may have moved to another screen meanwhile
            render()

    def ask(*_):
        text = question.get().strip()
        if not text or s["busy"]:
            return
        question.set("")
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
    app.bind("<Return>", ask)
    entry.focus_set()
    render()


def ask_book_box(app, parent, book):
    box = ttk.LabelFrame(parent, text="Ask-the-Book", padding=8)
    box.pack(fill="x", pady=(8, 0))
    if not askbook.has_text(app.store, book):  # UC-11: tell the user the text is missing
        ttk.Label(box, text="The full text of this book is not available yet, so it can't answer questions.",
                  style="Sub.TLabel").pack(anchor="w")
        return
    setup_bar(app, box)
    s = session(app)

    # Spoiler guard: the reader picks the last chapter they have read, and answers stop there
    names = askbook.chapter_names(app.store, book)
    pick = None
    if names:
        ttk.Label(box, text="Spoiler guard: I've read up to").pack(anchor="w")
        pick = ttk.Combobox(box, values=["the whole book (spoiler guard off)"] + names, state="readonly", width=40)
        pick.pack(anchor="w", pady=(0, 6))
        saved = askbook.reading_progress(app.user, s, book)
        pick.current(saved if saved and saved <= len(names) else 0)
        pick.bind("<<ComboboxSelected>>",
                  lambda _: askbook.set_reading_progress(app.store, app.user, s, book, pick.current()))

    row = ttk.Frame(box)
    row.pack(fill="x")
    question = tk.StringVar()
    entry = ttk.Entry(row, textvariable=question)
    entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    button = ttk.Button(row, text="Ask the book", command=lambda: ask())
    button.pack(side="left")
    out = ttk.Label(box, text="", wraplength=640, justify="left")
    out.pack(anchor="w", pady=(6, 0))
    source = ttk.Label(box, text="", style="Sub.TLabel", wraplength=640, justify="left")
    source.pack(anchor="w")
    note = ttk.Label(box, text="", style="Sub.TLabel", wraplength=640)
    note.pack(anchor="w")

    def limit_note():
        left = askbook.questions_left(app.user, s)
        if left is None:
            return 'Ask anything about this book, e.g. "Who is the main character?"'
        if left == 0:
            button.state(["disabled"])
            return "You have used your 3 free questions. Register or log in to ask as many as you like."
        return f"Visitors can try {askbook.VISITOR_LIMIT} questions: {left} left. Log in to ask as many as you like."

    def ask(*_):
        text = question.get().strip()
        if not text or button.instate(["disabled"]):
            return
        button.state(["disabled"])
        out.configure(text=f"Q: {text}\nReading the book… (the first question about a book takes longer)")
        source.configure(text="")
        note.configure(text="")
        read_up_to = pick.current() if pick else None

        def done(result, error):
            if not out.winfo_exists():
                return
            button.state(["!disabled"])
            out.configure(text=f"Q: {text}\n" + (f"A: {result[0]}" if result else error))
            if result and result[2]:  # the sentence the answer is based on
                where, sentence = result[2]
                source.configure(text=f"Based on {where}: “{sentence}”" if where else f"Based on: “{sentence}”")
            note.configure(text=(f"[{result[1]}]   " if result else "") + limit_note())

        in_background(app, askbook.answer, (app.store, book, text, app.user, s, read_up_to), done)

    entry.bind("<Return>", ask)
    note.configure(text=limit_note())
