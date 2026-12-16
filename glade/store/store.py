"""SQLite store: baskets (both directions), the outbox of packets still to deliver,
and the IDs of every packet we have already accepted. File mode 0600.

Times are stored as integer milliseconds since the epoch. One lock guards the
connection, because RNS callbacks, the UI and the retry timer use it from threads.
"""
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from glade.config import KEY_PATH
from glade.core.basket import Basket, BasketState

DB_FILE = KEY_PATH / "glade.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS baskets (
    id BLOB PRIMARY KEY,
    from_addr TEXT NOT NULL, to_addr TEXT NOT NULL, msg TEXT NOT NULL,
    sent_ms INTEGER NOT NULL, state INTEGER NOT NULL,
    received_ms INTEGER, delivered_ms INTEGER,
    attempt INTEGER NOT NULL DEFAULT 0, last_attempt_ms INTEGER
);
CREATE INDEX IF NOT EXISTS baskets_from ON baskets(from_addr);
CREATE INDEX IF NOT EXISTS baskets_to ON baskets(to_addr);
CREATE TABLE IF NOT EXISTS outbox (          -- the pending queue: packets not acked yet
    id BLOB PRIMARY KEY REFERENCES baskets(id),
    packet BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS seen (            -- packet ids already accepted (dedup)
    id BLOB PRIMARY KEY,
    seen_ms INTEGER NOT NULL
);
"""
_COLS = ("id, from_addr, to_addr, msg, sent_ms, state, received_ms, delivered_ms, "
         "attempt, last_attempt_ms")


def _dt(ms):
    return None if ms is None else datetime.fromtimestamp(ms / 1000)


def ms(dt: datetime | None):
    return None if dt is None else round(dt.timestamp() * 1000)


def _basket(row) -> Basket:
    id_, frm, to, msg, sent, state, recv, deliv, attempt, last = row
    return Basket(bytes(id_), frm, to, msg, _dt(sent), BasketState(state),
                  _dt(recv), _dt(deliv), attempt, _dt(last))


class StoreError(Exception):
    """The message store cannot be opened (damaged, locked, no permission). The text is for the user."""


class Store:
    def __init__(self, path: Path = None) -> None:
        path = Path(path or DB_FILE)
        try:
            self._open(path)
        except (sqlite3.Error, OSError) as e:
            raise StoreError(f"Cannot open the message store {path}: {getattr(e, 'strerror', None) or e}. "
                             f"If the file is damaged, move it away (the messages in it are lost) "
                             f"and start again.") from e

    def _open(self, path: Path) -> None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        os.chmod(path, 0o600)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        try:
            with self._lock, self._db:
                self._db.executescript(SCHEMA)
        except Exception:   # not a database, locked...: do not leave the file open behind the error
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # --- writing

    def add_outgoing(self, b: Basket, packet: bytes) -> None:
        """Save a new basket and queue its packet for delivery."""
        with self._lock, self._db:
            self._insert(b)
            self._db.execute("INSERT INTO outbox(id, packet) VALUES (?, ?)", (b.id, packet))

    def add_incoming(self, b: Basket, now: datetime) -> bool:
        """Save a received basket. False (and nothing saved) if this id was seen before."""
        with self._lock, self._db:
            cur = self._db.execute("INSERT OR IGNORE INTO seen(id, seen_ms) VALUES (?, ?)",
                                   (b.id, ms(now)))
            if cur.rowcount == 0:
                return False
            self._insert(b)
            return True

    def _insert(self, b: Basket) -> None:
        self._db.execute(
            f"INSERT INTO baskets({_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (b.id, b.from_addr, b.to_addr, b.msg, ms(b.sent_at), b.state.value,
             ms(b.received_at), ms(b.delivered_at), b.attempt, ms(b.last_attempt_at)))

    def start_attempt(self, id: bytes, now: datetime) -> None:
        """One more attempt. Only touches a basket still to deliver (PENDING or TO_RETRY):
        SENT stays SENT and RECEIVED stays RECEIVED."""
        with self._lock, self._db:
            self._db.execute("UPDATE baskets SET attempt = attempt + 1, last_attempt_ms = ?, "
                             "state = ? WHERE id = ? AND state IN (?, ?)",
                             (ms(now), BasketState.PENDING.value, id,
                              BasketState.PENDING.value, BasketState.TO_RETRY.value))

    def mark_sent(self, id: bytes, now: datetime) -> bool:
        """Acked. False if it was already marked (a second ack changes nothing)."""
        with self._lock, self._db:
            cur = self._db.execute("UPDATE baskets SET state = ?, delivered_ms = ? "
                                   "WHERE id = ? AND state IN (?, ?)",
                                   (BasketState.SENT.value, ms(now), id,
                                    BasketState.PENDING.value, BasketState.TO_RETRY.value))
            self._db.execute("DELETE FROM outbox WHERE id = ?", (id,))
            return cur.rowcount == 1

    def mark_failed(self, id: bytes) -> bool:
        """The attempt failed. A basket that was acked meanwhile stays SENT."""
        with self._lock, self._db:
            cur = self._db.execute("UPDATE baskets SET state = ? WHERE id = ? AND state = ?",
                                   (BasketState.TO_RETRY.value, id, BasketState.PENDING.value))
            return cur.rowcount == 1

    def reset_attempts(self, to_addr: str | None = None) -> None:
        """Give every unsent basket (of this contact only, if given) a fresh retry budget."""
        with self._lock, self._db:
            self._db.execute("UPDATE baskets SET attempt = 0 WHERE id IN (SELECT id FROM outbox) "
                             "AND (? IS NULL OR to_addr = ?)", (to_addr, to_addr))

    # --- reading

    def get(self, id: bytes) -> Basket | None:
        with self._lock:
            row = self._db.execute(f"SELECT {_COLS} FROM baskets WHERE id = ?", (id,)).fetchone()
        return _basket(row) if row else None

    def is_seen(self, id: bytes) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM seen WHERE id = ?", (id,)).fetchone() is not None

    def unsent(self) -> list[tuple[Basket, bytes]]:
        """The pending queue, oldest first: (basket, packet bytes) not acked yet."""
        with self._lock:
            rows = self._db.execute(
                f"SELECT {', '.join('b.' + c.strip() for c in _COLS.split(','))}, o.packet "
                "FROM baskets b JOIN outbox o ON o.id = b.id ORDER BY b.sent_ms, b.rowid").fetchall()
        return [(_basket(r[:-1]), bytes(r[-1])) for r in rows]

    def conversation(self, me: str, peer: str) -> list[Basket]:
        """Every basket between `me` and `peer`, oldest first."""
        with self._lock:
            rows = self._db.execute(
                f"SELECT {_COLS} FROM baskets WHERE (from_addr = ? AND to_addr = ?) "
                "OR (from_addr = ? AND to_addr = ?) ORDER BY sent_ms, rowid",
                (me, peer, peer, me)).fetchall()
        return [_basket(r) for r in rows]
