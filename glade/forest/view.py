"""How a basket is described to the user. Shared by the TUI and the CLI."""
from datetime import datetime

from glade.core.basket import Basket, BasketState
from glade.forest.forager import MAX_ATTEMPTS, gave_up


NO_NETWORK = ("No network is running (RNS is off, or it could not start): messages wait here "
              "until Glade starts with the network on.")


def clock(dt: datetime, now: datetime | None = None) -> str:
    """HH:MM:SS, with the date when it is not today."""
    now = now or datetime.now()
    return dt.strftime("%H:%M:%S" if dt.date() == now.date() else "%Y-%m-%d %H:%M:%S")


def mine(b: Basket, me_hex: str) -> bool:
    return b.from_addr == me_hex


def marker(b: Basket) -> str:
    """Where one of our own baskets is: pending, retrying, failed or sent. "" if received."""
    if b.state == BasketState.SENT:
        return "sent"
    if b.state == BasketState.RECEIVED:
        return ""
    if gave_up(b):
        return "failed, will retry when they are back"
    if b.attempt > 1 or b.state == BasketState.TO_RETRY:
        return f"retrying ({b.attempt}/{MAX_ATTEMPTS})"
    return "pending"


def times(b: Basket, me_hex: str, now: datetime | None = None) -> str:
    """"sent 12:00:01  delivered 12:00:02  [sent]" for ours, "sent 12:00:03 (their clock)
    received 12:00:04" for theirs. The sent time is whatever clock the sender had."""
    if mine(b, me_hex):
        parts = [f"sent {clock(b.sent_at, now)}"]
        if b.delivered_at:
            parts.append(f"delivered {clock(b.delivered_at, now)}")
        return "  ".join(parts) + f"  [{marker(b)}]"
    parts = [f"sent {clock(b.sent_at, now)} (their clock)"]
    if b.received_at:
        parts.append(f"received {clock(b.received_at, now)}")
    return "  ".join(parts)
