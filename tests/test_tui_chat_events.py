"""The chat screen reacting to what happens around it: other contacts, strangers, reopening,
an empty address book, shutting down, a transport that cannot start."""
import unittest
from unittest import mock

from glade._mycel import account, contacts, identity
from glade.config import KEY_PATH
from glade.forest.forager import Forager
from glade.store import Store
from glade.ui import GladeApp
from glade.ui.screens import ChatScreen, MenuScreen, PickContactScreen
from tests import make_user, press
from tests import test_tui_chat as base
from tests.test_tui import SIZE, label, log_in

text_of = base.text_of


class ChatEventsTest(base.ChatBase):
    async def test_other_contacts_and_strangers_get_a_toast_not_a_chat_line(self):
        carol_ident, carol_key = make_user("carol")
        carol = Forager(carol_ident, "carol", [self.net.endpoint(carol_key)],
                        Store(KEY_PATH / "carol.db"), tick_every=None)
        self.addCleanup(carol.store.close)
        carol.start()
        account.add_friend(carol_key.hex(), "carol")   # a contact, but not the open chat
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            with mock.patch.object(app, "notify") as notify:
                carol.send(app.forager.me, "psst")
                await pilot.pause(0.05)
            notify.assert_called_once()
            self.assertIn("New message from carol", notify.call_args[0][0])
            self.assertNotIn("psst", text_of(chat, "#log"))

    async def test_unknown_sender_toast_shows_the_fingerprint(self):
        stranger_ident, stranger_key = make_user("eve")
        eve = Forager(stranger_ident, "eve", [self.net.endpoint(stranger_key)],
                      Store(KEY_PATH / "eve.db"), tick_every=None)
        self.addCleanup(eve.store.close)
        eve.start()
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            with mock.patch.object(app, "notify") as notify:
                eve.send(app.forager.me, "hello?")
                await pilot.pause(0.05)
            self.assertIn("unknown " + identity.fingerprint(stranger_key)[:9], notify.call_args[0][0])

    async def test_history_is_kept_when_the_chat_is_reopened(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            await self.type_and_send(pilot, chat, "first")
            await pilot.press("escape")
            await pilot.pause(0.05)
            self.assertIsInstance(app.screen, PickContactScreen)
            await pilot.press("enter")
            await pilot.pause(0.05)
            self.assertIn("you: first", text_of(app.screen, "#log"))

    async def test_picker_with_no_contacts(self):
        from glade._mycel import contacts
        contacts.CONTACT_FILE.unlink()
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            await press(pilot, "#text")
            self.assertIsInstance(app.screen, PickContactScreen)
            self.assertIn("No contacts yet", label(app.screen))

    async def test_the_forager_is_stopped_when_the_app_exits(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            transport = app.forager.transports[0]
            self.assertTrue(transport.online)
        self.assertFalse(transport.online)

    async def test_a_transport_that_cannot_start_is_reported_and_chat_still_works(self):
        class Broken(type(self.bob.transports[0])):
            def start(self):
                raise OSError("no interface")
        app = GladeApp(transports=lambda ident: [Broken(self.net, identity.user_id(ident))])
        async with app.run_test(size=SIZE) as pilot:
            with mock.patch.object(app, "notify") as notify, \
                    self.assertLogs("glade.forest.forager", "ERROR"):
                await log_in(pilot)
            self.assertIn("no interface", notify.call_args[0][0])
            self.assertIsInstance(app.screen, MenuScreen)


if __name__ == "__main__":
    unittest.main()
