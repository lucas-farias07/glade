"""The chat screen, driven by Textual's pilot, with a second user on the fake network."""
import asyncio
import unittest
from unittest import mock

from textual.widgets import Input, Label, ListView, Static

from glade._mycel import account, identity
from glade.core.basket import BasketState
from glade.forest.forager import Forager
from glade.river.fake import FakeNetwork
from glade.store import Store
from glade.config import KEY_PATH
from glade.ui import GladeApp
from glade.ui.screens import ChatScreen, MenuScreen, PickContactScreen
from tests import FreshHome, make_user
from tests.test_tui import SIZE, label, log_in


def text_of(screen, id_):
    return str(screen.query_one(id_, Static).render())


class ChatTest(FreshHome, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 10

    def setUp(self):
        super().setUp()
        account.setup("alice", "", "")
        self.net = FakeNetwork()
        ident, self.bob_key = make_user("bob")
        self.bob = Forager(ident, "bob", [self.net.endpoint(self.bob_key)],
                           Store(KEY_PATH / "bob.db"), tick_every=None)
        self.addCleanup(self.bob.store.close)
        self.bob.start()
        account.add_friend(self.bob_key.hex(), "bob")
        self.incoming = []
        self.bob.subscribe(lambda ev, b: ev == "received" and self.incoming.append(b))

    def app(self):
        return GladeApp(transports=lambda ident: [self.net.endpoint(identity.user_id(ident))])

    async def open_chat(self, app, pilot):
        await log_in(pilot)
        self.assertIsInstance(app.screen, MenuScreen)
        await pilot.click("#text")
        await pilot.pause(0.3)
        self.assertIsInstance(app.screen, PickContactScreen)
        await pilot.press("enter")
        await pilot.pause(0.3)
        self.assertIsInstance(app.screen, ChatScreen)
        return app.screen

    async def type_and_send(self, pilot, screen, text):
        screen.query_one("#text", Input).value = text
        await pilot.press("enter")
        await pilot.pause(0.2)

    async def test_send_and_receive_with_times_marker_and_fingerprint(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            self.assertIn(identity.fingerprint(self.bob_key), text_of(chat, "#fingerprint"))
            self.assertEqual(str(chat.query_one("#title", Label).render()), "bob")
            self.assertEqual(text_of(chat, "#count"), "0/237 bytes")

            await self.type_and_send(pilot, chat, "hello bob")
            log = text_of(chat, "#log")
            self.assertIn("you: hello bob", log)
            self.assertIn("sent ", log)
            self.assertIn("delivered ", log)
            self.assertIn("[sent]", log)
            self.assertEqual(chat.query_one("#text", Input).value, "")
            self.assertEqual([b.msg for b in self.incoming], ["hello bob"])

            self.bob.send(app.forager.me, "hi alice")
            await pilot.pause(0.2)
            log = text_of(chat, "#log")
            self.assertIn("bob: hi alice", log)
            self.assertIn("received ", log)
            self.assertIn("(their clock)", log)

    async def test_message_to_offline_friend_shows_pending_then_sent(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            self.bob.transports[0].go_offline()
            await self.type_and_send(pilot, chat, "are you there")
            self.assertIn("[retrying (1/8)]", text_of(chat, "#log"))
            self.assertNotIn("delivered", text_of(chat, "#log"))
            self.bob.transports[0].go_online()
            await pilot.pause(0.2)
            self.assertIn("[sent]", text_of(chat, "#log"))
            self.assertEqual([b.msg for b in self.incoming], ["are you there"])

    async def test_size_limit_counter_and_error(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            box = chat.query_one("#text", Input)
            box.value = "é" * 118
            await pilot.pause(0.1)
            self.assertEqual(text_of(chat, "#count"), "236/237 bytes")
            self.assertFalse(chat.query_one("#count").has_class("over"))
            box.value = "é" * 119
            await pilot.pause(0.1)
            self.assertEqual(text_of(chat, "#count"), "238/237 bytes")
            self.assertTrue(chat.query_one("#count").has_class("over"))
            await pilot.press("enter")
            await pilot.pause(0.2)
            self.assertIn("238 of 237", label(chat))
            self.assertEqual(box.value, "é" * 119)          # kept so the user can shorten it
            self.assertEqual(self.incoming, [])
            self.assertEqual(app.forager.history(self.bob_key), [])
            box.value = "é" * 118
            await pilot.press("enter")
            await pilot.pause(0.2)
            self.assertEqual(label(chat), "")
            self.assertEqual(len(self.incoming), 1)

    async def test_empty_message_is_refused(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            await self.type_and_send(pilot, chat, "   ")
            self.assertIn("empty", label(chat))
            self.assertEqual(self.incoming, [])

    async def test_text_from_others_is_shown_as_text(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            self.bob.send(app.forager.me, "[red]not markup[/red] \x1b[31m\x07done")
            await pilot.pause(0.2)
            log = text_of(chat, "#log")
            self.assertIn("[red]not markup[/red] ?[31m?done", log)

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
                await pilot.pause(0.2)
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
                await pilot.pause(0.2)
            self.assertIn("unknown " + identity.fingerprint(stranger_key)[:9], notify.call_args[0][0])

    async def test_history_is_kept_when_the_chat_is_reopened(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            await self.type_and_send(pilot, chat, "first")
            await pilot.press("escape")
            await pilot.pause(0.2)
            self.assertIsInstance(app.screen, PickContactScreen)
            await pilot.press("enter")
            await pilot.pause(0.3)
            self.assertIn("you: first", text_of(app.screen, "#log"))

    async def test_picker_with_no_contacts(self):
        from glade._mycel import contacts
        contacts.CONTACT_FILE.unlink()
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            await pilot.click("#text")
            await pilot.pause(0.3)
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
