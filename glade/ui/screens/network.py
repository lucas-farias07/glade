from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Label, Static

from glade._mycel import settings
from glade.forest import network

RESTART = "Takes effect the next time you start Glade."


class NetworkScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="box"):
            yield Label("Network settings")
            yield Static("", id="status")
            yield Label("", id="note")
            yield Button("", id="rns", variant="primary")
            yield Button("Back", id="back")
        yield Footer()

    def on_mount(self) -> None:
        self.show()

    def show(self, note: str = "") -> None:
        self.query_one("#status", Static).update(network.status())
        self.query_one("#note", Label).update(note)
        self.query_one("#rns", Button).label = ("Turn RNS off" if settings.rns_enabled()
                                                else "Turn RNS on")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "back":
            self.app.pop_screen()
        else:
            settings.save(rns=not settings.rns_enabled())
            self.show(RESTART)
