"""Tkinter screens for face login and face registration.

gui.py calls login_screen(app) and register_screen(app).
"""
import os
import tkinter as tk
from tkinter import messagebox, ttk

from .core import accounts, auth
from .errors import NoveltyError

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")  # same folder gui.py uses
SNAPSHOTS = 5
SNAPSHOT_GAP_MS = 300


class CameraPanel(ttk.Frame):
    """Live webcam preview. .frame always holds the latest RGB frame (numpy array) or None."""

    def __init__(self, parent, width=480, height=360):
        super().__init__(parent)
        try:
            import cv2
            from PIL import Image, ImageTk
        except ImportError as e:
            raise NoveltyError("Camera support is not installed (see requirements-part3.txt)") from e
        self._cv2, self._Image, self._ImageTk = cv2, Image, ImageTk
        self._size = (width, height)
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            self.cap.release()
            raise NoveltyError("Could not open the camera. Check that no other app is using it.")
        self.frame = None
        self._photo = None
        self._job = None
        self.label = ttk.Label(self)
        self.label.pack()
        self.bind("<Destroy>", lambda e: self.stop() if e.widget is self else None)
        self._tick()

    def _tick(self):
        if self.cap is None:
            return
        ok, bgr = self.cap.read()
        if ok:
            self.frame = self._cv2.cvtColor(bgr, self._cv2.COLOR_BGR2RGB)
            img = self._Image.fromarray(self.frame)
            img.thumbnail(self._size)
            self._photo = self._ImageTk.PhotoImage(img)
            self.label.configure(image=self._photo)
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


def _camera(app, parent):
    """Make a camera panel, or show why not and return None."""
    try:
        cam = CameraPanel(parent)
    except NoveltyError as e:
        ttk.Label(parent, text=str(e), foreground="firebrick").pack(anchor="w", pady=6)
        return None
    cam.pack(anchor="w", pady=6)
    return cam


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
    app.heading("Log in", "Look at the camera, then press the button")
    cam = _camera(app, app.body)
    if cam:
        def go(*_):
            if cam.frame is None:
                return messagebox.showerror("Novelty", "The camera is not ready yet.")
            try:
                user = auth.identify(app.store, DATA_DIR, cam.frame)
            except NoveltyError as e:
                return messagebox.showerror("Novelty", str(e))
            if user is None:
                return messagebox.showerror("Novelty", "Face not recognised.")
            if user["status"] != "active":
                return messagebox.showerror(
                    "Novelty", "This account is suspended. Ask the administrator to reopen it.")
            app.user = user
            app.show(app.home)

        ttk.Button(app.body, text="Log in with face", command=go).pack(anchor="w")
        app.bind("<Return>", go)
    ttk.Button(app.body, text="Use the account list instead", command=lambda: app.show(app.login_list)
               ).pack(anchor="w", pady=(10, 0))


def register_screen(app):
    app.heading("Create an account", "Type your name, face the camera, and press Register")
    f = app.form(app.body, [("Your name", "")])
    cam = _camera(app, app.body)
    if not cam:
        return
    busy = {"on": False}

    def finish(frames):
        try:
            encodings = auth.encode_frames(frames)           # check the face BEFORE creating the account
            user = accounts.register(app.store, f["Your name"].get())
            auth.save_enrollment(app.store, DATA_DIR, user, encodings)
        except NoveltyError as e:
            busy["on"] = False
            return messagebox.showerror("Novelty", str(e))
        messagebox.showinfo("Novelty", "Account created! You can now log in with your face.")
        app.show(app.login)

    def go():
        if busy["on"]:
            return
        if not f["Your name"].get().strip():
            return messagebox.showerror("Novelty", "Name is required")
        busy["on"] = True
        _snapshots(app, cam, finish)

    ttk.Button(app.body, text="Register", command=go).pack(anchor="w")
