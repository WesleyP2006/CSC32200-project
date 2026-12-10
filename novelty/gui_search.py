"""Tkinter pieces for search and covers: search-by-image button and the Add Book cover picker.

gui.py calls image_search_bar(app, parent, results) and cover_picker(parent).
"""
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from . import ui
from .core import search
from .errors import NoveltyError
from .paths import DATA_DIR
from .ui import px


def image_search_bar(app, parent, results):
    """Adds a 'Search with a picture' button; shows the closest books inside `results`.
    The search runs in a background thread so the window never freezes."""
    busy = {"on": False}
    btn = ui.put(ui.Button(parent, "Search with a picture", lambda: go(), "line"))
    status = ui.text(parent, "Searching…", color=ui.SOFT)

    def go():
        if busy["on"]:
            return
        path = filedialog.askopenfilename(
            title="Choose a picture of a cover or an illustration",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if not path:
            return
        busy["on"] = True
        btn.enable(False)
        ui.put(status)
        outcome = {}

        def work():
            try:
                outcome["hits"] = search.image_search(app.store, DATA_DIR, path)
            except NoveltyError as e:
                outcome["error"] = str(e)
            except Exception as e:  # show it instead of hanging
                outcome["error"] = f"Image search failed: {e}"

        worker = threading.Thread(target=work, daemon=True)
        worker.start()

        def poll():
            if worker.is_alive():
                app.after(200, poll)
                return
            busy["on"] = False
            if not btn.winfo_exists():  # the user left this screen while it was running
                return
            btn.enable()
            status.pack_forget()
            if "error" in outcome:
                return messagebox.showerror("Novelty", outcome["error"])
            for w in results.winfo_children():
                w.destroy()
            hits = outcome["hits"]
            if not hits:
                ui.put(ui.text(results, "No book in the store has that picture. Try a clearer photo."))
                return
            app.browse_state = dict(app.browse_state, image=[bk["book_id"] for bk, _ in hits], filtered=False)
            show_image_hits(app, results, [bk for bk, _ in hits])

        poll()


def show_image_hits(app, results, books):
    """The books found by a picture (also used when Back returns to them)."""
    for w in results.winfo_children():
        w.destroy()
    ui.put(ui.text(results, f'{len(books)} book{"" if len(books) == 1 else "s"} that look like your photo', 17, "Bold"))
    app.book_grid(results, books)


def cover_picker(parent):
    """The (optional) cover image of a new book. Returns a StringVar holding the chosen file path."""
    var = tk.StringVar()
    ui.put(ui.h2(parent, "Cover image"))
    spot = ui.put(tk.Canvas(parent, height=px(204), width=1, bg=parent["bg"], highlightthickness=0))

    def show(*_):
        w = spot.winfo_width()
        spot.delete("all")
        spot.picture = ui.photo(var.get(), 130, 196, outside=parent["bg"]) if var.get() else None
        if spot.picture:
            spot.create_image(w / 2, px(102), image=spot.picture)
        else:
            x, y, e, d, dashes = w - px(1), px(203), px(1), px(20), {"width": px(2), "dash": px((6, 4))}
            for line in ((e + d / 2, e, x - d / 2, e), (e + d / 2, y, x - d / 2, y),
                         (e, e + d / 2, e, y - d / 2), (x, e + d / 2, x, y - d / 2)):
                spot.create_line(*line, fill=ui.SOFT, **dashes)
            for left, top, start in ((e, e, 90), (x - d, e, 0), (e, y - d, 180), (x - d, y - d, 270)):
                spot.create_arc(left, top, left + d, top + d, start=start, extent=90, style="arc", outline=ui.SOFT, **dashes)
            words = "That image can't be read" if var.get() else "No image chosen"
            spot.create_text(w / 2, px(102), text=words, font=ui.font(), fill=ui.INK)

    spot.bind("<Configure>", show)
    var.trace_add("write", show)

    def browse():
        path = filedialog.askopenfilename(
            title="Choose a cover image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if path:
            var.set(path)
            clear.pack(fill="x", pady=(px(14), 0), after=choose)

    choose = ui.put(ui.Button(parent, "Choose image", browse, "line"))
    clear = ui.Button(parent, "Remove image", lambda: (var.set(""), clear.pack_forget()), "line")
    return var


def text_picker(parent):
    """The (optional) plain-text file of a new book, which Ask-the-Book answers from. Returns a StringVar
    holding the chosen file path."""
    var = tk.StringVar()
    ui.put(ui.h2(parent, "Book text"))
    ui.put(ui.text(parent, "Optional. A plain .txt file, so readers can ask questions about this book.", color=ui.SOFT))
    chosen = ui.text(parent, "No file chosen", color=ui.INK)
    ui.put(chosen)

    def show(*_):
        chosen.configure(text=os.path.basename(var.get()) if var.get() else "No file chosen")

    var.trace_add("write", show)

    def browse():
        path = filedialog.askopenfilename(title="Choose the book's text", filetypes=[("Text files", "*.txt")])
        if path:
            var.set(path)
            clear.pack(fill="x", pady=(px(14), 0), after=choose)

    choose = ui.put(ui.Button(parent, "Choose text file", browse, "line"))
    clear = ui.Button(parent, "Remove text", lambda: (var.set(""), clear.pack_forget()), "line")
    return var
