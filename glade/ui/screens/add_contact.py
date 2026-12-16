from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, Label

from glade._mycel import account
from glade.ui.nickname import is_markup


class AddContactScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="box"):
            yield Label("Add contact")
            yield Input(placeholder="Contact key or glade: link", id="key")
            yield Input(placeholder="Nickname (optional if the link has one)", id="nick")
            yield Label("", id="msg")
            yield Button("Add", variant="primary", id="add")
            yield Button("Back", id="back")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "back":
            self.app.pop_screen()
        else:
            self.submit()

    def on_input_submitted(self, _: Input.Submitted) -> None:
        self.submit()

    def submit(self) -> None:
        key = self.query_one("#key", Input).value
        nick = self.query_one("#nick", Input).value
        try:
            nick = account.add_friend(key, nick)
        except ValueError as e:
            self.query_one("#msg", Label).update(str(e))
            return
        self.app.notify(f"Added {nick}", markup=is_markup(nick))
        self.app.pop_screen()
