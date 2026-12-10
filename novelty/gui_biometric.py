"""Tkinter screens for face login and face registration.

gui.py calls login_screen(app) and register_screen(app).
"""
import tkinter as tk
from tkinter import messagebox

from . import ui
from .core import accounts, auth
from .errors import NoveltyError
from .paths import DATA_DIR

SNAPSHOTS = 5
SNAPSHOT_GAP_MS = 300


DARK = "#16222e"


class CameraPanel(tk.Canvas):
    """Live webcam picture with a face outline. .frame holds the latest RGB frame (numpy array) or None.
    Without a camera it says why, and .cap is None."""

    def __init__(self, parent):
        super().__init__(parent, height=380, width=1, bg=DARK, highlightthickness=0)
        self.frame = self.cap = self._photo = self._job = self._size = None
        self.problem = ""
        self.bind("<Configure>", lambda e: self._draw(e.width, e.height))
        self.bind("<Destroy>", lambda e: self.stop())
        try:
            import cv2
            from PIL import Image, ImageOps, ImageTk
        except ImportError:
            self.problem = "Camera support is not installed (see requirements.txt)"
            return
        self._cv2, self._Image, self._ImageOps, self._ImageTk = cv2, Image, ImageOps, ImageTk
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            self.stop()
            self.problem = "Could not open the camera. Check that no other app is using it."
            return
        self._tick()

    def _draw(self, w, h):
        self._size = (w, h)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", tags="video")
        if self.problem:
            self.create_text(w / 2, h / 2, text=self.problem, width=w - 80, justify="center", font=ui.font(), fill=ui.WHITE)
        else:
            x, y = w / 2 - 95, (h - 269) / 2
            for points in ((4, 50, 4, 4, 50, 4), (140, 4, 186, 4, 186, 50), (186, 180, 186, 226, 140, 226),
                           (50, 226, 4, 226, 4, 180)):
                self.create_line(*(p + (y if i % 2 else x) for i, p in enumerate(points)), fill=ui.WHITE, width=4,
                                 capstyle="round", joinstyle="miter")
            self.create_oval(x + 43, y + 44, x + 147, y + 180, outline=ui.WHITE, width=4)
            self.create_text(w / 2, y + 257, text="Keep your face in the oval", font=ui.font(), fill=ui.WHITE)
        for pic, (cx, cy) in zip(ui.corner_covers(16, self.master["bg"]), ((0, 0), (w - 16, 0), (0, h - 16), (w - 16, h - 16))):
            self.create_image(cx, cy, image=pic, anchor="nw")

    def _tick(self):
        if self.cap is None:
            return
        ok, bgr = self.cap.read()
        if ok:
            self.frame = self._cv2.cvtColor(bgr, self._cv2.COLOR_BGR2RGB)
            if self._size:
                img = self._ImageOps.fit(self._Image.fromarray(self.frame), self._size)
                self._photo = self._ImageTk.PhotoImage(img)
                self.itemconfigure("video", image=self._photo)
        self._job = self.after(40, self._tick)

    def stop(self):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        if self.cap is not None:
            self.cap.release()
            self.cap = None


def _snapshots(app, cam, then):
    """Take SNAPSHOTS frames spaced apart, then call then(frames)."""
    frames = []

    def snap():
        if cam.cap is None:  # screen was left while capturing
            return
        if cam.frame is not None:
            frames.append(cam.frame.copy())
        if len(frames) < SNAPSHOTS:
            app.after(SNAPSHOT_GAP_MS, snap)
        else:
            then(frames)

    snap()


# ---- screens ----
def login_screen(app):
    app.heading("Log in", "Look at the camera")
    main, side = ui.columns(app.body)
    cam = ui.put(CameraPanel(main))

    def go(*_):
        if cam.frame is None:
            return messagebox.showerror("Novelty", cam.problem or "The camera is not ready yet.")
        try:
            users = auth.identify(app.store, DATA_DIR, cam.frame)
        except NoveltyError as e:
            return messagebox.showerror("Novelty", str(e))
        if not users:
            return messagebox.showerror("Novelty", "Face not recognised.")
        if len(users) > 1:
            return app.show(app.login_list, users)
        app.log_in(users[0])

    box = ui.panel(side)
    ui.put(ui.Button(box, "Log in with face", go))
    for admin in app.store.users:  # a new store's administrator has no face yet
        if admin["role"] == "SU" and not auth.has_face(DATA_DIR, admin):
            ui.put(ui.Button(box, "Set up administrator", lambda a=admin: app.show(app.admin_setup, a), "line"))
    row = ui.put(ui.frame(box))
    ui.text(row, "New here? ", color=ui.SOFT, wrap=False).pack(side="left")
    ui.link(row, "Create an account", lambda: app.show(app.register)).pack(side="left")
    app.bind("<Return>", go)


def register_screen(app, admin=None):
    if admin:
        app.heading("Set up administrator", "The store's administrator logs in with this face from now on")
    else:
        app.heading("Create an account", "Your face is your password")
    main, side = ui.columns(app.body)
    cam = ui.put(CameraPanel(main))
    box = ui.panel(side)
    button = "Save face" if admin else "Register"
    name = None if admin else ui.put(ui.Field(box, "Your name", "First name"))
    ui.put(ui.text(box, f"Look at the camera, then press {button}. Your face data stays on this computer.", color=ui.SOFT))
    busy = {"on": False}

    def finish(frames):
        try:
            encodings = auth.encode_frames(frames)           # check the face BEFORE creating the account
            user = admin or accounts.register(app.store, name.get())
            auth.save_enrollment(app.store, DATA_DIR, user, encodings)
        except NoveltyError as e:
            busy["on"] = False
            return messagebox.showerror("Novelty", str(e))
        messagebox.showinfo("Novelty", ("Administrator set up!" if admin else "Account created!") +
                            " You can now log in with your face.")
        app.show(app.login)

    def go():
        if busy["on"]:
            return
        if not admin and not name.get().strip():
            return messagebox.showerror("Novelty", "Name is required")
        if cam.cap is None:
            return messagebox.showerror("Novelty", cam.problem)
        busy["on"] = True
        _snapshots(app, cam, finish)

    ui.put(ui.Button(box, button, go))
