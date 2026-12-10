"""Tkinter screens for face login and face registration.

gui.py calls login_screen(app) and register_screen(app).
"""
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageOps, ImageTk

from . import ui
from .core import accounts, auth
from .errors import NoveltyError
from .paths import DATA_DIR
from .ui import px

SNAPSHOTS = 5
SNAPSHOT_GAP_MS = 300
NO_PICTURE_SECONDS = 5  # a camera that another app is using opens, but never gives a picture

_camera = threading.Lock()


DARK = "#16222e"


class CameraPanel(tk.Canvas):
    """Live webcam picture with a face outline. .frame holds the latest RGB frame (numpy array) or None.
    If the camera cannot be used, .problem says why."""

    def __init__(self, parent):
        super().__init__(parent, height=px(380), width=1, bg=DARK, highlightthickness=0)
        self.frame = self._photo = self._shown = self._job = self._size = None
        self.problem = ""
        self._open = True
        self.bind("<Configure>", lambda e: self._draw(e.width, e.height))
        self.bind("<Destroy>", lambda e: self.stop())
        cap = None
        if sys.platform == "darwin":  # a Mac only asks for permission to use the camera on the main thread
            cap = self._start()
        threading.Thread(target=self._watch, args=(cap,), daemon=True).start()
        self._tick()

    def _start(self):
        try:
            import cv2
            return cv2.VideoCapture(0)
        except ImportError:
            return None

    def _watch(self, cap):
        with _camera:
            if cap is None and self._open:
                cap = self._start()
            if cap is None:
                if self._open:
                    self.problem = "Camera support is not installed (see requirements.txt)"
                return
            import cv2
            working = time.monotonic()
            while self._open and not self.problem:
                ok, bgr = cap.read() if cap.isOpened() else (False, None)
                if ok:
                    self.frame = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    working = time.monotonic()
                elif not cap.isOpened() or time.monotonic() - working > NO_PICTURE_SECONDS:
                    self.problem = "Could not use the camera. Close any other app that is using it, then open this screen again."
                    self.frame = None
                time.sleep(0.03)
            cap.release()

    def _draw(self, w, h):
        self._size = (w, h)
        self.delete("all")
        self.create_image(0, 0, anchor="nw", tags="video")
        if self.problem:
            self.create_text(w / 2, h / 2, text=self.problem, width=w - px(80), justify="center", font=ui.font(), fill=ui.WHITE)
        else:
            x, y = w / 2 - px(95), (h - px(269)) / 2
            for points in ((4, 50, 4, 4, 50, 4), (140, 4, 186, 4, 186, 50), (186, 180, 186, 226, 140, 226),
                           (50, 226, 4, 226, 4, 180)):
                self.create_line(*(p + (y if i % 2 else x) for i, p in enumerate(px(points))), fill=ui.WHITE, width=px(4),
                                 capstyle="round", joinstyle="miter")
            self.create_oval(x + px(43), y + px(44), x + px(147), y + px(180), outline=ui.WHITE, width=px(4))
            self.create_text(w / 2, y + px(257), text="Keep your face in the oval", font=ui.font(), fill=ui.WHITE)
        r = px(16)
        for pic, (cx, cy) in zip(ui.corner_covers(r, self.master["bg"]), ((0, 0), (w - r, 0), (0, h - r), (w - r, h - r))):
            self.create_image(cx, cy, image=pic, anchor="nw")

    def _tick(self):
        if self.problem:
            return self._size and self._draw(*self._size)
        if self.frame is not self._shown and self._size:
            self._shown = self.frame
            img = ImageOps.fit(Image.fromarray(self._shown), self._size)
            self._photo = ImageTk.PhotoImage(img)
            self.itemconfigure("video", image=self._photo)
        self._job = self.after(40, self._tick)

    def stop(self):
        self._open = False
        self._photo = None
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None


def _snapshots(app, cam, then, failed):
    """Take SNAPSHOTS frames spaced apart, then call then(frames), or failed() if the camera stops working."""
    frames = []

    def snap():
        if not cam.winfo_exists():
            return
        if cam.problem:
            return failed()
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
            if not admin:
                auth.check_new_face(app.store, DATA_DIR, encodings)
            user = admin or accounts.register(app.store, name.get())
            auth.save_enrollment(app.store, DATA_DIR, user, encodings)
        except NoveltyError as e:
            busy["on"] = False
            return messagebox.showerror("Novelty", str(e))
        messagebox.showinfo("Novelty", ("Administrator set up!" if admin else "Account created!") +
                            " You can now log in with your face.")
        app.show(app.login)

    def failed():
        busy["on"] = False
        messagebox.showerror("Novelty", cam.problem)

    def go():
        if busy["on"]:
            return
        if not admin and not name.get().strip():
            return messagebox.showerror("Novelty", "Name is required")
        busy["on"] = True
        _snapshots(app, cam, finish, failed)

    ui.put(ui.Button(box, button, go))
