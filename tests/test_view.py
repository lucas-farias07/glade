import unittest
from datetime import datetime, timedelta

from glade._mycel import identity
from glade.core.basket import Basket, BasketState
from glade.forest import view
from glade.forest.forager import MAX_ATTEMPTS
from tests import pubkey

ME, BOB = "aa" * 32, "bb" * 32
NOW = datetime(2026, 5, 6, 12, 0, 10)
T = datetime(2026, 5, 6, 12, 0, 1)


def basket(state, frm=ME, to=BOB, **kw):
    return Basket(b"\1" * 8, frm, to, "hi", T, state, **kw)


class ViewTest(unittest.TestCase):
    def test_markers_follow_the_state(self):
        self.assertEqual(view.marker(basket(BasketState.PENDING)), "pending")
        self.assertEqual(view.marker(basket(BasketState.PENDING, attempt=1)), "pending")
        self.assertEqual(view.marker(basket(BasketState.TO_RETRY, attempt=1)), f"retrying (1/{MAX_ATTEMPTS})")
        self.assertEqual(view.marker(basket(BasketState.PENDING, attempt=3)), f"retrying (3/{MAX_ATTEMPTS})")
        self.assertIn("failed", view.marker(basket(BasketState.TO_RETRY, attempt=MAX_ATTEMPTS)))
        self.assertEqual(view.marker(basket(BasketState.SENT, attempt=2)), "sent")
        self.assertEqual(view.marker(basket(BasketState.RECEIVED)), "")

    def test_our_basket_shows_sent_delivered_and_marker(self):
        b = basket(BasketState.SENT, delivered_at=T + timedelta(seconds=1))
        self.assertEqual(view.times(b, ME, NOW), "sent 12:00:01  delivered 12:00:02  [sent]")
        self.assertEqual(view.times(basket(BasketState.PENDING), ME, NOW), "sent 12:00:01  [pending]")

    def test_received_basket_shows_their_clock_and_ours(self):
        b = basket(BasketState.RECEIVED, frm=BOB, to=ME, received_at=T + timedelta(seconds=3))
        self.assertEqual(view.times(b, ME, NOW), "sent 12:00:01 (their clock)  received 12:00:04")

    def test_date_is_added_when_not_today(self):
        old = basket(BasketState.PENDING)
        self.assertEqual(view.times(old, ME, NOW + timedelta(days=2)), "sent 2026-05-06 12:00:01  [pending]")

    def test_mine(self):
        self.assertTrue(view.mine(basket(BasketState.SENT), ME))
        self.assertFalse(view.mine(basket(BasketState.RECEIVED, frm=BOB, to=ME), ME))


class FingerprintTest(unittest.TestCase):
    def test_format_and_stability(self):
        key = pubkey()
        fp = identity.fingerprint(key)
        self.assertEqual(fp, identity.fingerprint(key))
        self.assertRegex(fp, r"^([0-9a-f]{4} ){7}[0-9a-f]{4}$")
        self.assertNotEqual(fp, identity.fingerprint(pubkey()))
        self.assertNotIn(key.hex()[:8], fp.replace(" ", ""))   # a hash, not the key itself


if __name__ == "__main__":
    unittest.main()
