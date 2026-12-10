"""Tkinter GUI: the menu on the left, one screen at a time on the right. The pieces are in ui.py.

Run from the repo root:  python3 -m novelty.gui
"""
import gc
import math
import os
from datetime import datetime

os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")  # macOS system Tk prints a harmless warning otherwise

import tkinter as tk  # noqa: E402
from tkinter import messagebox, ttk  # noqa: E402

from . import gui_biometric, gui_chat, gui_search, ui  # noqa: E402
from .core import accounts, catalog, reviews, search  # noqa: E402
from .errors import NoveltyError  # noqa: E402
from .paths import DATA_DIR  # noqa: E402
from .store import Store  # noqa: E402
from .ui import px  # noqa: E402

ROLE_NAMES = {"RC": "Customer", "VC": "VIP", "SU": "Admin"}


def _num(text, cast):
    try:
        v = cast(text)
    except ValueError:
        return -1  # core rejects negatives with a readable message
    return v if math.isfinite(v) else -1  # float() accepts "inf"/"nan"; never let those reach a balance


class App(tk.Tk):
    def __init__(self, store):
        gc.disable()  # old screens must be cleaned up on the main thread, so show() does it
        ui.load_fonts()
        ui.fit_screen()
        super().__init__()
        self.title("Novelty")
        self.light_mode()
        w, h = self.winfo_screenwidth() - px(40), self.winfo_screenheight() - px(120)
        self.geometry(f"{min(px(1280), w)}x{min(px(800), h)}")
        self.minsize(min(px(820), w), min(px(540), h))
        self.configure(bg=ui.BG)
        self.iconphoto(True, tk.PhotoImage(file=os.path.join(ui.ASSETS, "icon.png")))
        self.store = store
        self.user = None  # None = visitor
        self.current = None
        self.admin_tab = 0
        self.ai_session = None  # chat history and Ask-the-Book count, see gui_chat.session
        self.nav = tk.Frame(self, bg=ui.WHITE, width=px(223))
        self.nav.pack(side="left", fill="y")
        self.nav.pack_propagate(False)
        tk.Frame(self, bg=ui.EDGE, width=px(1)).pack(side="left", fill="y")
        self._scrolling_body()
        self.show(self.home)

    # ---- plumbing ----
    def light_mode(self):
        """Keep scroll bars and menus light on a Mac in dark mode, like the rest of the app."""
        for command in (("wm", "attributes", ".", "-appearance", "aqua"),
                        ("::tk::unsupported::MacWindowStyle", "appearance", ".", "aqua")):
            try:
                return self.tk.call(*command)
            except tk.TclError:
                pass

    def _scrolling_body(self):
        self.canvas = tk.Canvas(self, bg=ui.BG, highlightthickness=0, yscrollincrement=1)  # 1 unit = 1 pixel
        bar = ttk.Scrollbar(self, command=self.canvas.yview)
        self.canvas.pack(side="left", fill="both", expand=True)
        page = self.page = tk.Frame(self.canvas, bg=ui.BG)
        window = self.canvas.create_window(0, 0, anchor="nw", window=page)
        page.columnconfigure(0, weight=1)
        self.body = tk.Frame(page, bg=ui.BG, padx=px(40), pady=px(32))

        def moved(first, last):
            bar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                bar.place_forget()
            else:
                bar.place(relx=1, anchor="ne", relheight=1)

        self.canvas.configure(yscrollcommand=moved)
        self.body.grid(row=0, column=0, sticky="nsew")

        def resized(event):
            self.canvas.itemconfigure(window, width=event.width)
            page.rowconfigure(0, weight=1, minsize=event.height)

        self.canvas.bind("<Configure>", resized)
        page.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=(0, 0, e.width, e.height)))

        def scroll(event, pixels):
            w = event.widget
            if not isinstance(w, str) and w.winfo_toplevel() is self:
                self.canvas.yview_scroll(int(pixels), "units")

        def wheel(event):  # one notch is 120, but 1 on a Mac with Tk 8
            scroll(event, ui.scale * (-event.delta * 15 if abs(event.delta) < 30 else -event.delta / 3))

        def touchpad(event):  # Tk 9: the low 16 bits are the vertical movement, as a signed number
            scroll(event, 0x8000 - ((event.delta & 0xFFFF) ^ 0x8000))

        def reveal(_):  # moving with the Tab key must not lose the focused control below the window
            w = self.focus_get()
            if w is None or not str(w).startswith(f"{self.body}."):
                return
            top = w.winfo_rooty() - page.winfo_rooty()
            if not 0 <= top - self.canvas.canvasy(0) <= self.canvas.winfo_height() - w.winfo_height():
                self.canvas.yview_moveto(max(top - px(40), 0) / page.winfo_height())

        self.bind_all("<MouseWheel>", wheel)
        for tab in ("<<NextWindow>>", "<<PrevWindow>>"):
            self.bind_all(tab, reveal, add="+")
        if tk.TkVersion >= 9:
            self.bind_all("<TouchpadScroll>", touchpad)

    def role(self):
        return self.user["role"] if self.user else "VS"

    def show(self, screen, *args):
        self.current = (screen, args)
        self.unbind("<Return>")
        for w in self.nav.winfo_children() + self.body.winfo_children():
            w.destroy()
        tk.Label(self.nav, image=ui.asset("logo.png", 160, 40), bg=ui.WHITE, bd=0).pack(anchor="w", padx=px(32), pady=px((28, 27)))
        items = [("Home", self.home), ("Browse", self.browse), ("Chat", self.chat)]
        if self.user is None:
            items += [("Register", self.register), ("Log in", self.login)]
        if self.role() in ("RC", "VC"):
            items.append(("My account", self.account))
        if self.role() == "SU":
            items.append(("Administration", self.admin))
        if self.user:
            items.append(("Log out", self.logout))
        inside = {self.book: self.browse, self.login_list: self.login, self.admin_setup: self.login}.get(screen, screen)
        for label, fn in items:
            ui.Button(self.nav, label, lambda f=fn: self.show(f), "nav", fn == inside).pack(fill="x", padx=px(18), pady=px((0, 4)))
        who = "Visitor"
        if self.user:
            who = self.user["name"] + (f' · ${self.user["balance"]:.2f}' if self.role() != "SU" else "")
        ui.text(self.nav, who, color=ui.SOFT).pack(side="bottom", fill="x", padx=px(32), pady=px((0, 42)))
        gc.collect()
        screen(*args)
        self.canvas.yview_moveto(0)

    def run(self, fn, *args, then, ok=None):
        """Call a core function: show its error, or confirm and redraw the screen."""
        was_rc = self.role() == "RC"
        try:
            fn(*args)
        except NoveltyError as e:
            messagebox.showerror("Novelty", str(e))
            if self.user and self.user.get("status") == "suspended":
                self.user = None
                self.show(self.home)
            else:
                self.show(*then)  # redraw: a fine or warning may have changed the balance or role
            return
        if ok:
            if was_rc and self.role() == "VC":
                ok += "\n\nCongratulations! You have been promoted to VIP Customer (10% off all books)!"
            messagebox.showinfo("Novelty", ok)
        self.show(*then)

    def heading(self, words, sub=None):
        ui.text(self.body, words, 38, "Title", pady=px(2)).pack(fill="x")
        if sub:
            ui.text(self.body, sub, 18, color=ui.SOFT).pack(fill="x", pady=px((4, 0)))
        ui.frame(self.body, height=26 if sub else 24).pack()

    def book_grid(self, parent, books):
        if not books:
            ui.put(ui.text(parent, "No books found.", color=ui.SOFT))
        ui.put(ui.spread(parent, [lambda p, b=b: self.book_card(p, b) for b in books] + [self.ask_card]))

    def book_card(self, parent, b):
        box = ui.Box(parent, radius=16, padx=17, pady=17)
        self.cover(box.inside, b, 78, 114).pack(side="left", padx=px((0, 18)))
        words = ui.frame(box.inside)
        words.pack(side="left", fill="x", expand=True)
        ui.text(words, b["title"], weight="Bold").pack(fill="x")
        ui.text(words, b["author"], 15, color=ui.SOFT).pack(fill="x")
        price = f'${b["price"]:.2f}' + ("" if b["stock"] else " · Out of stock")
        ui.text(words, price, weight="Semi").pack(fill="x")
        ui.clickable(box, lambda: self.open_book(b))
        return box

    def ask_card(self, parent):
        box = ui.Box(parent, ui.BLUE, ui.BLUE, radius=16, padx=17, pady=17)
        tk.Label(box.inside, image=ui.asset("face.png", 78, 93), bg=ui.BLUE, bd=0).pack(side="left", padx=px((0, 18)))
        words = ui.frame(box.inside)
        words.pack(side="left", fill="x", expand=True)
        ui.text(words, "Not sure what to read?", 19, "Bold", ui.WHITE).pack(fill="x")
        ui.text(words, "Ask me", color=ui.WHITE).pack(fill="x")
        ui.clickable(box, lambda: self.show(self.chat))
        return box

    def cover(self, parent, b, w, h=None):
        pic = ui.photo(search.cover_file(DATA_DIR, b), w, h, 5 if h else 4, parent["bg"])
        return tk.Label(parent, image=pic or ui.asset("face.png", w, round(w * 1.19)), bg=parent["bg"], bd=0, padx=0, pady=0)

    # ---- screens ----
    def home(self):
        customer = self.role() in ("RC", "VC")
        if customer:
            self.heading(f'Welcome back, {self.user["name"]}', "Picked for you, based on what you buy and browse")
        else:
            self.heading("Welcome to Novelty", "Popular right now")
        main, side = ui.columns(self.body)
        self.book_grid(main, catalog.recommend(self.store, self.user))
        box = ui.panel(side)
        if self.user is None:
            ui.put(ui.h2(box, "New here?"))
            ui.put(ui.text(box, "Register to buy books and get picks based on what you read.", color=ui.SOFT))
            ui.put(ui.Button(box, "Register", lambda: self.show(self.register)))
            ui.put(ui.Button(box, "Log in", lambda: self.show(self.login), "line"))
        elif customer:
            ui.put(ui.text(box, "Balance"))
            ui.put(ui.text(box, f'${self.user["balance"]:.2f}', 46, "Big"), 8)
            ui.put(ui.Button(box, "My account", lambda: self.show(self.account)))
        else:
            ui.put(ui.h2(box, "Run the store"))
            ui.put(ui.Button(box, "Administration", lambda: self.show(self.admin)))

    def browse(self):
        self.heading("Browse and search", "Find a book by its title, author or cover")
        results, side = ui.columns(self.body)
        box = ui.panel(side)
        cats = ["Any"] + sorted({b["category"] for b in self.store.books})
        keyword, category, author, since = [ui.put(f) for f in (
            ui.Field(box, "Keyword", "Try Dracula"), ui.Field(box, "Category", choices=cats),
            ui.Field(box, "Author"), ui.Field(box, "Added since", "YYYY-MM-DD"))]

        def go(*_):
            for w in results.winfo_children():
                w.destroy()
            q = keyword.get().strip()
            cat = "" if category.get() == "Any" else category.get()
            books = (search.keyword_search(self.store, q) if q
                     else catalog.browse(self.store, cat, author.get(), since.get()))
            self.book_grid(results, books)

        ui.put(ui.Button(box, "Search", go))
        gui_search.image_search_bar(self, box, results)
        self.bind("<Return>", go)
        go()

    def open_book(self, b):
        catalog.record_view(self.store, self.user, b)
        self.show(self.book, b)

    def book(self, b):
        avg, n = reviews.weighted_avg(self.store, b["book_id"])
        self.heading(b["title"], f'{b["author"]} · {b["category"]}' + (f" · Rated {avg} out of 5" if n else ""))
        main, side = ui.columns(self.body)
        top = ui.put(ui.frame(main))
        self.cover(top, b, 170).pack(side="left", anchor="n", padx=px((0, 26)))
        info = ui.frame(top)
        info.pack(side="left", anchor="n")
        ui.text(info, f'${b["price"]:.2f}', 32, "Bold", wrap=False).pack(anchor="w")
        ui.text(info, f'{b["stock"]} in stock' if b["stock"] else "Out of stock", wrap=False).pack(anchor="w", pady=px(12))
        if self.role() in ("RC", "VC"):
            price = accounts.checkout_price(self.user, b)
            words = f"Buy for ${price:.2f}" + (" (VIP 10% off)" if self.role() == "VC" else "")
            ui.Button(info, words, lambda: self.run(
                accounts.purchase, self.store, self.user, b, then=(self.book, b),
                ok=f'You bought "{b["title"]}".')).pack(anchor="w")
        elif self.user is None:
            ui.Button(info, "Log in to buy", lambda: self.show(self.login)).pack(anchor="w")

        gui_chat.ask_book_box(self, ui.panel(side), b)

        ui.put(ui.h2(main, "Reviews"), 20)
        rs = [r for r in self.store.ratings if r["book_id"] == b["book_id"]]
        names = {u["user_id"]: u["name"] for u in self.store.users}
        for r in reversed(rs):
            line = ui.put(ui.frame(main))
            ui.text(line, "★" * r["stars"] + "☆" * (5 - r["stars"]), wrap=False).pack(side="left", padx=px((0, 5)))
            ui.text(line, names.get(r["user_id"], "Visitor"), weight="Bold", wrap=False).pack(side="left")
            if r["verified"]:
                ui.text(line, ", purchased", wrap=False).pack(side="left")
            ui.put(ui.text(main, r["comment"] or "(no comment)"), 0)
        if not rs:
            ui.put(ui.text(main, "Be the first to review this book.", color=ui.SOFT))
        row = ui.put(ui.frame(main))
        row.columnconfigure(0, weight=1, uniform="review")
        row.columnconfigure(1, weight=2, uniform="review")
        stars = ui.Field(row, "Stars", choices=["5 stars", "4 stars", "3 stars", "2 stars", "1 star"])
        stars.grid(row=0, column=0, sticky="ew", padx=px((0, 12)))
        comment = ui.Field(row, "Your comment")
        comment.grid(row=0, column=1, sticky="ew")
        ui.put(ui.Button(main, "Post review", lambda: self.run(
            reviews.rate, self.store, b, self.user, int(stars.get()[0]), comment.get(),
            then=(self.book, b), ok="Thanks for your review!"), "line"), fill="none", anchor="w")

    def chat(self):
        gui_chat.chat_screen(self)

    def login(self):
        gui_biometric.login_screen(self)

    def register(self):
        gui_biometric.register_screen(self)

    def admin_setup(self, admin):
        gui_biometric.register_screen(self, admin)

    def log_in(self, u):
        if u["status"] != "active":
            return messagebox.showerror("Novelty", "This account is suspended. Ask the administrator to reopen it.")
        self.user = u
        self.show(self.home)

    def login_list(self, users):
        """For the administrator, who may have a customer account too."""
        self.heading("Log in", "Which of your accounts?")
        main, side = ui.columns(self.body)
        by_label = {f'{u["name"]} ({"VIP" if u["role"] == "VC" else ROLE_NAMES[u["role"]].lower()})': u for u in users}
        pick = ui.put(ui.Field(main, "Account", choices=list(by_label)))

        def go(*_):
            self.log_in(by_label[pick.get()])

        ui.put(ui.Button(main, "Log in", go), fill="none", anchor="w")
        self.bind("<Return>", go)
        box = ui.panel(side)
        ui.put(ui.h2(box, "Not you?"))
        ui.put(ui.text(box, "Look at the camera again.", color=ui.SOFT))
        ui.put(ui.Button(box, "Log in with face", lambda: self.show(self.login), "line"))

    def logout(self):
        self.user = None
        self.show(self.home)

    def account(self):
        u = self.user
        kind = "VIP customer" if u["role"] == "VC" else "Registered customer"
        self.heading("My account", f'{u["name"]} · {kind} · {u["warnings"]} warning{"" if u["warnings"] == 1 else "s"}')
        main, side = ui.columns(self.body)
        ui.put(ui.h2(main, "History"))
        titles = {b["book_id"]: b["title"] for b in self.store.books}
        rows = []
        for t in reversed(self.store.transactions(u["user_id"])):
            when = datetime.fromisoformat(t["timestamp"])
            rows.append([f"{when:%b} {when.day}", t["type"].capitalize(), titles.get(t["book_id"], ""),
                         f'${float(t["amount"]):.2f}'])
        if rows:
            ui.put(ui.table(main, ["When", "Type", "Book", "Amount"], rows), 20)
        else:
            ui.put(ui.text(main, "No transactions yet.", color=ui.SOFT))

        box = ui.panel(side)
        ui.put(ui.text(box, "Balance"))
        ui.put(ui.text(box, f'${u["balance"]:.2f}', 46, "Big"), 8)
        amount = ui.put(ui.Field(box, "Amount to deposit", "$"), 10)
        ui.put(ui.Button(box, "Deposit", lambda: self.run(
            accounts.deposit, self.store, u, _num(amount.get().strip().lstrip("$"), float), then=(self.account,),
            ok="Deposit saved.")))
        count, spent = accounts.vip_progress(self.store, u)
        need = accounts.VIP_MIN_PURCHASES + 1
        if u["role"] == "RC":
            ui.put(ui.h2(box, f"{min(count, need)} of {need} books to VIP"))
            meter(box, max(count / need, spent / accounts.VIP_MIN_SPENT))
            ui.put(ui.text(box, f"VIPs get 10% off every book. Spending over ${accounts.VIP_MIN_SPENT:.0f} works too: "
                                f"${spent:.2f} so far.", color=ui.SOFT))
        else:
            ui.put(ui.h2(box, "You're a VIP"))
            ui.put(ui.text(box, "You get 10% off every book, and personal book picks in the chat.", color=ui.SOFT))

    def admin(self):
        self.heading("Administration")
        main, side = ui.columns(self.body)
        tabs = ui.put(ui.frame(main))
        pages = (("Add book", self.admin_books), ("Taboo words", self.admin_taboo),
                 ("Accounts", self.admin_accounts), ("Order lists", self.admin_orders))
        for i, (words, _) in enumerate(pages):
            tab = ui.frame(tabs)
            tab.pack(side="left", padx=px((0, 22)))

            def pick(i=i):
                self.admin_tab = i
                self.show(self.admin)

            ui.link(tab, words, pick, "Bold", underline=False).pack(pady=px((8, 11)))
            tk.Frame(tab, height=px(4), bg=ui.INK if i == self.admin_tab else ui.BG).pack(fill="x")
        pages[self.admin_tab][1](main, ui.panel(side))

    def admin_books(self, main, side):
        f = {}

        def field(caption, hint=""):
            def make(parent):
                f[caption] = ui.Field(parent, caption, hint)
                return f[caption]
            return make

        ui.put(ui.spread(main, [field("Title"), field("Author"), field("Category"), field("Price", "$"), field("Stock")]), 18)
        cover = gui_search.cover_picker(side)

        def add():
            path = cover.get()
            if path:
                search.check_cover(path)  # reject a bad image before the book is created
            book = catalog.add_book(self.store, f["Title"].get(), f["Author"].get(), f["Category"].get(),
                                    _num(f["Price"].get().strip().lstrip("$"), float), _num(f["Stock"].get(), int))
            if path:
                search.attach_cover(self.store, DATA_DIR, book, path)

        ui.put(ui.Button(main, "Add book", lambda: self.run(
            add, then=(self.admin,), ok="Book added to the catalog.")), 20, fill="none", anchor="w")

    def admin_taboo(self, main, side):
        def remove(word):
            return lambda p: ui.link(p, "Remove", lambda: self.run(
                reviews.remove_taboo, self.store, word, then=(self.admin,)), "Bold")

        ui.put(ui.table(main, ["Word", ""], [[w, remove(w)] for w in sorted(self.store.taboo())]), 18)
        word = ui.put(ui.Field(side, "New taboo word"))
        ui.put(ui.Button(side, "Add word", lambda: self.run(
            reviews.add_taboo, self.store, word.get(), then=(self.admin,))))
        ui.put(ui.text(side, "A review with more than 3 of these words is blocked. Fewer are starred out.", color=ui.SOFT))

    def admin_accounts(self, main, side):
        ui.put(ui.table(main, ["Name", "Type", "Balance", "Status", "Warnings"], [
            [u["name"], ROLE_NAMES[u["role"]], f'${u["balance"]:.2f}', u["status"].capitalize(), str(u["warnings"])]
            for u in self.store.users]), 18)
        closed = {u["name"]: u for u in self.store.users if u["status"] != "active"}
        ui.put(ui.h2(side, "Reopen an account"))
        pick = ui.put(ui.Field(side, "Account", choices=list(closed) or ["No suspended accounts"]))
        amount = ui.put(ui.Field(side, "Deposit (optional)", "$"))
        reopen = ui.put(ui.Button(side, "Reopen account", lambda: self.run(
            accounts.reopen, self.store, closed[pick.get()], _num(amount.get().strip().lstrip("$") or "0", float),
            then=(self.admin,), ok=f"{pick.get()} can log in again.")))
        reopen.enable(bool(closed))
        ui.put(ui.text(side, "The balance must be above $0.", color=ui.SOFT))

    def admin_orders(self, main, side):
        to_order, no_order = catalog.order_lists(self.store)
        ui.put(ui.h2(main, "To order"), 18)
        ui.put(ui.text(main, "Books rated above 4, with more than 3 reviews", color=ui.SOFT), 20)
        ui.put(ui.h2(side, "Do not reorder"))
        ui.put(ui.text(side, "Books rated below 2, with more than 3 reviews", color=ui.SOFT))
        for parent, books in ((main, to_order), (side, no_order)):
            rows = [[b["title"], *map(str, reviews.weighted_avg(self.store, b["book_id"]))] for b in books]
            if rows:
                ui.put(ui.table(parent, ["Book", "Rating", "Reviews"], rows), 20)
            else:
                ui.put(ui.text(parent, "Nothing here yet."))


def meter(parent, part):
    bar = ui.put(tk.Canvas(parent, width=1, height=px(12), bg=parent["bg"], highlightthickness=0))

    def paint(event):
        ui.rounded(bar, event.width, px(12), px(6), ui.WHITE, ui.INK, px(1), parent["bg"])
        bar.delete("done")
        end = px(6) + (event.width - px(12)) * min(part, 1)
        if part > 0:
            bar.create_line(px(6), px(6), end, px(6), width=px(9), fill=ui.BLUE, capstyle="round", tags="done")

    bar.bind("<Configure>", paint)


if __name__ == "__main__":
    App(Store(DATA_DIR)).mainloop()
