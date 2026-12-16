import os
from pathlib import Path

# GLADE_HOME overrides the data folder (used by tests so they never touch real keys).
KEY_PATH = Path(os.environ.get("GLADE_HOME") or Path.home() / ".local" / "share" / "glade")
