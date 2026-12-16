from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Label, Static

from glade.core.forager_model import Forager
from glade.ui.constants import BANNER
from glade.ui.screens.add_contact import AddContactScreen
from glade.ui.screens.manage_contacts import ManageContactsScreen


class MenuScreen(Screen):
    BINDINGS = [Binding("ctrl+c", "app.quit", "Quit", priority=True)]

    def __init__(self, username: str, forager: Forager) -> None:
        super().__init__()
        self.username = username
        self.forager = forager

    def compose(self) -> ComposeResult:
        key = self.forager.identity.get_public_key().hex()
        with Vertical(classes="box"):
            yield Static(BANNER, classes="banner")
            yield Label(f"Logged in as {self.username}")
            yield Label("Your key (public key):")
            yield Static(key, id="key")
            yield Button("1. Add contact", id="add", variant="primary")
            yield Button("2. Text contact", id="text")
            yield Button("3. Manage contacts", id="manage")
            yield Button("4. Switch username", id="switch")
            yield Button("Exit", id="exit", variant="error")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "add":
                self.app.push_screen(AddContactScreen())
            case "manage":
                self.app.push_screen(ManageContactsScreen())
            case "exit":
                self.app.exit()
            case _:
                self.app.notify("Not implemented yet.", severity="warning")
