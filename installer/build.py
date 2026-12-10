"""Build the installer for the computer this runs on: dist/Novelty.dmg (Mac) or dist/NoveltySetup.exe (Windows).

    pip install pyinstaller numpy pillow opencv-python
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
        run("ditto", "dist/Novelty.app", "build/dmg/Novelty.app")
        os.symlink("/Applications", os.path.join(ROOT, "build", "dmg", "Applications"))
        run("hdiutil", "create", "-volname", "Novelty", "-srcfolder", "build/dmg", "-ov", "dist/Novelty.dmg")
    else:
        iscc = os.path.join(os.environ["ProgramFiles(x86)"], "Inno Setup 6", "ISCC.exe")
        run(iscc, os.path.join("installer", "novelty.iss"))


if __name__ == "__main__":
    main()
