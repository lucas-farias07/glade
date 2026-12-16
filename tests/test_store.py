import os
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta
from pathlib import Path

from glade.core.basket import Basket, BasketState
from glade.store import Store, StoreError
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


class StoreErrorsTest(FreshHome):
    """What happens when the file or the data is not as expected."""

    def test_a_corrupt_file_is_refused_and_left_alone(self):
        junk = b"this is not a sqlite database " * 20
        DB_FILE.write_bytes(junk)
        with self.assertRaisesRegex(StoreError, "move it away"):   # a message for the user, not a traceback
            Store()
        self.assertEqual(DB_FILE.read_bytes(), junk)            # not "repaired" or emptied
        import gc, warnings
        with warnings.catch_warnings(record=True) as seen:     # no connection left open behind the error
            warnings.simplefilter("always")
            gc.collect()
        self.assertEqual([w for w in seen if issubclass(w.category, ResourceWarning)], [])
        self.assertEqual(os.stat(DB_FILE).st_mode & 0o777, 0o600)

    def test_a_file_that_cannot_be_written_is_a_store_error_too(self):
        Store().close()
        os.chmod(DB_FILE.parent, 0o500)
        os.chmod(DB_FILE, 0o400)
        self.addCleanup(os.chmod, DB_FILE.parent, 0o700)
        if os.access(DB_FILE, os.W_OK):
            self.skipTest("running as a user that ignores file modes")
        with self.assertRaises(StoreError):
            Store()

    def test_a_folder_in_the_place_of_the_file_is_an_error(self):
        DB_FILE.mkdir()
        with self.assertRaises(StoreError):
            Store()

    def test_a_locked_database_raises_and_works_again_when_released(self):
        import sqlite3
        s = Store()
        s.add_outgoing(basket(), b"p")
        real = sqlite3.connect
        with mock.patch("glade.store.store.sqlite3.connect",
                        lambda path, **kw: real(path, timeout=0.05, **kw)):
            other = Store()                                     # a second user of the same file
        self.addCleanup(other.close)
        self.addCleanup(s.close)
        with s._lock:
            s._db.execute("BEGIN EXCLUSIVE")                    # first one holds the write lock
            with self.assertRaises(sqlite3.OperationalError):
                other.add_outgoing(basket(b"\x02" * 8), b"p")
            s._db.execute("ROLLBACK")
        other.add_outgoing(basket(b"\x02" * 8), b"p")
        self.assertEqual(len(s.unsent()), 2)

    def test_a_duplicate_id_is_refused_and_the_first_basket_is_untouched(self):
        import sqlite3
        s = Store()
        self.addCleanup(s.close)
        s.add_outgoing(basket(msg="first"), b"one")
        with self.assertRaises(sqlite3.IntegrityError):
            s.add_outgoing(basket(msg="second"), b"two")
        self.assertEqual(s.get(b"\x01" * 8).msg, "first")
        self.assertEqual([raw for _, raw in s.unsent()], [b"one"])

    def test_add_incoming_is_all_or_nothing(self):
        s = Store()
        self.addCleanup(s.close)
        b = basket(frm=BOB, to=ME, state=BasketState.RECEIVED, received_at=T0)
        with mock.patch.object(s, "_insert", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                s.add_incoming(b, T0)
        self.assertFalse(s.is_seen(b.id))                       # the seen row was rolled back
        self.assertTrue(s.add_incoming(b, T0))                  # so a later copy is still accepted

    def test_file_mode_is_private_whatever_the_umask(self):
        old = os.umask(0)
        try:
            s = Store(Path(os.environ["GLADE_HOME"]) / "umask-test" / "x.db")
            s.add_outgoing(basket(), b"p")
            s.close()
        finally:
            os.umask(old)
        folder = Path(os.environ["GLADE_HOME"]) / "umask-test"
        self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700)
        for f in folder.iterdir():
            self.assertEqual(os.stat(f).st_mode & 0o077, 0, f.name)

    def test_unknown_ids_are_harmless(self):
        s = Store()
        self.addCleanup(s.close)
        nope = b"\xee" * 8
        self.assertIsNone(s.get(nope))
        self.assertFalse(s.mark_sent(nope, T0))
        self.assertFalse(s.mark_failed(nope))
        s.start_attempt(nope, T0)
        s.reset_attempts("zz")
        self.assertEqual((s.unsent(), s.conversation(ME, BOB)), ([], []))

    def test_opening_the_same_file_twice_keeps_one_schema(self):
        s = Store()
        s.add_outgoing(basket(), b"p")
        s.close()
        for _ in range(3):
            Store().close()
        s = Store()
        self.addCleanup(s.close)
        self.assertEqual(len(s.unsent()), 1)


if __name__ == "__main__":
    unittest.main()
