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
    return [RnsTransport(identity, RNS_DIR)]


def status() -> str:
    """One line for the UI about what the network is set to do."""
    if not settings.rns_enabled():
        return "Network: RNS off. Messages stay pending until you turn it on."
    return "Network: RNS on, this local network only. No servers."
