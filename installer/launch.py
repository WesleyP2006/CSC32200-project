"""Starts the installed app. "--selftest" checks that everything was packed, then exits 0 or 1 (no camera used)."""
import os
import sys
import traceback


def selftest():
    import numpy as np
    from PIL import ImageTk  # noqa: F401
    from novelty.core import auth, search
    from novelty.errors import NoveltyError
    from novelty.gui import DATA_DIR, App, Store
    store = Store(DATA_DIR)
    assert store.books and store.users, "the starting data was not packed"
    try:
        auth.encode(np.zeros((240, 320, 3), np.uint8))
    except NoveltyError as e:
        assert "No face" in str(e), e
    book = next(b for b in store.books if b["cover_path"])
    assert search.image_search(store, DATA_DIR, os.path.join(DATA_DIR, book["cover_path"]))[0][0] is book
    app = App(store)
    app.update()
    app.destroy()


if "--selftest" in sys.argv:
    try:
        selftest()
    except BaseException:
        if sys.stderr:
            traceback.print_exc()
        sys.exit(1)
else:
    from novelty.gui import DATA_DIR, App, Store
    App(Store(DATA_DIR)).mainloop()
