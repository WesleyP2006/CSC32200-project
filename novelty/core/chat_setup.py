"""Gets the chatbot working for someone who has never used Ollama: checks the computer, then downloads the models."""
import ctypes
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from ..errors import NoveltyError, Unavailable
from . import llm

DOWNLOAD_PAGE = "https://ollama.com/download"
MODEL_GB = {"llama3.2": 2.0, "nomic-embed-text": 0.3}
OTHER_MODEL_GB = 5.0                                  # a model chosen with NOVELTY_CHAT_MODEL: a guess
APP_GB = 6.0 if sys.platform == "win32" else 1.0      # Ollama itself: the download plus the installed files
SPARE_GB = 3.0                                        # never fill the disk completely
MIN_MEMORY_GB = 7.5                                   # "8 GB" laptops often report a little less
INSTALL_WAIT = 30 * 60                                # seconds to wait for the person to install Ollama


def missing_models():
    """The models still to download, or None when Ollama is not running."""
    try:
        with urllib.request.urlopen(llm.host() + "/api/tags", timeout=3) as r:
            have = {m["name"] for m in json.loads(r.read())["models"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return [m for m in dict.fromkeys((llm.CHAT_MODEL, llm.EMBED_MODEL)) if not have & {m, m + ":latest"}]


def ollama_app():
    """Where Ollama is installed, or ""."""
    if sys.platform == "darwin":
        places = ["/Applications/Ollama.app", os.path.expanduser("~/Applications/Ollama.app")]
    elif sys.platform == "win32":
        places = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama app.exe")]
    else:
        places = []
    return next((p for p in places if os.path.exists(p)), "")


def memory_gb():
    try:
        if sys.platform == "win32":
            kb = ctypes.c_ulonglong()
            ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb))
            return kb.value / 1024 ** 2 or None
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return None  # unknown: do not warn


def system_too_old():
    if sys.platform == "darwin":
        return int(platform.mac_ver()[0].split(".")[0]) < 14
    return sys.platform == "win32" and sys.getwindowsversion().build < 19045  # Windows 10 22H2


def status():
    """What chat still needs on this computer. "problem" means it cannot be set up; "warning" means it can."""
    missing = missing_models()
    installed = missing is not None or bool(ollama_app())
    to_get = [llm.CHAT_MODEL, llm.EMBED_MODEL] if missing is None else missing
    models_gb = sum(MODEL_GB.get(m, OTHER_MODEL_GB) for m in to_get)
    need = models_gb + (0 if installed else APP_GB) + SPARE_GB
    free = shutil.disk_usage(os.path.expanduser("~")).free / 1e9
    memory = memory_gb()
    problem = warning = ""
    if system_too_old():
        problem = "Chat needs macOS 14 or newer, or Windows 10 version 22H2 or newer."
    elif to_get and free < need:
        problem = f"Chat needs about {need:.0f} GB of free space. This computer has {free:.0f} GB."
    elif memory and memory < MIN_MEMORY_GB:
        warning = f"This computer has {memory:.0f} GB of memory, so chat may be slow. 8 GB or more is better."
    return {"ready": missing == [], "running": missing is not None, "installed": installed,
            "models_gb": models_gb, "problem": problem, "warning": warning}


def run(report):
    """Do the whole setup. Calls report(text, fraction or None) as it goes. Slow: use a worker thread."""
    s = status()
    if s["problem"]:
        raise NoveltyError(s["problem"])
    if not s["running"]:
        if s["installed"]:
            report("Starting Ollama…", None)
            _start_ollama()
        else:
            webbrowser.open(DOWNLOAD_PAGE)
            report("Install Ollama from the page that just opened, then open it. Novelty will carry on by itself.", None)
        give_up = time.monotonic() + INSTALL_WAIT
        while missing_models() is None:
            if time.monotonic() > give_up:
                raise Unavailable("Ollama is not running yet. Install and open it, then press Set up chat again.")
            time.sleep(2)
    for model in missing_models() or []:
        _pull(model, report)
    if missing_models() != []:
        raise Unavailable("Chat is not ready yet. Check that Ollama is open, then press Set up chat again.")


def _start_ollama():
    try:
        if sys.platform == "win32":
            os.startfile(ollama_app())
        else:
            subprocess.run(["open", ollama_app()], check=True)
    except (OSError, subprocess.CalledProcessError):
        raise Unavailable("Could not open Ollama. Open it yourself, then press Set up chat again.") from None


def _pull(model, report):
    report(f"Downloading {model}…", 0)
    req = urllib.request.Request(llm.host() + "/api/pull", data=json.dumps({"model": model}).encode(),
                                 headers={"Content-Type": "application/json"})
    total, done = {}, {}  # bytes, per file of the model
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            for line in r:  # one JSON object per line
                step = json.loads(line)
                if step.get("error"):
                    raise Unavailable(f'Could not download {model}: {step["error"]}')
                if step.get("total"):
                    total[step["digest"]], done[step["digest"]] = step["total"], step.get("completed", 0)
                    have, size = sum(done.values()), sum(total.values())
                    report(f"Downloading {model}: {have / 1e9:.1f} of {size / 1e9:.1f} GB", have / size)
    except (OSError, ValueError, KeyError):
        raise Unavailable("The download stopped. Check your internet, then press Set up chat to continue it.") from None
