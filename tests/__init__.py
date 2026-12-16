"""Tests never touch ~/.local/share/glade: GLADE_HOME points at a temp folder,
set here because glade.config reads it at import time."""
import atexit
import os
import shutil
import tempfile
import unittest

_HOME = tempfile.mkdtemp(prefix="glade-test-")
os.environ["GLADE_HOME"] = _HOME
atexit.register(shutil.rmtree, _HOME, ignore_errors=True)

from nacl.signing import SigningKey  # noqa: E402

from glade.config import KEY_PATH  # noqa: E402

assert str(KEY_PATH) == _HOME, "tests must not use the real data folder"


class FreshHome(unittest.TestCase):
    """Starts every test with an empty data folder."""

    def setUp(self):
        shutil.rmtree(KEY_PATH, ignore_errors=True)
        KEY_PATH.mkdir()
        # RNS can start once per process and touches the network: tests start with it off
        # and use fake transports. tests/test_rns_live.py is the one that runs real RNS.
        (KEY_PATH / "settings.json").write_text('{"rns": false}')


def pubkey() -> bytes:
    return bytes(SigningKey.generate().verify_key)


def make_user(name: str):
    """(identity, key) for a throwaway user, kept apart from the data folder's own identity."""
    from glade._mycel import identity
    ident = identity.create_identity(None, path=KEY_PATH / f"id-{name}")
    return ident, identity.user_id(ident)


class SilentTransport:
    """Built lazily below: a transport that accepts every send and answers nothing, so the
    test decides if and when an ack or a failure comes (`calls` holds the callbacks)."""


def _silent():
    from glade.river.transport import Transport

    class Silent(Transport):
        max_packet = 383

        def __init__(self):
            self.calls = []

        def start(self):
            pass

        def stop(self):
            pass

        def send(self, packet_bytes, destination, on_result=None):
            self.calls.append(on_result)

        def announce(self, key):
            self._peer_seen(key)
    return Silent


SilentTransport = _silent()
