import asyncio

from textual.app import App

from glade._mycel.contacts import load_contacts
from glade._mycel.identity import IDENTITY_FILE, fingerprint
from glade.core.basket import Basket
from glade.core.text import printable
from glade.forest import network
from glade.forest.forager import Forager
from glade.ui.nickname import is_markup
from glade.ui.screens import ChatScreen, LoginScreen, SetupScreen


class GladeApp(App):
    TITLE = "glade"
    CSS_PATH = "theme.tcss"

    def __init__(self, transports=None) -> None:
        """`transports(identity)` returns the transports to run. Tests pass a fake one."""
        super().__init__()
        self._make_transports = transports or network.default_transports
        self.forager: Forager | None = None

    def on_mount(self) -> None:
        self._loop = asyncio.get_running_loop()
        self.push_screen(LoginScreen() if IDENTITY_FILE.exists() else SetupScreen())

    def start_forager(self, identity, username: str) -> Forager:
        """Called by the login screen, on the main thread (RNS needs it)."""
        forager = Forager(identity, username, self._make_transports(identity))   # StoreError: the login screen shows it
        forager.subscribe(self._from_forager)
        forager.start()
        self.forager = forager
        for problem in forager.problems:
            self.notify(problem, severity="error", timeout=10)
        return forager

    def on_unmount(self) -> None:
        if self.forager:
            self.forager.stop()
            self.forager.store.close()

    def _from_forager(self, event: str, b: Basket) -> None:
        # transports call from their own threads: hop onto the UI loop
        self._loop.call_soon_threadsafe(self._basket_event, event, b)

    def _basket_event(self, event: str, b: Basket) -> None:
        screen = self.screen
        if isinstance(screen, ChatScreen) and screen.basket_changed(b):
            return
        if event == "received":
            try:
                names = {c["key"]: c["nickname"] for c in load_contacts().values()}
            except ValueError:   # damaged contacts file
                names = {}
            who = names.get(b.from_addr) or f"unknown {fingerprint(bytes.fromhex(b.from_addr))[:9]}"
            self.notify(f"New message from {printable(who)}", markup=False)
