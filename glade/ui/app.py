from textual.app import App

from glade._mycel.identity import IDENTITY_FILE
from glade.ui.screens import LoginScreen, SetupScreen


class GladeApp(App):
    TITLE = "glade"
    CSS_PATH = "theme.tcss"

    def on_mount(self) -> None:
        self.push_screen(LoginScreen() if IDENTITY_FILE.exists() else SetupScreen())
