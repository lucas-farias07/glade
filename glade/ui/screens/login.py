from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static

from glade._mycel import account, identity
from glade.forest.forager import Forager
from glade.store import StoreError
from glade.ui.constants import BANNER
from glade.ui.nickname import plain
from glade.ui.screens.menu import MenuScreen


class LoginScreen(Screen):
    def compose(self) -> ComposeResult:
        username = self.username = account.read_username()
        with Vertical(classes="box"):
            yield Static(BANNER, classes="banner")
            yield Label(plain(f"<logging in as {username}>"))
            yield Input(placeholder="password (none set: leave empty)" if identity.needs_passphrase() is False
                        else "password", password=True, id="pwd")
            yield Label("", id="msg")
            yield Button("Log in", variant="primary", id="login")

    def on_input_submitted(self, _: Input.Submitted) -> None:
        self.login()

    def on_button_pressed(self, _: Button.Pressed) -> None:
        self.login()

    def login(self) -> None:
        pwd = self.query_one("#pwd", Input).value
        self.query_one("#msg", Label).update("Logging in...")
        self.query_one("#login", Button).disabled = True
        # rns need main thread. no thread.
        self.set_timer(0.05, lambda: self.do_login(pwd))

    def do_login(self, pwd: str) -> None:
        try:
            identity = account.login(pwd)
        except account.LoginError as e:
            self.failed(str(e), e.fatal)
            return
        try:
            forager = self.app.start_forager(identity, self.username)
        except StoreError as e:
            self.failed(str(e), True)
            return
        self.succeeded(forager)

    def failed(self, message: str, fatal: bool = False) -> None:
        self.query_one("#msg", Label).update(plain(message))
        self.query_one("#login", Button).disabled = fatal   # a damaged file: retrying cannot help
        self.query_one("#pwd", Input).value = ""
        self.query_one("#pwd", Input).focus()

    def succeeded(self, forager: Forager) -> None:
        self.app.switch_screen(MenuScreen(self.username, forager))
