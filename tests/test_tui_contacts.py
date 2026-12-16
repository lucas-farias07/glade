"""TUI screens that had no tests: the menu buttons and adding a contact (managing contacts: test_tui_manage.py).
Buttons are made instant (tests/__init__.py) so nothing waits for their press effect."""
import asyncio
import unittest
from unittest import mock

from textual.widgets import Input, Label, ListView, Static

from glade._mycel import account, contacts
from glade.ui import GladeApp
from glade.ui.screens import AddContactScreen, MenuScreen
from tests import FreshHome, instant_buttons, press, pubkey

SIZE = (100, 80)


def text(screen, id_) -> str:
    return str(screen.query_one(id_, Label if id_ == "#msg" else Static).render())


def shown_names(screen) -> list[str]:
    return [str(item.query_one(Label).render()) for item in screen.query_one("#list", ListView).children]


class TuiContactsTest(FreshHome, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)    # debug mode records a stack per callback: slow
        self.enterContext(instant_buttons())

    def setUp(self):
        super().setUp()
        account.setup("me", "", "")

    async def to_menu(self, pilot):
        pilot.app.screen.query_one("#pwd", Input).value = ""
        await press(pilot, "#login")
        await pilot.pause(0.08)                # login runs on a 50 ms timer
        self.assertIsInstance(pilot.app.screen, MenuScreen)

    def app(self):
        return GladeApp(transports=lambda ident: [])

    # --- menu

    async def test_menu_hides_and_shows_the_qr_and_says_what_is_not_built(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            await self.to_menu(pilot)
            wrap = app.screen.query_one("#qr-wrap")
            await press(pilot, "#toggle-qr")
            self.assertFalse(wrap.display)
            self.assertEqual(str(app.screen.query_one("#toggle-qr").label), "Show QR code")
            await press(pilot, "#toggle-qr")
            self.assertTrue(wrap.display)
            with mock.patch.object(app, "notify") as notify:
                await press(pilot, "#switch")
            self.assertIn("Not implemented", notify.call_args[0][0])

    async def test_exit_button_exits(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            await self.to_menu(pilot)
            with mock.patch.object(app, "exit") as exit_:
                await press(pilot, "#exit")
            exit_.assert_called_once_with()

    # --- add contact

    async def open_add(self, pilot):
        if not isinstance(pilot.app.screen, MenuScreen):
            await self.to_menu(pilot)
        await press(pilot, "#add")
        self.assertIsInstance(pilot.app.screen, AddContactScreen)
        return pilot.app.screen

    async def test_add_by_pressing_enter_and_back_by_button_and_escape(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            add = await self.open_add(pilot)
            add.query_one("#key", Input).value = pubkey().hex()
            add.query_one("#nick", Input).value = "dave"
            add.query_one("#nick", Input).focus()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            self.assertEqual([c["nickname"] for c in contacts.load_contacts().values()], ["dave"])
            await press(pilot, "#add")
            await press(pilot, "#back")
            self.assertIsInstance(app.screen, MenuScreen)
            await press(pilot, "#add")
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_the_added_toast_shows_the_nickname_as_plain_text(self):
        app = self.app()
        async with app.run_test(size=SIZE) as pilot:
            for nick in ("[red]x[/red]", "[@click=app.quit]x[/]", "[/oops"):   # a toast must never run a nickname's actions
                add = await self.open_add(pilot)
                add.query_one("#key", Input).value = pubkey().hex()
                add.query_one("#nick", Input).value = nick
                with mock.patch.object(app, "notify") as notify:
                    await press(pilot, "#add")
                self.assertFalse(notify.call_args.kwargs["markup"], nick)
                self.assertEqual(notify.call_args[0][0], f"Added {nick}")


if __name__ == "__main__":
    unittest.main()
