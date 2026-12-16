"""The Forager: glue between identity, store and transports. Both front-ends use it.

Outgoing: seal -> store as PENDING -> send -> SENT on ack, TO_RETRY on failure, then
retry with backoff. Incoming: parse -> verify -> dedup -> open -> store -> tell the UI.
Callbacks from a transport may arrive on any thread; everything shared lives in the
(thread-safe) Store.
"""
import logging
import sqlite3
import threading
import time
from datetime import datetime
from typing import Callable

from glade._mycel import packet
from glade.core.basket import Basket, BasketState
from glade.river.transport import Transport
from glade.store import Store

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 8       # automatic attempts before waiting for the contact to announce again
BACKOFF_BASE = 15.0    # seconds before the 2nd attempt, doubling each time...
BACKOFF_CAP = 300.0    # ...up to this
TICK = 5.0             # how often the retry timer looks at the pending queue

# Largest packet RNS carries (see docs/03-messages.md). Used when no network is on, so a
# message queued now still fits when one comes up.
DEFAULT_MAX_PACKET = 383

Listener = Callable[[str, Basket], None]   # ("received" | "updated", basket)


class MessageTooLong(ValueError):
    pass


def backoff(attempt: int) -> float:
    """Seconds to wait after the `attempt`-th attempt (1-based) before the next one."""
    return min(BACKOFF_BASE * 2 ** (attempt - 1), BACKOFF_CAP)


def gave_up(b: Basket) -> bool:
    return b.state == BasketState.TO_RETRY and b.attempt >= MAX_ATTEMPTS


