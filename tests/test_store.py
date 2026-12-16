import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from glade.core.basket import Basket, BasketState
from glade.store import Store
from glade.store.store import DB_FILE, _dt, ms
from tests import FreshHome

ME, BOB, CAROL = "aa" * 32, "bb" * 32, "cc" * 32
T0 = datetime(2026, 1, 2, 3, 4, 5, 678000)


def basket(id_=b"\x01" * 8, frm=ME, to=BOB, msg="hi", state=BasketState.PENDING, **kw):
    return Basket(id_, frm, to, msg, T0, state, **kw)


class StoreTest(FreshHome):
    def setUp(self):
        super().setUp()
        self.s = Store()

    def tearDown(self):
        self.s.close()

    def test_file_is_private_and_inside_the_data_folder(self):
        self.assertEqual(DB_FILE.parent, Path(os.environ["GLADE_HOME"]))
        self.assertEqual(os.stat(DB_FILE).st_mode & 0o777, 0o600)
        self.s.add_outgoing(basket(), b"pkt")       # journal files must not be looser
        for f in DB_FILE.parent.glob("glade.db*"):
            self.assertEqual(os.stat(f).st_mode & 0o077, 0, f)

    def test_existing_file_with_loose_mode_is_tightened(self):
        self.s.close()
        os.chmod(DB_FILE, 0o644)
        self.s = Store()
        self.assertEqual(os.stat(DB_FILE).st_mode & 0o777, 0o600)

    def test_outgoing_roundtrip_keeps_every_field(self):
        b = basket()
        self.s.add_outgoing(b, b"packet-bytes")
        self.assertEqual(self.s.get(b.id), b)
        self.assertEqual(self.s.unsent(), [(b, b"packet-bytes")])

    def test_reopening_keeps_data(self):
        self.s.add_outgoing(basket(), b"p")
        self.s.close()
        self.s = Store()
        self.assertEqual(len(self.s.unsent()), 1)

    def test_attempts_sent_and_failed(self):
        b = basket()
        self.s.add_outgoing(b, b"p")
        self.s.start_attempt(b.id, T0 + timedelta(seconds=1))
        got = self.s.get(b.id)
        self.assertEqual((got.attempt, got.state, got.last_attempt_at),
                         (1, BasketState.PENDING, T0 + timedelta(seconds=1)))
        self.assertTrue(self.s.mark_failed(b.id))
        self.assertEqual(self.s.get(b.id).state, BasketState.TO_RETRY)
        self.s.start_attempt(b.id, T0)
        self.assertEqual(self.s.get(b.id).attempt, 2)
        self.assertTrue(self.s.mark_sent(b.id, T0 + timedelta(seconds=2)))
        got = self.s.get(b.id)
        self.assertEqual((got.state, got.delivered_at), (BasketState.SENT, T0 + timedelta(seconds=2)))
        self.assertEqual(self.s.unsent(), [])           # left the queue

    def test_sent_stays_sent(self):
        b = basket()
        self.s.add_outgoing(b, b"p")
        self.s.mark_sent(b.id, T0)
        self.assertFalse(self.s.mark_sent(b.id, T0))     # second ack
        self.assertFalse(self.s.mark_failed(b.id))       # late failure
        self.s.start_attempt(b.id, T0)                   # late retry
        got = self.s.get(b.id)
        self.assertEqual((got.state, got.attempt), (BasketState.SENT, 0))

    def test_received_stays_received(self):
        # regression, docs/bugs-m1.md bug 2: start_attempt and mark_sent used to change it
        b = basket(frm=BOB, to=ME, state=BasketState.RECEIVED, received_at=T0)
        self.s.add_incoming(b, T0)
        self.s.start_attempt(b.id, T0)
        self.assertFalse(self.s.mark_sent(b.id, T0))
        self.assertFalse(self.s.mark_failed(b.id))
        self.s.reset_attempts()
        got = self.s.get(b.id)
        self.assertEqual((got.state, got.attempt, got.delivered_at, got.last_attempt_at),
                         (BasketState.RECEIVED, 0, None, None))

    def test_incoming_is_stored_once(self):
        b = basket(frm=BOB, to=ME, state=BasketState.RECEIVED, received_at=T0)
        self.assertFalse(self.s.is_seen(b.id))
        self.assertTrue(self.s.add_incoming(b, T0))
        self.assertTrue(self.s.is_seen(b.id))
        self.assertFalse(self.s.add_incoming(b, T0))
        self.assertEqual(len(self.s.conversation(ME, BOB)), 1)
        self.assertEqual(self.s.get(b.id).received_at, T0)

    def test_conversation_is_per_contact_and_in_time_order(self):
        late = Basket(b"\x03" * 8, ME, BOB, "late", T0 + timedelta(seconds=9), BasketState.PENDING)
        self.s.add_outgoing(late, b"p")
        self.s.add_outgoing(basket(b"\x01" * 8, msg="first"), b"p")
        self.s.add_incoming(basket(b"\x02" * 8, frm=BOB, to=ME, msg="reply",
                                   state=BasketState.RECEIVED), T0)
        self.s.add_outgoing(basket(b"\x04" * 8, to=CAROL, msg="other"), b"p")
        self.assertEqual([b.msg for b in self.s.conversation(ME, BOB)], ["first", "reply", "late"])
        self.assertEqual([b.msg for b in self.s.conversation(ME, CAROL)], ["other"])
        self.assertEqual(self.s.conversation(ME, "dd" * 32), [])

    def test_reset_attempts_only_for_that_contact_and_only_unsent(self):
        a, c = basket(b"\x01" * 8), basket(b"\x02" * 8, to=CAROL)
        done = basket(b"\x03" * 8)
        for b in (a, c, done):
            self.s.add_outgoing(b, b"p")
            self.s.start_attempt(b.id, T0)
        self.s.mark_sent(done.id, T0)
        self.s.reset_attempts(BOB)
        self.assertEqual([self.s.get(x.id).attempt for x in (a, c, done)], [0, 1, 1])

    def test_unicode_survives(self):
        b = basket(msg="olá 🌲 ‮ [red]x")
        self.s.add_outgoing(b, b"p")
        self.assertEqual(self.s.get(b.id).msg, b.msg)

    def test_threads_can_use_one_store(self):
        import threading
        errors = []

        def work(i):
            try:
                self.s.add_outgoing(basket(bytes([i]) * 8), b"p")
            except Exception as e:   # pragma: no cover
                errors.append(e)
        ts = [threading.Thread(target=work, args=(i,)) for i in range(1, 20)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(len(self.s.unsent()), 19)

    def test_milliseconds_survive_the_trip_through_a_datetime(self):
        # regression, docs/bugs-m1.md bug 4: int() cut 1079941470290.9999 down by one
        import random
        rng = random.Random(5)
        for n in [1079941470291, 0, 1] + [rng.randrange(0, 4_000_000_000_000) for _ in range(20000)]:
            self.assertEqual(ms(_dt(n)), n)

    def test_explicit_path(self):
        p = Path(tempfile.mkdtemp(dir=os.environ["GLADE_HOME"])) / "x" / "y.db"
        Store(p).close()
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
