"""App settings in one small file, `settings.json` in the data folder (mode 0600).

    {"rns": true}

`rns`: false = RNS is never started and messages stay pending; true = RNS runs with the
local network only (docs/04-networks-and-relaying.md). Unknown or broken values fall
back to the defaults, so a hand-edited file cannot crash the app. Changes apply the next
time the app starts, because RNS can start only once per process.
"""
import json
import os

from glade.config import KEY_PATH

SETTINGS_FILE = KEY_PATH / "settings.json"
DEFAULTS = {"rns": True}


def load() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        if isinstance(data.get(key), type(default)):
            out[key] = data[key]
    return out


def save(**changes) -> dict:
    data = {**load(), **changes}
    SETTINGS_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, SETTINGS_FILE)
    return data


def rns_enabled() -> bool:
    return load()["rns"]
