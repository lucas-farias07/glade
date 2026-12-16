"""Regressions found by QA (docs/qa-m1.md) for run.py, through a pipe like a real session."""
import contextlib
import io
from unittest import mock

import run
from glade._mycel import account, contacts, payload
from glade.river.transport import Transport
from tests import FreshHome, SilentTransport, pubkey
from tests.test_cli_chat import Script
from tests.test_cli import cli


class CliQaTest(FreshHome):
    def test_a_damaged_contacts_file_is_explained_not_a_traceback(self):
        account.setup("bob", "", "")
        contacts.CONTACT_FILE.write_text("{broken")
        r = cli("", "2", "4")                       # login, text friend, exit
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)
        self.assertIn("contacts file is damaged", r.stdout)
        self.assertEqual(contacts.CONTACT_FILE.read_text(), "{broken")

    def test_a_damaged_identity_file_ends_the_login_instead_of_asking_for_ever(self):
        account.setup("bob", "", "")
        account.identity.IDENTITY_FILE.write_bytes(b"")
        r = cli("", "", "", "")                     # four empty answers would loop 4 times before
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count("damaged"), 1)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_the_login_prompt_says_when_no_passphrase_is_set(self):
        account.setup("bob", "", "")
        self.assertIn("no passphrase set", cli("", "4").stdout)

    def test_a_profile_with_a_username_that_is_not_text_does_not_crash(self):
        account.setup("bob", "", "")
        account.PROFILE.write_text('{"username": {"a": 1}}')
        r = cli("", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_first_run_in_a_folder_that_cannot_be_written_stops_with_one_message(self):
        import os
        os.chmod(account.KEY_PATH, 0o500)
        self.addCleanup(os.chmod, account.KEY_PATH, 0o700)
        if os.access(account.KEY_PATH, os.W_OK):
            self.skipTest("running as a user that ignores folder modes")
        r = cli("bob", "", "", "", "")              # more answers than needed: it must not ask again
        self.assertEqual(r.returncode, 1)
        self.assertIn("Cannot write in the data folder", r.stderr)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_a_message_store_that_cannot_be_opened_is_explained_not_a_traceback(self):
        account.setup("bob", "", "")
        (account.KEY_PATH / "glade.db").write_bytes(b"not a database " * 50)
        r = cli("", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Cannot open the message store", r.stdout)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_a_link_nickname_with_control_characters_is_not_sent_raw_to_the_terminal(self):
        account.setup("bob", "", "")
        link = f"glade:1:{pubkey().hex()}?n=%1b%5b2Jx%07"
        r = cli("", "1", link, "", "4")             # nickname taken from the link
        self.assertNotIn("\x1b", r.stdout)
        self.assertNotIn("\x07", r.stdout)
        self.assertIn("Added ?[2Jx?", r.stdout)


class StartFailureTest(FreshHome):
    def test_a_network_that_cannot_start_prints_one_line_not_a_traceback(self):
        class Broken(Transport):
            max_packet = 383

            def start(self):
                raise OSError("port in use")

            def stop(self):
                pass

            def send(self, *a, **k):
                pass
        account.setup("bob", "", "")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("builtins.input", side_effect=["", EOFError]), \
                mock.patch.object(run, "secret", lambda p: ""), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                run.run(lambda ident: [Broken()])
            except EOFError:
                pass
        self.assertIn("Broken could not start: port in use", out.getvalue())
        self.assertEqual(err.getvalue(), "")        # no traceback on stderr


class ChatFeedbackTest(FreshHome):
    def chat(self, transports, *lines):
        if not account.has_identity():
            account.setup("bob", "", "")
            account.add_friend(pubkey().hex(), "carol")
        out = io.StringIO()
        with mock.patch("builtins.input", Script("", *lines)), mock.patch.object(run, "secret", lambda p: ""), \
                contextlib.redirect_stdout(out):
            run.run(lambda ident: transports)
        return out.getvalue()

    def test_a_delivery_that_arrives_later_is_announced_in_the_chat(self):
        net = SilentTransport()
        out = self.chat([net], "2", "1", "hi carol", lambda: net.calls[0](True), "/back", "4")
        self.assertIn("[pending]", out)
        self.assertIn("delivered: hi carol", out)

    def test_the_chat_says_when_no_network_is_running(self):
        self.assertIn("No network is running", self.chat([], "2", "1", "/back", "4"))
        self.assertNotIn("No network is running", self.chat([SilentTransport()], "2", "1", "/back", "4"))
