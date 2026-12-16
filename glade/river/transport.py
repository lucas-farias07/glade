"""What every network (Wi-Fi/RNS now, BLE and LoRa later) must offer the Forager.

A transport only moves opaque packet bytes (see glade/_mycel/packet.py). It never
looks inside them, and it knows peers only by their 32-byte Ed25519 public key.
"""
from abc import ABC, abstractmethod
from typing import Callable

PacketCallback = Callable[[bytes], None]
PeerCallback = Callable[[bytes], None]
ResultCallback = Callable[[bool], None]


class Transport(ABC):
    max_packet: int  # biggest packet (bytes) this network can carry in one piece

    @abstractmethod
    def start(self) -> None:
        """Join the network and let others know we are here."""

    @abstractmethod
    def stop(self) -> None:
        """Leave the network. Nothing is delivered to callbacks afterwards."""

    @abstractmethod
    def send(self, packet_bytes: bytes, destination: bytes,
             on_result: ResultCallback | None = None) -> None:
        """Send `packet_bytes` to the user whose Ed25519 public key is `destination`.

        Never blocks waiting for the answer and never raises for network trouble.
        `on_result(True)` is called once when the receiving device acknowledged the
        packet, `on_result(False)` once when it could not be sent or no ack came.
        It may run before `send` returns, and from another thread.
        """

    def on_packet(self, callback: PacketCallback) -> None:
        """`callback(packet_bytes)` for every packet that arrives (any thread)."""
        self._packet_cb = callback

    def on_peer(self, callback: PeerCallback) -> None:
        """`callback(key)` when a peer says "I'm here" (an announce), so queued
        packets for that peer can be tried again right away (any thread)."""
        self._peer_cb = callback

    _packet_cb: PacketCallback | None = None
    _peer_cb: PeerCallback | None = None

    def _deliver(self, packet_bytes: bytes) -> None:
        if self._packet_cb:
            self._packet_cb(packet_bytes)

    def _peer_seen(self, key: bytes) -> None:
        if self._peer_cb:
            self._peer_cb(key)
