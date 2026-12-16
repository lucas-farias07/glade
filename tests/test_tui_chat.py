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
from tests import FreshHome, instant_buttons, make_user, press
from tests.test_tui import SIZE, label, log_in


def text_of(screen, id_):
    return str(screen.query_one(id_, Static).render())


class ChatBase(FreshHome, unittest.IsolatedAsyncioTestCase):
    """Alice (the app under test) and bob (a second user on the fake network). No tests here."""
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.enterContext(instant_buttons())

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
        await press(pilot, "#text")
        self.assertIsInstance(app.screen, PickContactScreen)
        await pilot.press("enter")
        await pilot.pause(0.05)
        self.assertIsInstance(app.screen, ChatScreen)
        return app.screen

    async def type_and_send(self, pilot, screen, text):
        screen.query_one("#text", Input).value = text
        await pilot.press("enter")
        await pilot.pause(0.05)


class ChatTest(ChatBase):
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
            await pilot.pause(0.05)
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
            await pilot.pause(0.05)
            self.assertIn("[sent]", text_of(chat, "#log"))
            self.assertEqual([b.msg for b in self.incoming], ["are you there"])

    async def test_size_limit_counter_and_error(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            chat = await self.open_chat(app, pilot)
            box = chat.query_one("#text", Input)
            box.value = "é" * 118
            await pilot.pause(0.05)
            self.assertEqual(text_of(chat, "#count"), "236/237 bytes")
            self.assertFalse(chat.query_one("#count").has_class("over"))
            box.value = "é" * 119
            await pilot.pause(0.05)
            self.assertEqual(text_of(chat, "#count"), "238/237 bytes")
            self.assertTrue(chat.query_one("#count").has_class("over"))
            await pilot.press("enter")
            await pilot.pause(0.05)
            self.assertIn("238 of 237", label(chat))
            self.assertEqual(box.value, "é" * 119)          # kept so the user can shorten it
            self.assertEqual(self.incoming, [])
            self.assertEqual(app.forager.history(self.bob_key), [])
            box.value = "é" * 118
            await pilot.press("enter")
            await pilot.pause(0.05)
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
            await pilot.pause(0.05)
            log = text_of(chat, "#log")
            self.assertIn("[red]not markup[/red] ?[31m?done", log)


if __name__ == "__main__":
    unittest.main()
