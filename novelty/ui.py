"""The app's look: colors, fonts, and the rounded pieces every screen is built from."""
import ctypes
import glob
import os
import sys
import tempfile
import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont

try:
    from PIL import Image, ImageDraw, ImageOps, ImageTk
except ImportError:
    sys.exit("Novelty needs: pip install -r requirements.txt")

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
BLUE, HOVER, INK, SOFT, BG, WHITE = "#1747E0", "#3a63e5", "#0f1c47", "#48557f", "#f4f7ff", "#ffffff"
EDGE, LINE, PALE, HINT, RED, OFF = "#d3ddf8", "#d0dbf7", "#E8EFFF", "#757575", "#b3261e", "#9db3f0"
HAND = "pointinghand" if sys.platform == "darwin" else "hand2"


scale = 1.0


def px(size):
    """A size in the design, or a pair of them, in real pixels."""
    if isinstance(size, tuple):
        return tuple(px(n) for n in size)
    return round(size * scale)


def fit_screen():
    """On Windows, draw at the screen's full sharpness instead of being stretched."""
    global scale
    if sys.platform == "win32":
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        scale = ctypes.windll.user32.GetDpiForSystem() / 96


def load_fonts():
    """Let this app use the bundled fonts, without installing them. Call before opening the window."""
    files = glob.glob(os.path.join(ASSETS, "*.ttf"))
    if sys.platform == "win32":
        for f in files:
            ctypes.windll.gdi32.AddFontResourceExW(f, 0x10, 0)
    elif sys.platform == "darwin":
        frameworks = "/System/Library/Frameworks/%s.framework/%s"
        cf = ctypes.CDLL(frameworks % ("CoreFoundation", "CoreFoundation"))
        ct = ctypes.CDLL(frameworks % ("CoreText", "CoreText"))
        cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
        cf.CFURLCreateFromFileSystemRepresentation.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
        ct.CTFontManagerRegisterFontsForURL.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        for f in files:
            path = os.fsencode(f)
            url = cf.CFURLCreateFromFileSystemRepresentation(None, path, len(path), False)
            ct.CTFontManagerRegisterFontsForURL(url, 1, None)


def font(size=17, weight="Regular"):
    """weight: Regular, Semi, Bold, Heavy, or Title and Big for headlines and large numbers."""
    return f"Novelty {weight}", -px(size)


_temp = tempfile.TemporaryDirectory()
_count = 0


def picture(img, w, h):
    """A Tk picture w x h. img should be twice that size, so it is sharp on a Mac's Retina screen."""
    global _count
    if sys.platform == "darwin":
        _count += 1
        path = os.path.join(_temp.name, f"{_count}.png")
        img.save(path)
        try:
            return tk.Image("nsimage", cnf={"source": path, "as": "file", "width": w, "height": h})
        except tk.TclError:
            pass  # an older Tk
    return ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS))


@lru_cache(maxsize=None)
def asset(name, w, h):
    w, h = px(w), px(h)
    with Image.open(os.path.join(ASSETS, name)) as img:
        return picture(img.convert("RGBA").resize((w * 2, h * 2), Image.Resampling.LANCZOS), w, h)


@lru_cache(maxsize=200)
def _photo(path, _changed, w, h, radius, outside):
    with Image.open(path) as img:
        img = img.convert("RGB")
        h = h or round(w * img.height / img.width)
        img = ImageOps.fit(img, (w * 2, h * 2), Image.Resampling.LANCZOS)
    mask = Image.new("L", (w * 8, h * 8))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 8 - 1, h * 8 - 1), radius * 8, fill=255)
    page = Image.new("RGB", img.size, outside)
    page.paste(img, mask=mask.resize(img.size, Image.Resampling.LANCZOS))
    return picture(page, w, h)


def photo(path, w, h=None, radius=5, outside=WHITE):
    """A picture file with rounded corners, cropped to fit, or None if it cannot be read."""
    try:
        return _photo(path, os.path.getmtime(path), px(w), h and px(h), px(radius), outside)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


@lru_cache(maxsize=None)
def _corners(r, fill, edge, width, outside):
    s = r * 8
    img = Image.new("RGB", (s, s), outside)
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, 2 * s, 2 * s), edge or fill)
    if edge:
        i = width * 8
        d.ellipse((i, i, 2 * s - i, 2 * s - i), fill)
    img = img.resize((r * 2, r * 2), Image.Resampling.LANCZOS)
    return _four(img, r)


