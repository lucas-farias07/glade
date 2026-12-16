"""Runs the real Textual app headlessly with the pilot."""
import asyncio
import unittest

from textual.widgets import Button, Input, Label, Static

from glade._mycel import account, contacts, identity, payload, qr, settings
from glade.ui import GladeApp
from glade.ui.screens import AddContactScreen, LoginScreen, MenuScreen, NetworkScreen, SetupScreen
from tests import FreshHome, pubkey

SIZE = (100, 80)


def label(screen, id_="#msg") -> str:
    return str(screen.query_one(id_, Label).render())


async def log_in(pilot, pwd=""):
    screen = pilot.app.screen
    screen.query_one("#pwd", Input).value = pwd
    await pilot.click("#login")
    await pilot.pause(0.3)  # login runs on a 50 ms timer


class TuiTest(FreshHome, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().slow_callback_duration = 10  # silence debug-mode noise

    async def test_first_run_to_menu_with_qr_then_add_contacts(self):
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            self.assertIsInstance(app.screen, SetupScreen)
            app.screen.query_one("#user", Input).value = "bob"
            await pilot.click("#create")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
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
            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            add = app.screen
            self.assertIsInstance(add, AddContactScreen)
            add.query_one("#key", Input).value = "abc"
            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            self.assertIn("hex", label(add))  # "Key must be hex."  (odd length)
            friend, other = pubkey(), pubkey()
            add.query_one("#key", Input).value = payload.encode(friend, "carol")
            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            self.assertIsInstance(app.screen, MenuScreen)

            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            add = app.screen
            add.query_one("#key", Input).value = other.hex()
            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            self.assertIn("required", label(add))   # bare key without nickname
            add.query_one("#nick", Input).value = "carol"
            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            self.assertIn("already exists", label(add))
            add.query_one("#nick", Input).value = "dave"
            await pilot.click("#add")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs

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

            await pilot.click("#toggle-qr")
            await pilot.pause(0.3)
            self.assertFalse(menu.query_one("#qr-wrap").display)
            self.assertEqual(str(menu.query_one("#toggle-qr", Button).label), "Show QR code")
            await pilot.pause(0.3)
            await pilot.click("#toggle-qr")
            await pilot.pause(0.3)
            self.assertTrue(menu.query_one("#qr-wrap").display)
            self.assertEqual(str(menu.query_one("#toggle-qr", Button).label), "Hide QR code")

    async def open_network(self, pilot):
        await log_in(pilot)
        await pilot.click("#network")
        await pilot.pause(0.3)
        self.assertIsInstance(pilot.app.screen, NetworkScreen)
        return pilot.app.screen

    async def test_network_screen_switches_rns_off_and_on(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.open_network(pilot)
            self.assertIn("RNS off", str(screen.query_one("#status", Static).render()))
            self.assertEqual(str(screen.query_one("#rns", Button).label), "Turn RNS on")
            await pilot.click("#rns")
            await pilot.pause(0.3)
            self.assertTrue(settings.rns_enabled())
            self.assertIn("RNS on", str(screen.query_one("#status", Static).render()))
            self.assertIn("next time", label(screen, "#note"))
            self.assertEqual(str(screen.query_one("#rns", Button).label), "Turn RNS off")
            await pilot.click("#rns")
            await pilot.pause(0.3)
            self.assertFalse(settings.rns_enabled())
            await pilot.click("#back")
            await pilot.pause(0.3)
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_network_screen_internet_mode_is_off_then_opt_in_with_a_warning(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=(100, 120)) as pilot:
            screen = await self.open_network(pilot)
            await pilot.click("#rns")                  # tests start with RNS off
            await pilot.pause(0.3)
            status = lambda: str(screen.query_one("#status", Static).render())
            self.assertNotIn("relay node", status())
            self.assertEqual(screen.query_one("#node", Input).value, "")

            screen.query_one("#node", Input).value = "ho st:1"
            await pilot.click("#save-node")
            await pilot.pause(0.3)
            self.assertIn("Host may only", label(screen))
            self.assertEqual(settings.load()["node"], "")

            screen.query_one("#node", Input).value = "node.example.org:4965"
            await pilot.click("#save-node")
            await pilot.pause(0.3)
            self.assertEqual(settings.load()["node"], "node.example.org:4965")
            self.assertIn("node.example.org:4965", status())
            self.assertIn("can see which keys talk to which", status())
            self.assertIn("next time", label(screen, "#note"))

            screen.query_one("#port", Input).value = "70000"
            await pilot.click("#listen")
            await pilot.pause(0.3)
            self.assertIn("between 1 and 65535", label(screen))
            self.assertFalse(settings.load()["listen"])
            screen.query_one("#port", Input).value = "5000"
            await pilot.click("#listen")
            await pilot.pause(0.3)
            self.assertEqual((settings.load()["listen"], settings.load()["listen_port"]), (True, 5000))
            self.assertIn("port 5000", status())
            self.assertEqual(str(screen.query_one("#listen", Button).label), "Stop hosting a node")
            await pilot.click("#listen")
            await pilot.pause(0.3)
            self.assertFalse(settings.load()["listen"])

            screen.query_one("#node", Input).value = ""
            await pilot.click("#save-node")
            await pilot.pause(0.3)
            self.assertEqual(settings.load()["node"], "")
            self.assertNotIn("relay node", status())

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
            await pilot.click("#create")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            self.assertIn("match", label(app.screen))
            app.screen.query_one("#pwd", Input).value = "abc"
            app.screen.query_one("#pwd2", Input).value = "abc"
            await pilot.click("#create")
            await pilot.pause(0.3)  # buttons ignore presses while their 0.2s press effect runs
            self.assertIn("at least 4", label(app.screen))
            self.assertFalse(account.has_identity())


if __name__ == "__main__":
    unittest.main()
