"""Wi-Fi/LAN transport: carries Glade packets as the payload of Reticulum (RNS) packets.

Every user has one RNS destination "glade.inbox", derived from the user's identity.
Because that identity is built from the Ed25519 key (see _mycel/identity.py), anyone
who knows a contact's 32-byte key can compute the contact's destination.

RNS can run only once per process and installs signal handlers, so `start()` must
run on the main thread (the TUI's event loop and the CLI both are).
"""
import logging
import os
import signal
import threading
from pathlib import Path

import RNS

from glade._mycel import identity as ids
from glade.river.transport import ResultCallback, Transport

log = logging.getLogger(__name__)

APP, ASPECT = "glade", "inbox"
ACK_TIMEOUT = 10.0         # seconds to wait for the receiving device's proof
ANNOUNCE_INTERVAL = 300.0  # seconds between announces ("I'm here"), besides the ones at start
# Seconds between the first announces after start. The local network needs a few seconds to
# find its peers, and an announce sent before that is lost; measured, without these the first
# message to someone who just started took about 18 s (the retry timer) instead of a few.
EARLY_ANNOUNCES = (3.0, 5.0, 10.0)
MAX_PACKET = RNS.Packet.ENCRYPTED_MDU  # 383 with RNS's 500-byte MTU, see docs/03-messages.md

CONFIG = """\
[reticulum]
  enable_transport = No
  share_instance = No
  instance_name = glade

[logging]
  loglevel = 3

[interfaces]
{local}{nodes}"""

LOCAL = """\
  [[Local network]]
    type = AutoInterface
    enabled = yes
    group_id = glade
"""

CLIENT = """\
  [[Internet node]]
    type = TCPClientInterface
    enabled = yes
    target_host = {host}
    target_port = {port}
"""

SERVER = """\
  [[Hosted node]]
    type = TCPServerInterface
    enabled = yes
    listen_ip = 0.0.0.0
    listen_port = {port}
"""


def write_config(configdir: Path, node: str = "", listen_port: int = 0, local: bool = True) -> Path:
    """Generate RNS's config so users never edit one. The default has the local network
    only. `node` ("host:port", already validated by settings) adds a TCP client to a
    shared node, `listen_port` adds a TCP server: the opt-in internet mode. `local=False`
    leaves out the local network interface."""
    configdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    body = ""
    if node:
        host, _, port = node.rpartition(":")
        body += CLIENT.format(host=host.strip("[]"), port=port)
    if listen_port:
        body += SERVER.format(port=listen_port)
    path = configdir / "config"
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(CONFIG.format(local=LOCAL if local else "", nodes=body))
    os.replace(tmp, path)
    return path


def destination_hash(key: bytes) -> bytes:
    """Where packets for the user with this Ed25519 key are addressed."""
    return RNS.Destination.hash(ids.public_identity(key), APP, ASPECT)


def _refuse_to_exit() -> None:
    """Stands in for RNS.panic during start-up, so a port already in use or a missing network
    interface becomes an error the app can show, not a silent kill of the whole process."""
    raise OSError("an RNS interface could not start (port in use, or no usable network); "
                  f"see the log file in {RNS.logfile or 'the reticulum folder'}")


class _Birdsong:
    """Announce handler: someone nearby said 'I'm here'."""
    aspect_filter = f"{APP}.{ASPECT}"

    def __init__(self, callback):
        self.callback = callback

    def received_announce(self, destination_hash, announced_identity, app_data):
        self.callback(announced_identity.sig_pub_bytes)


class RnsTransport(Transport):
    max_packet = MAX_PACKET

    def __init__(self, identity, configdir: Path, node: str = "", listen_port: int = 0,
                 local: bool = True, announce_interval: float = ANNOUNCE_INTERVAL,
                 early_announces: tuple = EARLY_ANNOUNCES) -> None:
        self._identity = identity
        self._configdir = Path(configdir)
        self._node = node
        self._listen_port = listen_port
        self._local = local
        self._interval = announce_interval
        self._early = list(early_announces)
        self._me = ids.user_id(identity)
        self._running = False
        self._stop = threading.Event()
        self._handler = None
        self._inbox = None

    def start(self) -> None:
        write_config(self._configdir, self._node, self._listen_port, self._local)
        sigint = signal.getsignal(signal.SIGINT)
        panic = RNS.panic
        RNS.panic = _refuse_to_exit   # RNS calls os._exit(255) when an interface cannot be created
        try:
            RNS.Reticulum(configdir=str(self._configdir), loglevel=RNS.LOG_WARNING,
                          logdest=RNS.LOG_FILE)   # a log on stdout would wreck the TUI
        finally:
            RNS.panic = panic
            signal.signal(signal.SIGINT, sigint)  # RNS would os._exit() on Ctrl+C

        self._inbox = RNS.Destination(self._identity, RNS.Destination.IN,
                                      RNS.Destination.SINGLE, APP, ASPECT)
        self._inbox.set_proof_strategy(RNS.Destination.PROVE_ALL)  # this is the ack
        self._inbox.set_packet_callback(self._received)
        self._handler = _Birdsong(self._heard)
        RNS.Transport.register_announce_handler(self._handler)

        self._running = True
        self._stop.clear()
        self._inbox.announce()
        threading.Thread(target=self._announce_loop, daemon=True, name="glade-announce").start()

    def stop(self) -> None:
        # No RNS.Reticulum.exit_handler() here: it redirects stdout and RNS cannot be
        # started twice in one process anyway. RNS cleans up through atexit.
        self._running = False
        self._stop.set()
        if self._handler:
            RNS.Transport.deregister_announce_handler(self._handler)
        if self._inbox:
            RNS.Transport.deregister_destination(self._inbox)

    def send(self, packet_bytes: bytes, destination: bytes,
             on_result: ResultCallback | None = None) -> None:
        done = threading.Event()   # report once, whichever of proof/timeout/failure comes first

        def report(ok: bool) -> None:
            if on_result and not done.is_set():
                done.set()
                on_result(ok)

        try:
            dest = RNS.Destination(ids.public_identity(destination), RNS.Destination.OUT,
                                   RNS.Destination.SINGLE, APP, ASPECT)
            receipt = RNS.Packet(dest, packet_bytes).send()
        except Exception as e:   # e.g. packet over the MTU: a failed send, never a crash
            log.debug("rns send failed: %s", e)
            receipt = False
        if not receipt:
            report(False)
            return
        receipt.set_timeout(ACK_TIMEOUT)
        receipt.set_delivery_callback(lambda _: report(True))
        receipt.set_timeout_callback(lambda _: report(False))

    def _received(self, data: bytes, packet) -> None:
        if self._running:
            self._deliver(bytes(data))

    def _heard(self, key: bytes) -> None:
        if self._running and key != self._me:
            self._peer_seen(key)

    def _announce_loop(self) -> None:
        waits = list(self._early)
        while not self._stop.wait(waits.pop(0) if waits else self._interval):
            try:
                self._inbox.announce()
            except Exception as e:
                log.debug("announce failed: %s", e)