@lru_cache(maxsize=None)
def corner_covers(r, outside):
    shape = Image.new("L", (r * 8, r * 8), 255)
    ImageDraw.Draw(shape).ellipse((0, 0, 16 * r, 16 * r), 0)
    img = Image.new("RGBA", (r * 2, r * 2), outside)
    img.putalpha(shape.resize(img.size, Image.Resampling.LANCZOS))
    return _four(img, r)


def _four(img, r):
    flip, mirror = Image.Transpose.FLIP_TOP_BOTTOM, Image.Transpose.FLIP_LEFT_RIGHT
    return [picture(i, r, r) for i in (img, img.transpose(mirror), img.transpose(flip), img.transpose(flip).transpose(mirror))]


def rounded(canvas, w, h, r, fill, edge=None, width=1, outside=BG):
    canvas.delete("shape")
    if w < 2 * r or h < 2 * r:
        return
    for box in ((r, 0, w - r, h), (0, r, w, h - r)):
        canvas.create_rectangle(*box, fill=fill, width=0, tags="shape")
    if edge:
        for box in ((r, 0, w - r, width), (r, h - width, w - r, h), (0, r, width, h - r), (w - width, r, w, h - r)):
            canvas.create_rectangle(*box, fill=edge, width=0, tags="shape")
    for pic, (x, y) in zip(_corners(r, fill, edge, width, outside), ((0, 0), (w - r, 0), (0, h - r), (w - r, h - r))):
        canvas.create_image(x, y, image=pic, anchor="nw", tags="shape")
    canvas.tag_lower("shape")


def put(w, gap=14, **kw):
    first = not w.master.pack_slaves()
    w.pack(**{"fill": "x", "pady": (0 if first else px(gap), 0), **kw})
    return w


def frame(parent, height=0):
    return tk.Frame(parent, bg=parent["bg"], height=px(height))


def text(parent, words, size=17, weight="Regular", color=INK, wrap=True, **kw):
    """A label. With wrap, it must fill its parent's width (put), and long text wraps to fit."""
    label = tk.Label(parent, text=words, font=font(size, weight), fg=color, bg=parent["bg"], bd=0,
                     highlightthickness=0, justify="left", anchor="w",
                     **{"padx": 0, "pady": 0, **kw})
    if wrap:
        # width: never ask for more room, or wrapping wider would widen the parent, which wraps wider, forever
        label.configure(width=1, wraplength=px(260))
        label.bind("<Configure>", lambda e: label.configure(wraplength=max(e.width, 60)))
    return label


def rich(parent, parts):
    """Soft text that wraps, its 1st, 3rd, 5th... parts bold."""
    words = tk.Text(parent, font=font(), fg=SOFT, bg=parent["bg"], width=1, height=1, wrap="word", bd=0, padx=0, pady=0,
                    highlightthickness=0, cursor="arrow", takefocus=0)
    words.tag_configure("bold", font=font(17, "Bold"))
    for i, part in enumerate(parts):
        words.insert("end", part, "" if i % 2 else "bold")
    words.configure(state="disabled")
    words.bind("<Configure>", lambda e: words.configure(
        height=int(words.tk.call(words, "count", "-displaylines", "1.0", "end"))))
    return words


def h2(parent, words):
    return text(parent, words, 22, "Heavy")


class Box(tk.Frame):
    def __init__(self, parent, fill=WHITE, edge=EDGE, width=1, radius=18, padx=24, pady=24, height=0):
        super().__init__(parent, bg=fill, height=px(height))
        self.look = {"r": radius, "fill": fill, "edge": edge, "width": width, "outside": parent["bg"]}
        self.back = tk.Canvas(self, bg=parent["bg"], highlightthickness=0, bd=0)
        self.back.place(relwidth=1, relheight=1)
        self.back.bind("<Configure>", lambda e: self.paint())
        self.inside = tk.Frame(self, bg=fill)
        self.inside.pack(fill="both", expand=True, padx=px(padx), pady=px(pady))

    def paint(self, **look):
        self.look.update(look)
        rounded(self.back, self.back.winfo_width(), self.back.winfo_height(),
                **{**self.look, "r": px(self.look["r"]), "width": px(self.look["width"])})


def panel(parent):
    box = Box(parent)
    box.pack(fill="x")
    return box.inside


