from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Label, Static

from glade._mycel import account, qr
from glade._mycel.identity import user_id
from glade.forest.forager import Forager
from glade.ui.constants import BANNER
from glade.ui.nickname import plain
from glade.ui.screens.add_contact import AddContactScreen
from glade.ui.screens.manage_contacts import ManageContactsScreen
from glade.ui.screens.network import NetworkScreen
from glade.ui.screens.pick_contact import PickContactScreen


class MenuScreen(Screen):
    BINDINGS = [Binding("ctrl+c", "app.quit", "Quit", priority=True)]

    def __init__(self, username: str, forager: Forager) -> None:
        super().__init__()
        self.username = username
        self.forager = forager

    def compose(self) -> ComposeResult:
        key = user_id(self.forager.identity).hex()
        art = qr.render(account.my_payload(self.forager.identity, self.username))
        with Vertical(classes="box"):
            yield Static(BANNER, classes="banner")
            yield Label(plain(f"Logged in as {self.username}"))
            yield Label("Your key (public key):")
            yield Static(key, id="key")
            yield Button("Hide QR code", id="toggle-qr")
            with Center(id="qr-wrap"):
                # black on white whatever the theme: a dark-on-dark QR is unreadable to phones
                yield Static(Text(art, style="black on white", no_wrap=True), id="qr")
            yield Button("1. Add contact", id="add", variant="primary")
            yield Button("2. Text contact", id="text")
            yield Button("3. Manage contacts", id="manage")
            yield Button("4. Switch username", id="switch")
            yield Button("5. Network settings", id="network")
            yield Button("Exit", id="exit", variant="error")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "add":
                self.app.push_screen(AddContactScreen())
            case "text":
                self.app.push_screen(PickContactScreen(self.forager))
            case "manage":
                self.app.push_screen(ManageContactsScreen())
            case "network":
                self.app.push_screen(NetworkScreen())
            case "toggle-qr":
                wrap = self.query_one("#qr-wrap")
                wrap.display = not wrap.display
                event.button.label = "Hide QR code" if wrap.display else "Show QR code"
            case "exit":
                self.app.exit()
            case "switch":
                self.app.notify("Not implemented yet.", severity="warning")
