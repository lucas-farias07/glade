from dataclasses import dataclass
from datetime import datetime
from enum import Enum

class BasketState(Enum):
    SENT = 0
    PENDING = 1
    TO_RETRY = 2
    RECEIVED = 3  # a basket someone sent to us

@dataclass
class Basket:
    id: bytes  # packet id: first 8 bytes of SHA-256 over the signed packet (see _mycel/packet.py)
    from_addr: str
    to_addr: str
    msg: str
    sent_at: datetime
    state: BasketState
    received_at: datetime | None = None
    delivered_at: datetime | None = None
    attempt: int = 0
    last_attempt_at: datetime | None = None
