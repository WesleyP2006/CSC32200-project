"""Tkinter pieces for search and covers: search-by-image button and the Add Book cover picker.

gui.py calls image_search_bar(app, parent, results) and cover_picker(parent).
"""
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .core import search
from .errors import NoveltyError

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")  # same folder gui.py uses


def image_search_bar(app, parent, results):
    """Adds a 'Search by cover image' button; shows the closest books inside `results`.
    The search runs in a background thread so the window never freezes."""
    busy = {"on": False}
    btn = ttk.Button(parent, text="Search by cover image…")
    btn.pack(anchor="w", pady=2)
    status = ttk.Label(parent, text="", style="Sub.TLabel")
    status.pack(anchor="w")

    def go():
        if busy["on"]:
            return
        path = filedialog.askopenfilename(
            title="Choose a cover photo",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if not path:
            return
        busy["on"] = True
        btn.state(["disabled"])
        status.config(text="Searching… the first search downloads the image model (about 600 MB) "
                           "and can take several minutes.")
        outcome = {}

        def work():
            try:
                outcome["hits"] = search.image_search(app.store, DATA_DIR, path)
            except NoveltyError as e:
                outcome["error"] = str(e)
            except Exception as e:  # model download or load problems: show them instead of hanging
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
            btn.state(["!disabled"])
            status.config(text="")
            if "error" in outcome:
                return messagebox.showerror("Novelty", outcome["error"])
            for w in results.winfo_children():
                w.destroy()
            hits = outcome["hits"]
            ttk.Label(results, text=f"{len(hits)} closest match(es) to your image").pack(anchor="w")
            app.book_table(results, [bk for bk, _ in hits])

        poll()

    btn.config(command=go)


def cover_picker(parent):
    """Adds a 'Cover image' row (optional) to a form. Returns a StringVar holding the chosen file path."""
    var = tk.StringVar()
    row = ttk.Frame(parent)
    row.pack(fill="x", pady=2)
    ttk.Label(row, text="Cover image").pack(side="left", padx=(0, 8))
    ttk.Entry(row, textvariable=var, width=30, state="readonly").pack(side="left")

    def browse():
        path = filedialog.askopenfilename(
            title="Choose a cover image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if path:
            var.set(path)

    ttk.Button(row, text="Browse…", command=browse).pack(side="left", padx=6)
    ttk.Button(row, text="Clear", command=lambda: var.set("")).pack(side="left")
    return var
