from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, Label, Static

from glade._mycel import settings
from glade.forest import network

RESTART = "Takes effect the next time you start Glade."


class NetworkScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        cfg = settings.load()
        with Vertical(classes="box"):
            yield Label("Network settings")
            yield Static("", id="status")
            yield Label("", id="note")
            yield Label("", id="msg")
            yield Button("", id="rns", variant="primary")
            yield Label("Internet mode (off by default). It uses a relay node.")
            yield Input(cfg["node"], placeholder="Node to connect to, host:port (empty = none)",
                        id="node")
            yield Button("Save node", id="save-node")
            yield Input(str(cfg["listen_port"]), placeholder="Port to host a node on", id="port")
            yield Button("", id="listen")
            yield Button("Back", id="back")
        yield Footer()

    def on_mount(self) -> None:
        self.show()

    def show(self, note: str = "", error: str = "") -> None:
        self.query_one("#status", Static).update(network.status())
        self.query_one("#note", Label).update(note)
        self.query_one("#msg", Label).update(error)
        cfg = settings.load()
        self.query_one("#rns", Button).label = "Turn RNS off" if cfg["rns"] else "Turn RNS on"
        self.query_one("#listen", Button).label = ("Stop hosting a node" if cfg["listen"]
                                                   else "Host a node on this computer")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        try:
            match event.button.id:
                case "back":
                    self.app.pop_screen()
                    return
                case "rns":
                    settings.save(rns=not settings.rns_enabled())
                case "save-node":
                    settings.set_node(self.query_one("#node", Input).value)
                case "listen":
                    settings.set_listen(not settings.load()["listen"],
                                        self.query_one("#port", Input).value)
        except ValueError as e:
            self.show(error=str(e))
            return
        self.show(RESTART)
