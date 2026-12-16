from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Footer, Input, Label, ListItem, ListView, Static

from glade._mycel.contacts import delete_contact, load_contacts, rename_contact
from glade.ui.nickname import plain, render


class ManageContactsScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Back")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="box"):
            yield Label("Contacts")
            yield ListView(id="list")
            yield Static("", id="detail")
            yield Input(placeholder="New nickname (Enter to save)", id="nick")
            yield Label("", id="msg")
            yield Button("Rename", id="rename")
            yield Button("Delete", id="delete", variant="error")
            yield Button("Back", id="back")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#nick").display = False
        self.reload()

    def reload(self) -> None:
        lv = self.query_one("#list", ListView)
        lv.clear()
        try:
            contacts = load_contacts()
        except ValueError as e:   # damaged file: say so, change nothing
            contacts = {}
            self.contacts = contacts
            lv.index = None
            self.query_one("#msg", Label).update(plain(str(e)))
            for sel in ("#rename", "#delete"):
                self.query_one(sel).disabled = True
            self.query_one("#nick").display = False
            return
        for guid, c in contacts.items():
            item = ListItem(Label(render(c["nickname"])))
            item.guid = guid
            lv.append(item)
        self.contacts = contacts
        lv.index = 0 if contacts else None
        empty = not contacts
        self.query_one("#msg", Label).update("No contacts yet." if empty else "")
        self.query_one("#detail", Static).update("")
        self.query_one("#rename").disabled = empty
        self.query_one("#delete").disabled = empty
        self.query_one("#nick").display = False

    def selected(self) -> str | None:
        item = self.query_one("#list", ListView).highlighted_child
        return item.guid if item else None

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        guid = event.item.guid if event.item else None
        key = self.contacts.get(guid, {}).get("key", "")
        self.query_one("#detail", Static).update(Text(f"key: {key}" if key else ""))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "back":
                self.app.pop_screen()
            case "rename":
                nick = self.query_one("#nick", Input)
                nick.display = True
                nick.focus()
            case "delete":
                guid = self.selected()
                if guid:
                    delete_contact(guid)
                    self.reload()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        guid = self.selected()
        if not guid:
            return
        msg = self.query_one("#msg", Label)
        try:
            ok = rename_contact(guid, event.value)
        except ValueError as e:
            msg.update(str(e))
            return
        if not ok:
            msg.update("Nickname already exists.")
            return
        event.input.value = ""
        self.reload()
