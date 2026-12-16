from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, Label, Static

from glade._mycel.identity import fingerprint
from glade.core.basket import Basket
from glade.core.text import printable
from glade.forest import view
from glade.forest.forager import Forager
from glade.ui.nickname import render

SHOWN = 100  # most recent messages drawn


class ChatScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def __init__(self, forager: Forager, nickname: str, key_hex: str) -> None:
        super().__init__()
        self.forager = forager
        self.nickname = nickname
        self.key_hex = key_hex
        self.key = bytes.fromhex(key_hex)

    def compose(self) -> ComposeResult:
        with Vertical(classes="box wide"):
            yield Label(render(self.nickname), id="title")
            yield Static(f"fingerprint: {fingerprint(self.key)}", id="fingerprint")
            with VerticalScroll(id="messages"):
                yield Static("", id="log")
            yield Label(view.NO_NETWORK if not self.forager.transports else "", id="offline")
            yield Label("", id="msg")
            yield Input(placeholder="Type a message and press Enter", id="text")
            yield Label("", id="count")
            yield Button("Back", id="back")
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_log()
        self.count()
        self.query_one("#text", Input).focus()

    # --- what is shown

    def refresh_log(self) -> None:
        me = self.forager.me_hex
        text = Text(no_wrap=False)
        for b in self.forager.history(self.key)[-SHOWN:]:
            if len(text):
                text.append("\n")
            who = "you" if view.mine(b, me) else self.nickname
            text.append(f"{who}: ", style="bold")
            text.append(printable(b.msg))
            text.append("\n  " + view.times(b, me), style="dim")
        self.query_one("#log", Static).update(text)
        self.query_one("#messages", VerticalScroll).scroll_end(animate=False)

    def count(self) -> None:
        size = len(self.query_one("#text", Input).value.encode())
        limit = self.forager.max_text_bytes
        counter = self.query_one("#count", Label)
        counter.update(f"{size}/{limit} bytes")
        counter.set_class(size > limit, "over")

    def basket_changed(self, b: Basket) -> bool:
        """Called by the app for every Forager event. True if it belongs to this chat."""
        if self.key_hex not in (b.from_addr, b.to_addr):
            return False
        self.refresh_log()
        return True

    # --- what the user does

    def on_input_changed(self, event: Input.Changed) -> None:
        self.count()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        msg = self.query_one("#msg", Label)
        try:
            self.forager.send(self.key, event.value)
        except ValueError as e:      # empty, or MessageTooLong
            msg.update(str(e))
            return
        msg.update("")
        event.input.value = ""
        self.refresh_log()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.app.pop_screen()
