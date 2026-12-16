"""run.py's "Text friend", in process: scripted keyboard, fake network, a second user."""
import contextlib
import io
import unittest
from unittest import mock

import run
from glade._mycel import account, identity
from glade.config import KEY_PATH
from glade.forest.forager import Forager
from glade.river.fake import FakeNetwork
from glade.store import Store
from tests import FreshHome, make_user


class Script:
    """Stands in for input(): each item is a line to type, or a function to run first
    (to make the friend do something at that moment). Running out ends like Ctrl+D."""

    def __init__(self, *items):
        self.items = list(items)

    def __call__(self, prompt=""):
        while self.items:
            item = self.items.pop(0)
            if callable(item):
                item()
                continue
            return item
        raise EOFError


class CliChatTest(FreshHome):
    def setUp(self):
        super().setUp()
        account.setup("alice", "", "")
        self.net = FakeNetwork()
        ident, self.bob_key = make_user("bob")
        self.bob = Forager(ident, "bob", [self.net.endpoint(self.bob_key)],
                           Store(KEY_PATH / "bob.db"), tick_every=None)
        self.addCleanup(self.bob.store.close)
        self.bob.start()
        self.got = []
        self.bob.subscribe(lambda ev, b: ev == "received" and self.got.append(b))
        account.add_friend(self.bob_key.hex(), "bob")

    def session(self, *items) -> str:
        out = io.StringIO()
        with mock.patch("builtins.input", Script("", *items)), mock.patch.object(run, "secret", lambda p: ""), \
                contextlib.redirect_stdout(out):
            run.run(lambda ident: [self.net.endpoint(identity.user_id(ident))])
        return out.getvalue()

    def alice_key(self):
        return identity.user_id(identity.load_identity(None))

    def test_send_receive_and_leave(self):
        out = self.session(
            "2", "1",                                            # text friend, number 1
            "hello bob",
            lambda: self.bob.send(self.alice_key(), "hi alice"),  # arrives while chatting
            "/history",
            "/back", "4")
        self.assertEqual([b.msg for b in self.got], ["hello bob"])
        self.assertIn("--- chat with bob ---", out)
        self.assertIn("fingerprint: " + identity.fingerprint(self.bob_key), out)
        self.assertIn("Up to 237 bytes", out)
        self.assertIn("[sent]", out)
        self.assertIn("delivered ", out)
        self.assertIn("bob: hi alice", out)
        self.assertIn("received ", out)
        self.assertNotIn("Traceback", out)

    def test_history_is_shown_when_the_chat_opens(self):
        self.session("2", "1", "first", "/back", "4")
        out = self.session("2", "1", "/back", "4")                # second run, same data folder
        self.assertIn("you: first", out)

    def test_message_for_a_friend_who_is_not_open_is_announced(self):
        out = self.session(lambda: self.bob.send(self.alice_key(), "psst"), "4")
        self.assertIn("<new message from bob>", out)
        self.assertNotIn("psst", out)

    def test_unknown_sender_is_announced_with_a_fingerprint(self):
        ident, key = make_user("eve")
        eve = Forager(ident, "eve", [self.net.endpoint(key)], Store(KEY_PATH / "eve.db"), tick_every=None)
        self.addCleanup(eve.store.close)
        eve.start()
        out = self.session(lambda: eve.send(self.alice_key(), "hello?"), "4")
        self.assertIn("<new message from unknown " + identity.fingerprint(key)[:9] + ">", out)

    def test_too_long_empty_and_offline(self):
        self.bob.transports[0].go_offline()
        out = self.session("2", "1", "a" * 238, "   ", "later", "/back", "4")
        self.assertIn("Message too long: 238 of 237 bytes.", out)
        self.assertIn("Message is empty.", out)
        self.assertIn("[retrying (1/8)]", out)
        self.assertEqual(self.got, [])
        self.bob.transports[0].go_online()                       # she is not running now; on next start:
        self.session("4")                                        # fresh run retries and delivers
        self.assertEqual([b.msg for b in self.got], ["later"])

    def test_control_characters_from_a_friend_cannot_reach_the_terminal(self):
        out = self.session("2", "1",
                           lambda: self.bob.send(self.alice_key(), "\x1b[2Jclear\x07"),
                           "/back", "4")
        self.assertNotIn("\x1b[2J", out)
        self.assertNotIn("\x07", out)
        self.assertIn("?[2Jclear?", out)

    def test_no_friends_and_bad_choice(self):
        from glade._mycel import contacts
        out = self.session("2", "", "4")                         # empty answer cancels
        self.assertNotIn("No friends", out)
        self.assertNotIn("chat with", out)
        contacts.CONTACT_FILE.unlink()
        out = self.session("2", "4")
        self.assertIn("No friends yet", out)
        account.add_friend(self.bob_key.hex(), "bob")
        out = self.session("2", "x", "2", "0", "2", "", "4")
        self.assertEqual(out.count("Choose 1-1."), 2)

    def test_rns_off_means_no_transport_and_messages_stay_pending(self):
        out = io.StringIO()
        with mock.patch("builtins.input", Script("", "2", "1", "hi", "/back", "4")), \
                mock.patch.object(run, "secret", lambda p: ""), contextlib.redirect_stdout(out):
            run.run()                      # default transports, RNS off in tests
        self.assertIn("[pending]", out.getvalue())
        self.assertEqual(self.got, [])

    def test_a_failing_transport_is_reported_and_the_cli_goes_on(self):
        class Broken(type(self.bob.transports[0])):
            def start(self):
                raise OSError("no interface")
        out = io.StringIO()
        with mock.patch("builtins.input", Script("", "4")), mock.patch.object(run, "secret", lambda p: ""), \
                contextlib.redirect_stdout(out), self.assertLogs("glade.forest.forager", "ERROR"):
            run.run(lambda ident: [Broken(self.net, identity.user_id(ident))])
        self.assertIn("no interface", out.getvalue())
        self.assertIn("<Log-in successful>", out.getvalue())


if __name__ == "__main__":
    unittest.main()
