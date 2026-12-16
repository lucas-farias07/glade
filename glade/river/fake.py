"""In-memory network for tests: endpoints reach each other directly, and any of them
can be taken offline. Delivery is synchronous (the receiver's callback runs inside
`send`), so tests need no sleeping. Not used by the app itself."""
from glade.river.transport import ResultCallback, Transport


class FakeNetwork:
    def __init__(self, max_packet: int = 383) -> None:
        self.max_packet = max_packet
        self.endpoints: dict[bytes, "FakeTransport"] = {}
        self.copies = 1          # how many times each packet is delivered (2 = duplicates)
        self.log: list[tuple[bytes, bytes, bytes]] = []   # (from key, to key, packet bytes)

    def endpoint(self, key: bytes) -> "FakeTransport":
        t = FakeTransport(self, key)
        self.endpoints[key] = t
        return t


class FakeTransport(Transport):
    def __init__(self, network: FakeNetwork, key: bytes) -> None:
        self.network = network
        self.key = key
        self.max_packet = network.max_packet
        self.online = False   # becomes True on start()
        self.sent = 0

    def start(self) -> None:
        self.go_online()

    def stop(self) -> None:
        self.online = False

    def go_online(self) -> None:
        """Come (back) online and announce to everyone else, like RNS does."""
        self.online = True
        for other in list(self.network.endpoints.values()):
            if other is not self and other.online:
                other._peer_seen(self.key)

    def go_offline(self) -> None:
        self.online = False

    def send(self, packet_bytes: bytes, destination: bytes,
             on_result: ResultCallback | None = None) -> None:
        self.sent += 1
        target = self.network.endpoints.get(destination)
        ok = (self.online and target is not None and target.online
              and len(packet_bytes) <= self.max_packet)
        if ok:
            self.network.log.append((self.key, destination, packet_bytes))
            for _ in range(self.network.copies):
                target._deliver(packet_bytes)
        if on_result:
            on_result(ok)

    def inject(self, packet_bytes: bytes) -> None:
        """Hand a raw packet to this endpoint as if it came from the network."""
        self._deliver(packet_bytes)
