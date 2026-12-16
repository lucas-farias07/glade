"""Drives run.py end to end through a pipe, in a throwaway data folder."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

import run
from glade._mycel import account, contacts, identity, payload
from glade.config import KEY_PATH
from tests import FreshHome, pubkey

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cli(*lines: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "run.py"], cwd=ROOT, input="".join(l + "\n" for l in lines),
                          capture_output=True, text=True, timeout=60,
                          env={**os.environ, "GLADE_HOME": str(KEY_PATH)})


class CliTest(FreshHome):
    def assertClean(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_new_user_full_session(self):
        a, b = pubkey(), pubkey()
        r = cli("bob", "", "",                       # username, no passphrase, login
                "1", a.hex(), "alice",               # add friend from bare key
                "1", payload.encode(b, "carol"), "",  # add friend from URI, nickname from the link
                "1", a.hex(), "alice",               # duplicate nickname
                "1", "nonsense",                     # bad key
                "1", pubkey().hex()[:-2],            # wrong length
                "2", "7",                            # text friend, no friend number 7
                "9",                                 # unknown menu choice
                "3", "robert",                       # switch username
                "4")
        self.assertClean(r)
        out = r.stdout
        ident = identity.load_identity(None)
        self.assertIn(identity.user_id(ident).hex(), out)           # 32-byte key shown, 64-byte one is not
        self.assertNotIn(ident.get_public_key().hex(), out)
        self.assertIn("█", out)                                      # the QR
        for want in ("Added alice", "Added carol", "Nickname already exists.", "Key must be hex.",
                     "Key must be 32 bytes", "Choose 1-2.", "Choose 1-5.", "Username is now robert"):
            self.assertIn(want, out)
        got = {c["nickname"]: c["key"] for c in contacts.load_contacts().values()}
        self.assertEqual(got, {"alice": a.hex(), "carol": b.hex()})
        self.assertEqual(account.read_username(), "robert")

    def test_network_menu_turns_rns_off_and_on(self):
        from glade._mycel import settings
        self.assertFalse(settings.rns_enabled())      # tests start with RNS off
        r = cli("bob", "", "",
                "5", "1", "1", "1", "4",     # off -> on -> off -> on
                "4")
        self.assertClean(r)
        self.assertIn("RNS on, this local network only", r.stdout)
        self.assertIn("RNS off", r.stdout)
        self.assertEqual(r.stdout.count("Takes effect the next time"), 3)
        self.assertTrue(settings.rns_enabled())

    def test_network_menu_internet_mode(self):
        from glade._mycel import settings
        r = cli("bob", "", "",
                "5", "1",                       # RNS on
                "2", "node.example.org:4965",   # connect to a node
                "2", "ho st:1",                 # refused, nothing changes
                "3", "5000",                    # host on port 5000
                "3", "",                        # ... and stop
                "9",                            # unknown choice
                "4", "4")
        self.assertClean(r)
        for want in ("Node: node.example.org:4965", "Host may only have", "Hosting is now on",
                     "Hosting is now off", "Choose 1-4.", "relay node", "not the message text",
                     "node.example.org:4965"):
            self.assertIn(want, r.stdout)
        cfg = settings.load()
        self.assertEqual((cfg["node"], cfg["listen"], cfg["listen_port"]),
                         ("node.example.org:4965", False, 5000))

    def test_internet_mode_is_off_by_default_and_the_menu_says_so(self):
        r = cli("bob", "", "", "5", "1", "4", "4")
        self.assertClean(r)
        self.assertIn("No servers.", r.stdout)
        self.assertNotIn("which keys talk to which", r.stdout)   # the warning only shows once it is on

    def test_qr_in_cli_is_the_users_payload(self):
        r = cli("bob", "", "", "4")
        self.assertClean(r)
        from tests.test_qr import read_back
        import segno
        ident = identity.load_identity(None)
        art = r.stdout.split("Show this QR code to a friend:\n")[1].split("\n\n")[0]
        want = [list(x) for x in segno.make_qr(account.my_payload(ident, "bob"), error="m").matrix_iter(border=4)]
        self.assertEqual(read_back(art)[:len(want)], want)

    def test_encrypted_identity_wrong_and_missing_passphrase_then_right(self):
        r = cli("bob", "secret1", "secret1",         # create
                "nope", "", "secret1",               # wrong (ValueError), empty (TypeError), right
                "4")
        self.assertClean(r)
        self.assertEqual(r.stdout.count("Password incorrect"), 2)
        self.assertIn("<Log-in successful>", r.stdout)
        # second run, same file
        self.assertClean(cli("", "secret1", "4"))

    def test_unencrypted_identity_given_a_passphrase_does_not_crash(self):
        account.setup("bob", "", "")
        r = cli("some passphrase", "", "4")
        self.assertClean(r)
        self.assertEqual(r.stdout.count("Password incorrect"), 1)
        self.assertIn("<Log-in successful>", r.stdout)

    def test_setup_mismatch_and_too_short_are_retried(self):
        r = cli("bob", "abcdefgh", "xxxxxxxx", "abc", "abc", "", "", "4")
        self.assertClean(r)
        self.assertIn("They don't match", r.stdout)
        self.assertIn("at least 4", r.stdout)
        self.assertTrue(account.has_identity())

    def test_missing_profile_with_existing_identity(self):
        account.setup("bob", "", "")
        account.PROFILE.unlink()
        r = cli("", "4")
        self.assertClean(r)
        self.assertIn("<logging in as", r.stdout)

    def test_ctrl_d_exits_cleanly_at_every_stage(self):
        self.assertClean(cli())                        # first prompt
        self.assertClean(cli("bob"))                   # setup
        account.setup("bob", "", "")
        self.assertClean(cli())                        # login prompt
        self.assertClean(cli(""))                      # menu prompt
        self.assertClean(cli("", "1"))                 # mid add-friend

    def test_ctrl_c_and_ctrl_d_in_process(self):
        for exc in (KeyboardInterrupt, EOFError):
            with mock.patch("builtins.input", side_effect=exc), mock.patch("sys.stdout"):
                run.main()   # must return, not raise

    def test_nothing_is_written_outside_the_test_folder(self):
        cli("bob", "", "", "4")
        self.assertTrue((KEY_PATH / "identity").exists())
        self.assertEqual(json.loads((KEY_PATH / "profile.json").read_text()), {"username": "bob"})


if __name__ == "__main__":
    unittest.main()
