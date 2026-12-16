"""The network settings screen (RNS on and off, internet mode)."""
import asyncio
import unittest

from textual.widgets import Button, Input, Label, Static

from glade._mycel import account, settings
from glade.ui import GladeApp
from glade.ui.screens import MenuScreen, NetworkScreen
from tests import FreshHome, instant_buttons, press
from tests.test_tui import SIZE, label, log_in


class NetworkTuiTest(FreshHome, unittest.IsolatedAsyncioTestCase):
    async def open_network(self, pilot):
        await log_in(pilot)
        await press(pilot, "#network")
        self.assertIsInstance(pilot.app.screen, NetworkScreen)
        return pilot.app.screen

    async def test_network_screen_switches_rns_off_and_on(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.open_network(pilot)
            self.assertIn("RNS off", str(screen.query_one("#status", Static).render()))
            self.assertEqual(str(screen.query_one("#rns", Button).label), "Turn RNS on")
            await press(pilot, "#rns")
            self.assertTrue(settings.rns_enabled())
            self.assertIn("RNS on", str(screen.query_one("#status", Static).render()))
            self.assertIn("next time", label(screen, "#note"))
            self.assertEqual(str(screen.query_one("#rns", Button).label), "Turn RNS off")
            await press(pilot, "#rns")
            self.assertFalse(settings.rns_enabled())
            await press(pilot, "#back")
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_network_screen_internet_mode_is_off_then_opt_in_with_a_warning(self):
        account.setup("bob", "", "")
        app = GladeApp()
        async with app.run_test(size=(100, 120)) as pilot:
            screen = await self.open_network(pilot)
            await press(pilot, "#rns")                  # tests start with RNS off
            status = lambda: str(screen.query_one("#status", Static).render())
            self.assertNotIn("relay node", status())
            self.assertEqual(screen.query_one("#node", Input).value, "")

            screen.query_one("#node", Input).value = "ho st:1"
            await press(pilot, "#save-node")
            self.assertIn("Host may only", label(screen))
            self.assertEqual(settings.load()["node"], "")

            screen.query_one("#node", Input).value = "node.example.org:4965"
            await press(pilot, "#save-node")
            self.assertEqual(settings.load()["node"], "node.example.org:4965")
            self.assertIn("node.example.org:4965", status())
            self.assertIn("can see which keys talk to which", status())
            self.assertIn("next time", label(screen, "#note"))

            screen.query_one("#port", Input).value = "70000"
            await press(pilot, "#listen")
            self.assertIn("between 1 and 65535", label(screen))
            self.assertFalse(settings.load()["listen"])
            screen.query_one("#port", Input).value = "5000"
            await press(pilot, "#listen")
            self.assertEqual((settings.load()["listen"], settings.load()["listen_port"]), (True, 5000))
            self.assertIn("port 5000", status())
            self.assertEqual(str(screen.query_one("#listen", Button).label), "Stop hosting a node")
            await press(pilot, "#listen")
            self.assertFalse(settings.load()["listen"])

            screen.query_one("#node", Input).value = ""
            await press(pilot, "#save-node")
            self.assertEqual(settings.load()["node"], "")
            self.assertNotIn("relay node", status())


if __name__ == "__main__":
    unittest.main()
