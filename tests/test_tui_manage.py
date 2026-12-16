"""The manage-contacts screen: list, rename, delete. Buttons are made instant (tests/__init__.py)."""
import asyncio
import unittest

from textual.widgets import Input, Label, ListView, Static

from glade._mycel import account, contacts
from glade.ui import GladeApp
from glade.ui.screens import ManageContactsScreen, MenuScreen
from tests import FreshHome, instant_buttons, press, pubkey

SIZE = (100, 80)


def text(screen, id_) -> str:
    return str(screen.query_one(id_, Label if id_ == "#msg" else Static).render())


def shown_names(screen) -> list[str]:
    return [str(item.query_one(Label).render()) for item in screen.query_one("#list", ListView).children]


class ManageContactsTest(FreshHome, unittest.IsolatedAsyncioTestCase):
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

    async def open_manage(self, pilot):
        await self.to_menu(pilot)
        await press(pilot, "#manage")
        self.assertIsInstance(pilot.app.screen, ManageContactsScreen)
        return pilot.app.screen

    async def test_list_shows_nicknames_as_text_or_markup_and_the_key_of_the_selected(self):
        keys = [pubkey().hex() for _ in range(3)]
        for nick, key in zip(("bob", "[red]carol[/red]", "[/oops"), keys):
            contacts.add_contact(nick, key)
        async with self.app().run_test(size=SIZE) as pilot:
            screen = await self.open_manage(pilot)
            self.assertEqual(shown_names(screen), ["bob", "carol", "[/oops"])   # markup works, broken stays text
            self.assertEqual(text(screen, "#detail"), f"key: {keys[0]}")
            await pilot.press("down")
            await pilot.pause()
            self.assertEqual(text(screen, "#detail"), f"key: {keys[1]}")

    async def test_empty_list_says_so_and_has_nothing_to_rename_or_delete(self):
        async with self.app().run_test(size=SIZE) as pilot:
            screen = await self.open_manage(pilot)
            self.assertEqual(text(screen, "#msg"), "No contacts yet.")
            self.assertTrue(screen.query_one("#rename").disabled)
            self.assertTrue(screen.query_one("#delete").disabled)

    async def test_rename(self):
        contacts.add_contact("bob", pubkey().hex())
        async with self.app().run_test(size=SIZE) as pilot:
            screen = await self.open_manage(pilot)
            self.assertFalse(screen.query_one("#nick").display)         # hidden until asked for
            await press(pilot, "#rename")
            self.assertTrue(screen.query_one("#nick").display)
            screen.query_one("#nick", Input).value = "robert"
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(shown_names(screen), ["robert"])
            self.assertEqual([c["nickname"] for c in contacts.load_contacts().values()], ["robert"])
            self.assertFalse(screen.query_one("#nick").display)

    async def test_rename_to_a_taken_or_blank_name_shows_why_and_changes_nothing(self):
        contacts.add_contact("bob", pubkey().hex())
        contacts.add_contact("carol", pubkey().hex())
        async with self.app().run_test(size=SIZE) as pilot:
            screen = await self.open_manage(pilot)
            await press(pilot, "#rename")
            for typed, why in (("carol", "already exists"), ("   ", "nickname required"), ("", "nickname required")):
                screen.query_one("#nick", Input).value = typed
                await pilot.press("enter")
                await pilot.pause()
                self.assertIn(why, text(screen, "#msg"), typed)
            self.assertEqual(shown_names(screen), ["bob", "carol"])

    async def test_delete_removes_the_selected_contact_only(self):
        for nick in ("bob", "carol"):
            contacts.add_contact(nick, pubkey().hex())
        async with self.app().run_test(size=SIZE) as pilot:
            screen = await self.open_manage(pilot)
            await pilot.press("down")
            await pilot.pause()
            await press(pilot, "#delete")
            self.assertEqual(shown_names(screen), ["bob"])
            await press(pilot, "#delete")
            self.assertEqual(shown_names(screen), [])
            self.assertEqual(text(screen, "#msg"), "No contacts yet.")
            self.assertEqual(contacts.load_contacts(), {})

    async def test_back_leaves_by_button_and_by_escape(self):
        async with self.app().run_test(size=SIZE) as pilot:
            screen = await self.open_manage(pilot)
            await press(pilot, "#back")
            self.assertIsInstance(pilot.app.screen, MenuScreen)
            await press(pilot, "#manage")
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(pilot.app.screen, MenuScreen)


if __name__ == "__main__":
    unittest.main()
