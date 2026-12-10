"""Chat setup. Run: python3 tests/test_chat_setup.py  (fake Ollama: downloads nothing, opens nothing)"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from novelty.core import chat_setup  # noqa: E402
from novelty.errors import NoveltyError  # noqa: E402

MODELS = ["llama3.2", "nomic-embed-text"]


class FakeOllama(BaseHTTPRequestHandler):
    have, fail = [], False

    def reply(self, *objects):
        self.send_response(200)
        self.end_headers()
        self.wfile.write("".join(json.dumps(o) + "\n" for o in objects).encode())

    def do_GET(self):
        self.reply({"models": [{"name": m + ":latest"} for m in self.have]})

    def do_POST(self):
        model = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        if FakeOllama.fail:
            return self.reply({"error": "disk full"})
        FakeOllama.have.append(model)
        self.reply({"status": "pulling manifest"}, {"digest": "a", "total": 100},
                   {"digest": "a", "total": 100, "completed": 100}, {"status": "success"})

    def log_message(self, *args):
        pass


def computer(free_gb=100, memory=16, old=False, app=""):
    """Pretend to be this kind of computer."""
    return (mock.patch.object(chat_setup.shutil, "disk_usage", return_value=SimpleNamespace(free=free_gb * 1e9)),
            mock.patch.object(chat_setup, "memory_gb", return_value=memory),
            mock.patch.object(chat_setup, "system_too_old", return_value=old),
            mock.patch.object(chat_setup, "ollama_app", return_value=app))


def status(**kw):
    a, b, c, d = computer(**kw)
    with a, b, c, d:
        return chat_setup.status()


def fails(fn):
    try:
        fn()
    except NoveltyError as e:
        return str(e)
    raise AssertionError("expected a NoveltyError")


def test_checks_the_computer():
    assert "free space" in status(free_gb=5)["problem"]
    assert "macOS 14" in status(old=True)["problem"]
    slow = status(memory=4)
    assert "slow" in slow["warning"] and not slow["problem"]
    assert status(memory=None)["warning"] == ""
    good = status()
    assert not (good["problem"] or good["warning"] or good["ready"])
    memory = chat_setup.memory_gb()  # the real one, so CI also runs the Windows call
    assert memory is None or 1 < memory < 4096


def test_setup_waits_for_install_then_downloads():
    FakeOllama.have, FakeOllama.fail, seen = [], False, []
    a, b, c, d = computer()
    installed_after = iter([None, None, MODELS, MODELS, []])
    with a, b, c, d, mock.patch.object(chat_setup, "missing_models", lambda: next(installed_after)), \
            mock.patch.object(chat_setup.time, "sleep"), mock.patch.object(chat_setup.webbrowser, "open") as page:
        chat_setup.run(lambda text, fraction: seen.append((text, fraction)))
    page.assert_called_once_with(chat_setup.DOWNLOAD_PAGE)
    assert FakeOllama.have == MODELS and seen[-1][1] == 1.0
    assert chat_setup.missing_models() == [] and status()["ready"]
    assert status(free_gb=0.1)["problem"] == ""  # nothing left to download, so no space is needed


def test_failures_are_explained():
    FakeOllama.have, FakeOllama.fail = [], True
    a, b, c, d = computer()
    with a, b, c, d:
        assert "disk full" in fails(lambda: chat_setup.run(lambda *_: None))
    a, b, c, d = computer(free_gb=1)
    with a, b, c, d:
        assert "free space" in fails(lambda: chat_setup.run(lambda *_: None))
    with mock.patch.dict(os.environ, OLLAMA_HOST="127.0.0.1:9"):  # nothing listens there
        assert chat_setup.missing_models() is None
        a, b, c, d = computer()
        with a, b, c, d, mock.patch.object(chat_setup, "INSTALL_WAIT", -1), \
                mock.patch.object(chat_setup.webbrowser, "open"):
            assert "not running" in fails(lambda: chat_setup.run(lambda *_: None))


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    os.environ["OLLAMA_HOST"] = f"127.0.0.1:{server.server_port}"
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
