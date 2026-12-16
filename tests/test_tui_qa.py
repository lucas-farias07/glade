"""Regressions found by QA (docs/qa-m1.md): text a person typed must never be read as markup."""
import asyncio
import unittest

from textual.widgets import Button, Input, Label

from glade._mycel import account, contacts
from glade.ui import GladeApp
from glade.ui.nickname import render
from glade.ui.screens import LoginScreen, ManageContactsScreen, MenuScreen, PickContactScreen
from tests import FreshHome, SilentTransport, instant_buttons, press, pubkey
from tests.test_tui import SIZE, label, log_in


class MarkupInTypedText(FreshHome, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.enterContext(instant_buttons())

    async def test_a_username_with_a_closing_tag_does_not_crash_the_login_or_menu(self):
        for name in ("a[/b]", "[/]", "[link=http://x]a"):
            account.setup(name, "", "")
            app = GladeApp()
            async with app.run_test(size=SIZE) as pilot:
                self.assertIsInstance(app.screen, LoginScreen)
                self.assertIn(f"<logging in as {name}>", [str(w.render()) for w in app.screen.query(Label)])
                await log_in(pilot)
                self.assertIsInstance(app.screen, MenuScreen)
            account.PROFILE.unlink()
            account.identity.IDENTITY_FILE.unlink()

    async def test_an_error_that_repeats_the_typed_link_is_shown_as_typed(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            await press(pilot, "#add")
            add = app.screen
            add.query_one("#key", Input).value = "glade:[/]:00"
            await press(pilot, "#add")
            self.assertIn("'[/]'", label(add))

    async def test_enter_in_the_username_box_does_not_create_an_identity_without_a_passphrase(self):
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.press(*"bob", "enter")
            await pilot.pause()
            self.assertFalse(account.has_identity())
            self.assertEqual(app.screen.focused.id, "pwd")
            await pilot.press(*"secret1", "enter")        # a passphrase: on to the repeat box
            await pilot.pause()
            self.assertFalse(account.has_identity())
            self.assertEqual(app.screen.focused.id, "pwd2")
            await pilot.press(*"secret1", "enter")
            await pilot.pause()
            self.assertTrue(account.has_identity())
            self.assertTrue(account.identity.needs_passphrase())

    async def test_setup_in_a_folder_that_cannot_be_written_shows_the_reason(self):
        import os
        os.chmod(account.KEY_PATH, 0o500)
        self.addCleanup(os.chmod, account.KEY_PATH, 0o700)
        if os.access(account.KEY_PATH, os.W_OK):
            self.skipTest("running as a user that ignores folder modes")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await press(pilot, "#create")
            self.assertIn("Cannot write in the data folder", label(app.screen))

    async def test_enter_in_an_empty_passphrase_box_chooses_no_passphrase(self):
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.press(*"bob", "enter", "enter")
            await pilot.pause()
            self.assertTrue(account.has_identity())
            self.assertFalse(account.identity.needs_passphrase())

    async def test_a_damaged_identity_file_is_explained_and_login_stops(self):
        account.setup("bob", "", "")
        account.identity.IDENTITY_FILE.write_bytes(b"")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            self.assertIsInstance(app.screen, LoginScreen)
            self.assertIn("damaged", label(app.screen))
            self.assertTrue(app.screen.query_one("#login", Button).disabled)

    async def test_a_message_store_that_cannot_be_opened_is_explained_on_the_login_screen(self):
        account.setup("bob", "", "")
        (account.KEY_PATH / "glade.db").write_bytes(b"not a database " * 50)
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            self.assertIsInstance(app.screen, LoginScreen)
            self.assertIn("message store", label(app.screen))

    async def test_the_login_says_when_no_passphrase_is_set(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=SIZE):
            self.assertIn("none set", app.screen.query_one("#pwd", Input).placeholder)

    async def test_the_chat_says_when_no_network_is_running(self):
        account.setup("bob", "", "")
        account.add_friend(pubkey().hex(), "carol")
        for transports, shown in ((None, True), (lambda ident: [SilentTransport()], False)):
            app = GladeApp(transports)       # the default: RNS is off in tests, so no transport
            async with app.run_test(size=SIZE) as pilot:
                await log_in(pilot)
                await press(pilot, "#text")
                await pilot.press("enter")
                await pilot.pause()
                self.assertEqual("No network is running" in label(app.screen, "#offline"), shown)

    async def test_a_damaged_contacts_file_is_explained_on_the_contact_screens_not_a_crash(self):
        account.setup("bob", "", "")
        contacts.CONTACT_FILE.write_text("{broken")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            for button, screen in (("#text", PickContactScreen), ("#manage", ManageContactsScreen)):
                await press(pilot, button)
                self.assertIsInstance(app.screen, screen)
                self.assertIn("damaged", label(app.screen))
                await pilot.press("escape")
                await pilot.pause()
                self.assertIsInstance(app.screen, MenuScreen)
        self.assertEqual(contacts.CONTACT_FILE.read_text(), "{broken")

    def test_a_nickname_keeps_its_colour_but_loses_links_and_click_actions(self):
        self.assertEqual([s.style for s in render("[red]bob[/red]").spans], ["red"])
        for hostile in ("[@click=app.quit]bob[/]", "[b @click=app.bell]bob", "[link='http://evil.example']bob[/]"):
            c = render(hostile)
            self.assertEqual(c.plain, "bob")
            self.assertEqual(c.spans, [])
        self.assertEqual(render("[/]").plain, "[/]")   # broken tag: plain text


if __name__ == "__main__":
    unittest.main()
