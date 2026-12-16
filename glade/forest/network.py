"""Which transports to run, decided by the settings. The only place that imports RNS
for the app, so "RNS off" never even loads it."""
from glade._mycel import settings
from glade.config import KEY_PATH
from glade.river.transport import Transport

RNS_DIR = KEY_PATH / "reticulum"


def default_transports(identity) -> list[Transport]:
    if not settings.rns_enabled():
        return []
    from glade.river.rns import RnsTransport
    cfg = settings.load()
    return [RnsTransport(identity, RNS_DIR, node=cfg["node"],
                         listen_port=cfg["listen_port"] if cfg["listen"] else 0,
                         local=cfg["local"])]


RELAY_WARNING = ("Internet mode uses a relay node. The node can see which keys talk to which "
                 "and when, but not the message text (it is signed and encrypted end to end).")


def status() -> str:
    """What the network is set to do, for the UI (several lines)."""
    cfg = settings.load()
    if not cfg["rns"]:
        return "Network: RNS off. Messages stay pending until you turn it on."
    lines = ["Network: RNS on, this local network only. No servers."]
    if cfg["node"] or cfg["listen"]:
        lines = ["Network: RNS on, this local network and the internet mode."]
        if cfg["node"]:
            lines.append(f"Internet: connecting to the node {cfg['node']}.")
        if cfg["listen"]:
            lines.append(f"Internet: hosting a node, friends can connect to this computer on "
                         f"TCP port {cfg['listen_port']}.")
        lines.append(RELAY_WARNING)
    return "\n".join(lines)
