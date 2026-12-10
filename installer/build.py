"""Build the installer for the computer this runs on: dist/Novelty.dmg (Mac) or dist/NoveltySetup.exe (Windows).

    pip install pyinstaller numpy pillow opencv-python      (Mac also needs: dmgbuild)
    python installer/build.py          (Windows also needs Inno Setup 6)
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"


def run(*cmd, **kw):
    subprocess.run(cmd, check=True, cwd=ROOT, **kw)


def make_dmg():
    """The window people see: a picture (background.svg, saved as PNG) with the two icons placed on top of it."""
    import dmgbuild
    dmgbuild.build_dmg(os.path.join(ROOT, "dist", "Novelty.dmg"), "Novelty", settings={
        "files": [os.path.join(ROOT, "dist", "Novelty.app")],
        "symlinks": {"Applications": "/Applications"},
        "background": os.path.join(ROOT, "installer", "background.png"),  # background@2x.png is used on Retina screens
        "window_rect": ((200, 120), (640, 520 + 28)),  # 28: the title bar
        "icon_locations": {"Novelty.app": (166, 194), "Applications": (474, 194)},
        "icon_size": 124,
        "text_size": 14,
    })


def main():
    if not (MAC or WINDOWS):
        sys.exit("Installers can only be built on a Mac or Windows.")
    for folder in ("build", "dist"):
        shutil.rmtree(os.path.join(ROOT, folder), ignore_errors=True)
    os.mkdir(os.path.join(ROOT, "build"))

    # The committed data only, so your own test accounts and saved faces are never shipped.
    run("git", "archive", "-o", "build/data.zip", "HEAD", "data")
    shutil.unpack_archive(os.path.join(ROOT, "build", "data.zip"), os.path.join(ROOT, "build"))
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", os.path.join("installer", "novelty.spec"))

    app = "dist/Novelty.app/Contents/MacOS/Novelty" if MAC else "dist/Novelty/Novelty.exe"
    with tempfile.TemporaryDirectory() as home:  # a pretend new user
        run(os.path.join(ROOT, app), "--selftest", timeout=180, env={**os.environ, "HOME": home, "LOCALAPPDATA": home})

    if MAC:
        make_dmg()
    else:
        iscc = os.path.join(os.environ["ProgramFiles(x86)"], "Inno Setup 6", "ISCC.exe")
        run(iscc, os.path.join("installer", "novelty.iss"))


if __name__ == "__main__":
    main()
