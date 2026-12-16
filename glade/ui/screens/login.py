import json

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static

from glade.core.forager_model import Forager
from glade.ui.constants import BANNER, PROFILE
from glade.ui.screens.menu import MenuScreen


class LoginScreen(Screen):
    def compose(self) -> ComposeResult:
        username = json.loads(PROFILE.read_text())["username"]
        self.username = username
        with Vertical(classes="box"):
            yield Static(BANNER, classes="banner")
            yield Label(f"<logging in as {username}>")
            yield Input(placeholder="password", password=True, id="pwd")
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
            forager = Forager(None, None, name=self.username, pwd=pwd)
        except ValueError:
            self.failed()
            return
        self.succeeded(forager)

    def failed(self) -> None:
        self.query_one("#msg", Label).update("Password incorrect or error in decrypting.")
        self.query_one("#login", Button).disabled = False
        self.query_one("#pwd", Input).value = ""
        self.query_one("#pwd", Input).focus()

    def succeeded(self, forager: Forager) -> None:
        self.app.switch_screen(MenuScreen(self.username, forager))
