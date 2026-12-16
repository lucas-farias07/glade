import json
from getpass import getuser

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, Label, Static

from glade._mycel.identity import create_identity
from glade.ui.constants import BANNER, MIN_SHORT_PWD, PROFILE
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

    def on_input_submitted(self, _: Input.Submitted) -> None:
        self.create()

    def on_button_pressed(self, _: Button.Pressed) -> None:
        self.create()

    def create(self) -> None:
        msg = self.query_one("#msg", Label)
        username = self.query_one("#user", Input).value.strip() or getuser()
        pwd = self.query_one("#pwd", Input).value
        warning = ""
        if pwd == "":
            pwd = None
            warning = "No passphrase: anyone who copies your key file can act as you."
        else:
            if len(pwd) < MIN_SHORT_PWD:
                warning = ("Short passphrase: protects against casual access, "
                           "not against someone who copies your file.")
            if self.query_one("#pwd2", Input).value != pwd:
                msg.update("They don't match, try again.")
                return
        try:
            create_identity(pwd)
        except ValueError as e:
            msg.update(str(e))
            return
        PROFILE.write_text(json.dumps({"username": username}))
        if warning:
            self.app.notify(warning, severity="warning", timeout=8)
        self.app.switch_screen(LoginScreen())
