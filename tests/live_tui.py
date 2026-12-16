"""Starts the real TUI with real RNS in a throwaway GLADE_HOME (not a unittest; used by
test_rns_live). Prints what it saw, one `key: value` per line."""
import asyncio
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if not os.environ.get("GLADE_HOME"):
    sys.exit("live_tui.py needs GLADE_HOME set to a throwaway folder")

from textual.widgets import Input  # noqa: E402

from glade._mycel import account, settings  # noqa: E402
from glade.ui import GladeApp  # noqa: E402


async def main() -> None:
    account.setup("tui", "", "")
    settings.save(local=False, listen=True, listen_port=int(sys.argv[1]))
    app = GladeApp()
    async with app.run_test(size=(100, 60)) as pilot:
        app.screen.query_one("#pwd", Input).value = ""
        await pilot.click("#login")
        await pilot.pause(2.0)   # login runs on a timer, RNS starts inside it
        import RNS
        f = app.forager
        print("screen:", type(app.screen).__name__)
        print("problems:", f.problems)
        print("thread:", threading.current_thread().name)
        print("interfaces:", [type(i).__name__ for i in RNS.Transport.interfaces])
    print("running after exit:", f.transports[0]._running)


asyncio.run(main())
