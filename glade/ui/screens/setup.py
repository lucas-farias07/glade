from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static

from glade._mycel import account
from glade.ui.constants import BANNER
from glade.ui.screens.login import LoginScreen


class SetupScreen(Screen):
    def compose(self) -> ComposeResult:
        with Vertical(classes="box"):
            yield Static(BANNER, classes="banner")
            yield Label("First time here, let's create your identity")
            yield Input(placeholder="username (empty = device name)", id="user")
            yield Input(placeholder="passphrase (empty = none)", password=True, id="pwd")
            yield Input(placeholder="repeat passphrase", password=True, id="pwd2")
            yield Label("", id="msg")
            yield Button("Create identity", variant="primary", id="create")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        # Enter in the username box must not create the identity: it would skip the passphrase
        # for ever. Enter moves on; an empty passphrase ("none") or the repeat box finishes.
        if event.input.id == "user" or (event.input.id == "pwd" and event.value):
            self.focus_next()
        else:
            self.create()

    def on_button_pressed(self, _: Button.Pressed) -> None:
        self.create()

    def create(self) -> None:
        msg = self.query_one("#msg", Label)
        try:
            warning = account.setup(
                self.query_one("#user", Input).value,
                self.query_one("#pwd", Input).value,
                self.query_one("#pwd2", Input).value,
            )
        except ValueError as e:
            msg.update(str(e))
            return
        if warning:
            self.app.notify(warning, severity="warning", timeout=8)
        self.app.switch_screen(LoginScreen())
