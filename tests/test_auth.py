"""Face login. Run: python3 tests/test_auth.py  (needs requirements.txt; no camera)"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402

from novelty.core import accounts, auth  # noqa: E402
from novelty.errors import NoveltyError  # noqa: E402
from novelty.store import Store  # noqa: E402


def vec(i):
    return [1.0 if n == i else 0.0 for n in range(128)]


def test_models_load_and_blank_image_has_no_face():
    try:
        auth.encode(np.zeros((240, 320, 3), np.uint8))
        assert False, "a blank image must not be accepted"
    except NoveltyError as e:
        assert "No face" in str(e)


def test_identify_picks_owner_and_rejects_stranger():
    real = auth.encode
    with tempfile.TemporaryDirectory() as d:
        s = Store(d)
        for i, name in enumerate(("Ann", "Bob")):
            auth.save_enrollment(s, d, accounts.register(s, name), [vec(i), vec(i)])
        accounts.register(s, "NoFace")
        s = Store(d)  # reload: enrolment must survive a restart
        try:
            auth.encode = lambda frame: frame  # frames below are already encodings
            assert auth.identify(s, d, vec(1))[0]["name"] == "Bob"
            assert auth.identify(s, d, vec(5)) == []
            like_ann = [0.5 * a + 0.87 * b for a, b in zip(vec(0), vec(9))]  # alike, but another person
            assert auth.identify(s, d, like_ann) == []
            auth.check_new_face(s, d, [like_ann])
            try:
                auth.check_new_face(s, d, [vec(5), vec(1)])
                assert False, "one face must not get two customer accounts"
            except NoveltyError as e:
                assert "already has an account" in str(e)
            auth.save_enrollment(s, d, accounts.register(s, "Bob2"), [vec(1), vec(1)])  # made before that rule
            assert [u["name"] for u in auth.identify(s, d, vec(1))] == ["Bob"]
            admin = accounts.register(s, "Admin")
            admin["role"] = "SU"
            auth.check_new_face(s, d, [vec(7)])
            auth.save_enrollment(s, d, admin, [vec(1), vec(7)])
            auth.check_new_face(s, d, [vec(7)])  # the administrator may register as a customer too
            assert [u["name"] for u in auth.identify(s, d, vec(1))] == ["Bob", "Admin"]
            assert [u["name"] for u in auth.identify(s, d, vec(7))] == ["Admin"]
        finally:
            auth.encode = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
