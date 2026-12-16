from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Label, ListItem, ListView

from glade._mycel.contacts import load_contacts
from glade.forest.forager import Forager
from glade.ui.nickname import plain, render
from glade.ui.screens.chat import ChatScreen


class PickContactScreen(Screen):
    """Choose who to text. Enter opens the chat."""
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def __init__(self, forager: Forager) -> None:
        super().__init__()
        self.forager = forager

    def compose(self) -> ComposeResult:
        with Vertical(classes="box"):
            yield Label("Text which contact? (Enter to open)")
            yield ListView(id="list")
            yield Label("", id="msg")
            yield Button("Back", id="back")
        yield Footer()

    def on_mount(self) -> None:
        try:
            contacts = load_contacts()
        except ValueError as e:
            self.query_one("#msg", Label).update(plain(str(e)))
            return
        lv = self.query_one("#list", ListView)
        for c in contacts.values():
            item = ListItem(Label(render(c["nickname"])))
            item.contact = c
            lv.append(item)
        lv.index = 0 if contacts else None
        if contacts:
            lv.focus()
        else:
            self.query_one("#msg", Label).update("No contacts yet. Add one first.")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        c = event.item.contact
        self.app.push_screen(ChatScreen(self.forager, c["nickname"], c["key"]))

    def on_button_pressed(self, _: Button.Pressed) -> None:
        self.app.pop_screen()
