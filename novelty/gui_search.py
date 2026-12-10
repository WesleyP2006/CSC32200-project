"""Tkinter pieces for search and covers: search-by-image button and the Add Book cover picker.

gui.py calls image_search_bar(app, parent, results) and cover_picker(parent).
"""
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from . import ui
from .core import search
from .errors import NoveltyError
from .paths import DATA_DIR


def image_search_bar(app, parent, results):
    """Adds a 'Search by cover image' button; shows the closest books inside `results`.
    The search runs in a background thread so the window never freezes."""
    busy = {"on": False}
    btn = ui.put(ui.Button(parent, "Search with a cover image", lambda: go(), "line"))
    status = ui.text(parent, "Searching…", color=ui.SOFT)

    def go():
        if busy["on"]:
            return
        path = filedialog.askopenfilename(
            title="Choose a cover photo",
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
                ui.put(ui.text(results, "No book in the store has that cover. Try a clearer photo."))
                return
            app.book_grid(results, [bk for bk, _ in hits])

        poll()


def cover_picker(parent):
    """The (optional) cover image of a new book. Returns a StringVar holding the chosen file path."""
    var = tk.StringVar()
    ui.put(ui.h2(parent, "Cover image"))
    spot = ui.put(tk.Canvas(parent, height=204, width=1, bg=parent["bg"], highlightthickness=0))

    def show(*_):
        w = spot.winfo_width()
        spot.delete("all")
        spot.picture = ui.photo(var.get(), 130, 196, outside=parent["bg"]) if var.get() else None
        if spot.picture:
            spot.create_image(w / 2, 102, image=spot.picture)
        else:
            x, y, dashes = w - 1, 203, {"width": 2, "dash": (6, 4)}
            for line in ((11, 1, x - 10, 1), (11, y, x - 10, y), (1, 11, 1, y - 10), (x, 11, x, y - 10)):
                spot.create_line(*line, fill=ui.SOFT, **dashes)
            for left, top, start in ((1, 1, 90), (x - 20, 1, 0), (1, y - 20, 180), (x - 20, y - 20, 270)):
                spot.create_arc(left, top, left + 20, top + 20, start=start, extent=90, style="arc", outline=ui.SOFT, **dashes)
            words = "That image can't be read" if var.get() else "No image chosen"
            spot.create_text(w / 2, 102, text=words, font=ui.font(), fill=ui.INK)

    spot.bind("<Configure>", show)
    var.trace_add("write", show)

    def browse():
        path = filedialog.askopenfilename(
            title="Choose a cover image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if path:
            var.set(path)
            ui.put(clear)

    ui.put(ui.Button(parent, "Choose image", browse, "line"))
    clear = ui.Button(parent, "Remove image", lambda: (var.set(""), clear.pack_forget()), "line")
    return var
