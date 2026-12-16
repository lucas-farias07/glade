"""Runs the real Textual app headlessly with the pilot."""
import asyncio
import unittest

from textual.widgets import Button, Input, Label, Static

from glade._mycel import account, contacts, identity, payload, qr, settings
from glade.ui import GladeApp
from glade.ui.screens import AddContactScreen, LoginScreen, MenuScreen, NetworkScreen, SetupScreen
from tests import FreshHome, instant_buttons, press, pubkey

SIZE = (100, 80)


def label(screen, id_="#msg") -> str:
    return str(screen.query_one(id_, Label).render())


async def log_in(pilot, pwd=""):
    screen = pilot.app.screen
    screen.query_one("#pwd", Input).value = pwd
    await press(pilot, "#login")
    await pilot.pause(0.1)  # login runs on a 50 ms timer


class TuiTest(FreshHome, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)      # debug mode records a stack per callback: slow
        self.enterContext(instant_buttons())

    async def test_first_run_to_menu_with_qr_then_add_contacts(self):
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            self.assertIsInstance(app.screen, SetupScreen)
            app.screen.query_one("#user", Input).value = "bob"
            await press(pilot, "#create")
            self.assertIsInstance(app.screen, LoginScreen)
            await log_in(pilot)
            menu = app.screen
            self.assertIsInstance(menu, MenuScreen)

            # the text key is the 32-byte Ed25519 key, and the QR carries the same key
            ident = identity.load_identity(None)
            key_hex = identity.user_id(ident).hex()
            self.assertEqual(str(menu.query_one("#key", Static).render()), key_hex)
            qr_widget = menu.query_one("#qr", Static)
            self.assertEqual(str(qr_widget.render()), qr.render(account.my_payload(ident, "bob")))

            # QR cells are painted black on white whatever the theme
            strips = qr_widget.render_lines(qr_widget.size.region)
            styles = {(s.style.color.name, s.style.bgcolor.name)
                      for strip in strips for s in strip if s.text.strip("▀▄█ ") == ""}
            self.assertEqual(styles, {("#000000", "#ffffff")})

            # add contact: bad key, then URI with nickname from the link, then a bare key
            await press(pilot, "#add")
            add = app.screen
            self.assertIsInstance(add, AddContactScreen)
            add.query_one("#key", Input).value = "abc"
            await press(pilot, "#add")
            self.assertIn("hex", label(add))  # "Key must be hex."  (odd length)
            friend, other = pubkey(), pubkey()
            add.query_one("#key", Input).value = payload.encode(friend, "carol")
            await press(pilot, "#add")
            self.assertIsInstance(app.screen, MenuScreen)

            await press(pilot, "#add")
            add = app.screen
            add.query_one("#key", Input).value = other.hex()
            await press(pilot, "#add")
            self.assertIn("required", label(add))   # bare key without nickname
            add.query_one("#nick", Input).value = "carol"
            await press(pilot, "#add")
            self.assertIn("already exists", label(add))
            add.query_one("#nick", Input).value = "dave"
            await press(pilot, "#add")

        got = {c["nickname"]: c["key"] for c in contacts.load_contacts().values()}
        self.assertEqual(got, {"carol": friend.hex(), "dave": other.hex()})

    async def test_menu_is_scrollable_on_a_small_terminal(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await log_in(pilot)
            menu = app.screen
            self.assertIsInstance(menu, MenuScreen)
            self.assertTrue(menu.show_vertical_scrollbar or menu.max_scroll_y > 0)

    async def test_qr_is_centered_and_can_be_hidden(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot)
            menu = app.screen
            qr_w, box = menu.query_one("#qr"), menu.query_one(".box")
            left = qr_w.region.x - (box.region.x + 3)           # border 1 + padding 2
            right = (box.region.right - 3) - qr_w.region.right
            self.assertLessEqual(abs(left - right), 1)
            self.assertGreater(left, 0)

            await press(pilot, "#toggle-qr")
            self.assertFalse(menu.query_one("#qr-wrap").display)
            self.assertEqual(str(menu.query_one("#toggle-qr", Button).label), "Show QR code")
            await pilot.pause(0.05)
            await press(pilot, "#toggle-qr")
            self.assertTrue(menu.query_one("#qr-wrap").display)
            self.assertEqual(str(menu.query_one("#toggle-qr", Button).label), "Hide QR code")

    async def test_wrong_passphrase_shows_a_message(self):
        account.setup("bob", "secret1", "secret1")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            self.assertIsInstance(app.screen, LoginScreen)
            for bad in ("wrong", ""):   # ValueError and TypeError paths
                await log_in(pilot, bad)
                self.assertIsInstance(app.screen, LoginScreen)
                self.assertIn("incorrect", label(app.screen))
            await log_in(pilot, "secret1")
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_passphrase_for_unencrypted_key_shows_a_message(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            await log_in(pilot, "something")
            self.assertIsInstance(app.screen, LoginScreen)
            self.assertIn("incorrect", label(app.screen))

    async def test_missing_profile_does_not_crash(self):
        account.setup("bob", "", "")
        account.PROFILE.unlink()
        app = GladeApp()
        async with app.run_test(size=SIZE):
            self.assertIsInstance(app.screen, LoginScreen)

    async def test_setup_errors_are_shown(self):
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            app.screen.query_one("#pwd", Input).value = "abcdefgh"
            app.screen.query_one("#pwd2", Input).value = "nope"
            await press(pilot, "#create")
            self.assertIn("match", label(app.screen))
            app.screen.query_one("#pwd", Input).value = "abc"
            app.screen.query_one("#pwd2", Input).value = "abc"
            await press(pilot, "#create")
            self.assertIn("at least 4", label(app.screen))
            self.assertFalse(account.has_identity())


if __name__ == "__main__":
    unittest.main()