class Button(tk.Canvas):
    """kind: fill (blue), line (outlined) or nav (the menu)."""

    def __init__(self, parent, words, command, kind="fill", active=False):
        face = font(17, "Semi" if kind == "nav" else "Bold")
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, cursor=HAND, takefocus=1,
                         height=px(46 if kind == "nav" else 48), width=tkfont.Font(font=face).measure(words) + px(46))
        self.words, self.command, self.kind, self.active, self.face = words, command, kind, active, face
        self.enabled, self.over = True, False
        self.bind("<Configure>", lambda e: self.paint())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", lambda e: 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
                  and self.press())
        self.bind("<FocusIn>", lambda e: self.paint())
        self.bind("<FocusOut>", lambda e: self.paint())
        for key in ("<Return>", "<space>"):
            self.bind(key, self.press)

    def _hover(self, over):
        self.over = over
        self.paint()

    def press(self, *_):
        if self.enabled:
            self.command()
        return "break"  # Return on a button must not also submit the screen

    def enable(self, on=True):
        self.enabled = on
        self.paint()

    def paint(self):
        w, h, outside = self.winfo_width(), self.winfo_height(), self.master["bg"]
        focus = self.focus_get_safe() is self
        if self.kind == "fill":
            fill, edge, color = (BLUE if not self.over else HOVER) if self.enabled else OFF, None, WHITE
        elif self.kind == "line":
            fill, edge, color = PALE if self.over else outside, INK if self.enabled else OFF, INK if self.enabled else SOFT
        else:
            fill, edge, color = PALE if self.active or self.over else outside, None, BLUE if self.active else INK
        if focus:
            edge = INK if self.kind == "fill" else BLUE
        rounded(self, w, h, px(12), fill, edge, px(2), outside)
        self.delete("words")
        x, anchor = (px(14), "w") if self.kind == "nav" else (w / 2, "center")
        self.create_text(x, h / 2, text=self.words, font=self.face, fill=color, anchor=anchor, tags="words")

    def focus_get_safe(self):
        try:
            return self.focus_get()
        except (KeyError, tk.TclError):  # focus is in a system dialog
            return None


def link(parent, words, command, weight="Regular", underline=True):
    label = tk.Label(parent, text=words, bg=parent["bg"], fg=INK, cursor=HAND, takefocus=1, bd=0, padx=0, pady=0,
                     font=font(17, weight) + (("underline",) if underline else ()), highlightthickness=0)
    label.bind("<FocusIn>", lambda e: label.configure(fg=BLUE))
    label.bind("<FocusOut>", lambda e: label.configure(fg=INK))
    for event in ("<ButtonRelease-1>", "<Return>", "<space>"):
        label.bind(event, lambda e: (command(), "break")[1])
    return label


def _caption(parent, words):
    put(text(parent, words, 15, "Semi", wrap=False))


class Field(tk.Frame):
    """A caption over a box to type in, or over a list of choices. .var holds the value."""

    def __init__(self, parent, caption, hint="", choices=None, changed=None):
        super().__init__(parent, bg=parent["bg"])
        _caption(self, caption)
        self.choices, self.changed = choices, changed
        self.var = tk.StringVar(value=choices[0] if choices else "")
        self.box = Box(self, edge=SOFT, radius=12, padx=18 if choices else 14, pady=2, height=46)
        self.box.pack_propagate(False)
        put(self.box, 5)
        if choices:
            self._choices()
        else:
            self._entry(hint)

    def get(self):
        return self.var.get()

    def index(self):
        return self.choices.index(self.var.get())

    def _ring(self, on):
        self.box.paint(edge=BLUE if on else SOFT, width=2 if on else 1)

    def _entry(self, hint):
        self.entry = e = tk.Entry(self.box.inside, textvariable=self.var, font=font(), fg=INK, bg=WHITE, bd=0,
                                  relief="flat", highlightthickness=0, insertbackground=INK, width=1)
        e.pack(fill="both", expand=True)
        e.bind("<FocusIn>", lambda _: self._ring(True))
        e.bind("<FocusOut>", lambda _: self._ring(False))
        if hint:
            ghost = tk.Label(self.box.inside, text=hint, font=font(), fg=HINT, bg=WHITE, bd=0, padx=0, pady=0, cursor="xterm")
            ghost.bind("<Button-1>", lambda _: e.focus_set())

            def update(*_):
                if self.var.get():
                    ghost.place_forget()
                else:
                    ghost.place(x=px(2), rely=0.5, anchor="w")
            self.var.trace_add("write", update)
            update()

    def _choices(self):
        box = self.box.inside
        self.entry = shown = tk.Label(box, textvariable=self.var, font=font(), fg=INK, bg=WHITE, anchor="w", bd=0,
                                      padx=0, pady=0, width=1, takefocus=1, highlightthickness=0)
        arrow = tk.Canvas(box, width=px(12), height=px(8), bg=WHITE, highlightthickness=0)
        arrow.create_line(*px((1, 1, 6, 6, 11, 1)), fill=INK, width=px(2))
        arrow.pack(side="right", padx=px((8, 0)))
        shown.pack(side="left", fill="both", expand=True)
        menu = tk.Menu(self, tearoff=0)
        for c in self.choices:
            menu.add_radiobutton(label=c, value=c, variable=self.var, command=self.changed)

        def pop(*_):
            shown.focus_set()
            menu.tk_popup(self.box.winfo_rootx(), self.box.winfo_rooty() + self.box.winfo_height())
            return "break"
        for w in (shown, arrow, box):
            w.configure(cursor=HAND)
            w.bind("<Button-1>", pop)
        for key in ("<space>", "<Down>", "<Return>"):
            shown.bind(key, pop)
        shown.bind("<FocusIn>", lambda _: self._ring(True))
        shown.bind("<FocusOut>", lambda _: self._ring(False))