class Forager:
    def __init__(self, identity, name, transports: list[Transport] | None = None,
                 store: Store | None = None, clock: Callable[[], float] = time.time,
                 tick_every: float | None = TICK) -> None:
        self.identity = identity
        self.name = name
        self.transports = list(transports or [])
        self.store = store or Store()
        self._clock = clock
        self._tick_every = tick_every
        self._seed = identity.sig_prv_bytes
        self.me = identity.sig_pub_bytes
        self.me_hex = self.me.hex()
        self._listeners: list[Listener] = []
        self._stop = threading.Event()
        self._started = False
        self._thread: threading.Thread | None = None
        self.problems: list[str] = []   # transports that failed to start, for the UI

    # --- lifecycle

    def start(self) -> None:
        """Start every transport (RNS needs the main thread) and the retry timer."""
        if self._started:
            return
        self._started = True
        self._stop.clear()
        self.store.reset_attempts()   # a new run starts with a fresh retry budget
        for t in list(self.transports):
            t.on_packet(self.receive)
            t.on_peer(self._peer_back)
            try:
                t.start()
            except Exception as e:   # e.g. RNS cannot bind: the app still works, offline
                log.exception("transport %s failed to start", type(t).__name__)
                self.problems.append(f"{type(t).__name__} could not start: {e}")
                self.transports.remove(t)
        if self._tick_every:
            self._thread = threading.Thread(target=self._ticker, daemon=True, name="glade-retry")
            self._thread.start()
        self.tick()

    def stop(self) -> None:
        self._stop.set()
        self._started = False
        for t in self.transports:
            t.stop()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)   # a tick must not run against a closed store
        self._thread = None

    def _ticker(self) -> None:
        while not self._stop.wait(self._tick_every):
            try:
                self.tick()
            except Exception:
                log.exception("retry tick failed")

    # --- limits

    @property
    def max_text_bytes(self) -> int:
        """Longest message (UTF-8 bytes) that fits one packet on every network we use."""
        smallest = min([DEFAULT_MAX_PACKET, *(t.max_packet for t in self.transports)])
        return max(0, smallest - packet.MIN_LEN)

    # --- UI notifications

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call `listener(event, basket)` on new messages and state changes (any thread).
        Returns the function that unsubscribes."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener) if listener in self._listeners else None

    def _notify(self, event: str, b: Basket | None) -> None:
        if b is None:
            return
        for fn in list(self._listeners):
            try:
                fn(event, b)
            except Exception:
                log.exception("listener failed")

    # --- outgoing

    def send(self, to: bytes, text: str) -> Basket:
        """Seal `text` for the contact with Ed25519 key `to`, queue it and try to send.
        Raises ValueError (empty) or MessageTooLong. Returns the basket."""
        if not text.strip():
            raise ValueError("Message is empty.")
        try:
            size = len(text.encode())
        except UnicodeEncodeError:   # a lone surrogate (broken paste): not text we can send
            raise ValueError("Message has characters that cannot be sent.") from None
        if size > self.max_text_bytes:
            raise MessageTooLong(f"Message too long: {size} of {self.max_text_bytes} bytes.")
        p = packet.seal(self._seed, to, text)
        b = Basket(p.id, self.me_hex, to.hex(), text, datetime.fromtimestamp(p.sent_ms / 1000),
                   BasketState.PENDING)
        try:
            self.store.add_outgoing(b, p.to_bytes())
        except sqlite3.Error as e:   # disk full, database locked...: nothing was queued
            raise ValueError(f"Could not save the message, it was not sent: {e}.") from None
        self._notify("updated", b)
        self._attempt(b.id, p.to_bytes(), to)
        return self.store.get(b.id)

    def _attempt(self, id: bytes, raw: bytes, to: bytes) -> None:
        if not self.transports:   # no network is on: stays pending, nothing is "tried"
            return
        self.store.start_attempt(id, datetime.fromtimestamp(self._clock()))
        for t in self.transports:
            try:
                t.send(raw, to, lambda ok, id=id: self._result(id, ok))
            except Exception:   # the contract says send never raises; a bad transport must not break the others or the caller
                log.exception("transport %s failed to send", type(t).__name__)

    def _result(self, id: bytes, ok: bool) -> None:
        now = datetime.fromtimestamp(self._clock())
        changed = self.store.mark_sent(id, now) if ok else self.store.mark_failed(id)
        if changed:
            self._notify("updated", self.store.get(id))

    def tick(self) -> None:
        """Retry what is due: unsent baskets whose backoff has passed. Safe to call often."""
        now = self._clock()
        for b, raw in self.store.unsent():
            last = b.last_attempt_at.timestamp() if b.last_attempt_at else None
            if b.attempt >= MAX_ATTEMPTS:
                # All attempts used. A network that never answers leaves the last one PENDING:
                # after one more backoff window count it as failed, so the UI shows "failed".
                if b.state == BasketState.PENDING and now >= last + backoff(b.attempt):
                    self._result(b.id, False)
                continue
            if b.attempt == 0 or now >= last + backoff(b.attempt):
                self._attempt(b.id, raw, bytes.fromhex(b.to_addr))

    def _peer_back(self, key: bytes) -> None:
        """A contact announced: they are online, so try everything waiting for them now."""
        peer = key.hex()
        self.store.reset_attempts(peer)
        for b, raw in self.store.unsent():
            if b.to_addr == peer:
                self._attempt(b.id, raw, key)

    # --- incoming

    def receive(self, raw: bytes) -> None:
        """A packet came from a transport. Anything wrong with it is dropped silently."""
        try:
            p = packet.parse(raw)
            if not packet.verify(p):
                return log.debug("dropped %s: bad signature", raw[:8].hex())
            if p.sender == self.me or self.store.is_seen(p.id):
                return log.debug("dropped %s: own or duplicate", p.id.hex())
            text = packet.open_packet(self._seed, p)
            now = datetime.fromtimestamp(self._clock())
            b = Basket(p.id, p.sender.hex(), self.me_hex, text,
                       datetime.fromtimestamp(p.sent_ms / 1000), BasketState.RECEIVED,
                       received_at=now)
        except (ValueError, OverflowError, OSError) as e:   # parse, not for us, absurd time
            return log.debug("dropped packet: %s", e)
        if self.store.add_incoming(b, now):
            self._notify("received", b)

    # --- reading

    def history(self, contact: bytes) -> list[Basket]:
        return self.store.conversation(self.me_hex, contact.hex())
