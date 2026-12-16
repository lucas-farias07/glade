"""App settings in one small file, `settings.json` in the data folder (mode 0600).

    {"rns": true, "local": true, "node": "", "listen": false, "listen_port": 4965}

`rns`: false = RNS is never started and messages stay pending; true = RNS runs with the
local network only (docs/04-networks-and-relaying.md). `local`: false drops the local
network interface too (no TUI/CLI control; for tests and internet-only setups).
Internet mode, off by default (docs/08-internet-mode.md), only matters when `rns` is true:
`node` = "host:port" of a shared Reticulum node to connect to (empty = none),
`listen` = also accept connections from friends on TCP port `listen_port`.
Unknown or broken values fall back to the defaults, so a hand-edited file cannot crash
the app. Changes apply the next time the app starts, because RNS can start only once
per process.
"""
import ipaddress
import json
import os
import re

from glade.config import KEY_PATH

SETTINGS_FILE = KEY_PATH / "settings.json"
DEFAULT_PORT = 4965   # Reticulum's usual TCP port for shared nodes
DEFAULTS = {"rns": True, "local": True, "node": "", "listen": False, "listen_port": DEFAULT_PORT}
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$")


def load() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        if type(data.get(key)) is type(default):   # exact: True is not a port
            out[key] = data[key]
    if not _valid_node(out["node"]) and out["node"]:   # a bad hand-edited value is ignored,
        out["node"] = DEFAULTS["node"]                  # never fed to RNS's config file
    if not 1 <= out["listen_port"] <= 65535:
        out["listen_port"] = DEFAULT_PORT
    return out


def _valid_node(text: str) -> bool:
    try:
        parse_node(text)
        return True
    except ValueError:
        return False


def parse_port(text: str) -> int:
    """A TCP port from user input. Raises ValueError with a message for the user."""
    try:
        port = int(text.strip())
    except ValueError:
        raise ValueError("Port must be a number.") from None
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return port


def parse_node(text: str) -> str:
    """Validate "host:port" (hostname, IPv4, or [IPv6]) and return it in a clean form.
    Strict on purpose: the value goes into a generated config file."""
    text = text.strip()
    host, sep, port = text.rpartition(":")
    if not sep or not host:
        raise ValueError("Use host:port, for example node.example.org:4965.")
    port = parse_port(port)
    if host.startswith("[") and host.endswith("]"):
        try:
            ipaddress.IPv6Address(host[1:-1])
        except ValueError:
            raise ValueError("Not a valid IPv6 address.") from None
    elif not _HOST.match(host) or len(host) > 253:
        raise ValueError("Host may only have letters, digits, dots and hyphens.")
    return f"{host}:{port}"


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


def set_node(text: str) -> str:
    """Save the shared node to connect to ("" clears it). Returns what was saved."""
    node = parse_node(text) if text.strip() else ""
    save(node=node)
    return node


def set_listen(on: bool, port: str | int = "") -> None:
    save(listen=on, **({"listen_port": parse_port(str(port))} if str(port).strip() else {}))