def columns(parent):
    both = frame(parent)
    both.pack(fill="both", expand=True)
    main, side = frame(both), frame(both)

    def arrange(event):
        wide = event.width >= px(832)
        both.columnconfigure(0, weight=1, minsize=event.width - px(352) if wide else 0)
        both.columnconfigure(1, weight=1 if wide else 0, minsize=px(352) if wide else 0)
        main.grid(row=0, column=0, sticky="new")
        side.grid(row=0 if wide else 1, column=1 if wide else 0, sticky="new",
                  padx=px((32 if wide else 0, 0)), pady=px((0 if wide else 32, 0)))

    both.bind("<Configure>", arrange)
    main.grid(row=0, column=0, sticky="new")
    side.grid(row=0, column=1, sticky="new", padx=px((32, 0)))
    return main, side


def spread(parent, items, n=2, gap=18):
    """Lay out items (functions that make a widget in the parent they are given) in n equal columns."""
    grid, gap = frame(parent), px(gap)
    for i, make in enumerate(items):
        c = i % n
        make(grid).grid(row=i // n, column=c, sticky="nsew", pady=(gap if i >= n else 0, 0),
                        padx=(gap * c / n, gap * (n - 1 - c) / n))
    for c in range(n):
        grid.columnconfigure(c, weight=1, uniform="spread")
    return grid


def clickable(widget, command):
    def bind(w):
        w.configure(cursor=HAND)
        w.bind("<ButtonRelease-1>", lambda e: command())
        for child in w.winfo_children():
            bind(child)
    bind(widget)
    edge = widget.look["edge"]
    widget.configure(takefocus=1)
    widget.bind("<FocusIn>", lambda e: widget.paint(edge=INK, width=2))
    widget.bind("<FocusOut>", lambda e: widget.paint(edge=edge, width=1))
    for key in ("<Return>", "<space>"):
        widget.bind(key, lambda e: (command(), "break")[1])


def table(parent, headings, rows):
    """rows: lists of words, or of functions that make a widget in the parent they are given."""
    grid = frame(parent)
    widths = [0] * len(headings)
    for r, row in enumerate([headings] + rows):
        for c, cell in enumerate(row):
            if callable(cell):
                w = cell(grid)
            else:
                w = text(grid, cell, *((14, "Bold", SOFT) if r == 0 else ()), wrap=False)
            widths[c] = max(widths[c], w.winfo_reqwidth())
            w.grid(row=r * 2, column=c, sticky="w", padx=px(10), pady=px(22 if callable(cell) else 12))
        tk.Frame(grid, bg=LINE, height=px(1)).grid(row=r * 2 + 1, column=0, columnspan=len(headings), sticky="ew")
    for c, w in enumerate(widths):
        grid.columnconfigure(c, weight=max(w, 1))
    return grid


def bubble(parent, words, mine=False, note="", error=False):
    row = frame(parent)
    if not mine:
        tk.Label(row, image=asset("face.png", 34, 40), bg=row["bg"], bd=0).pack(side="left", anchor="s", padx=px((0, 12)))
    box = Box(row, BLUE if mine else PALE, None, radius=16, padx=18, pady=12)
    box.pack(side="right" if mine else "left")
    color = WHITE if mine else RED if error else INK
    labels = [text(box.inside, words, color=color, wrap=False)]
    if note:
        labels.append(text(box.inside, note, 14, color=SOFT, wrap=False))
    for label in labels:
        label.pack(anchor="w")

    def fit(event):
        for label in labels:
            room = round(event.width * (0.82 if mine else 0.92)) - px(36) - px(0 if mine else 46)
            label.configure(wraplength=max(min(room, px(620)), 80))  # long lines are hard to read
    row.bind("<Configure>", fit)
    return row
