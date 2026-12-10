"""Where the data files live."""
import os
import shutil
import sys


def data_dir():
    """The repo's data folder, or for the installed app a per-user copy (an installed app must not change itself)."""
    bundled = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data"))
    if not getattr(sys, "frozen", False):  # PyInstaller sets sys.frozen
        return bundled
    base = os.environ["LOCALAPPDATA"] if sys.platform == "win32" else os.path.expanduser("~/Library/Application Support")
    target = os.path.join(base, "Novelty")
    if not os.path.isdir(target):
        shutil.rmtree(target + ".tmp", ignore_errors=True)
        shutil.copytree(bundled, target + ".tmp")
        os.replace(target + ".tmp", target)  # a first run that is cut short never leaves half the files
    return target


DATA_DIR = data_dir()
