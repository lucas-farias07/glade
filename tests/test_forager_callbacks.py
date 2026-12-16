"""Forager timer thread, listeners and wiring to the transports."""
import threading
import time
import unittest
from unittest import mock

from glade.core.basket import BasketState as S
from glade.forest.forager import Forager
from glade.river.fake import FakeNetwork
from glade.store import Store
from tests import FreshHome, make_user


def tickers():
    return [t for t in threading.enumerate() if t.name == "glade-retry" and t.is_alive()]


def wait_for(cond, seconds=2.0):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


class TimerThreadTest(FreshHome):
    def make(self, name="timer", every=0.01):
        from glade.config import KEY_PATH
        ident, _ = make_user(name)
        f = Forager(ident, name, [], Store(KEY_PATH / f"{name}.db"), tick_every=every)
        self.addCleanup(f.store.close)
        self.addCleanup(f.stop)
        return f

    def test_the_timer_ticks_survives_a_failing_tick_and_stops(self):
        f = self.make()
        calls = []

        def tick():
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("boom")
        f.tick = tick
        with self.assertLogs("glade.forest.forager", "ERROR") as logs:
            f.start()
            self.assertTrue(wait_for(lambda: len(calls) >= 4))      # went on after the failure
        self.assertIn("retry tick failed", logs.output[0])
        f.stop()
        self.assertTrue(wait_for(lambda: not tickers()))             # and ends with stop()
        seen = len(calls)
        time.sleep(0.05)
        self.assertEqual(len(calls), seen)

    def test_starting_twice_runs_one_timer(self):
        f = self.make("timer2")
        f.start()
        f.start()
        self.assertEqual(len(tickers()), 1)

    def test_no_timer_without_an_interval(self):
        f = self.make("timer3", every=None)
        f.start()
        self.assertEqual(tickers(), [])

    def test_start_ticks_once_at_once(self):
        f = self.make("timer4", every=None)
        f.tick = mock.Mock()
        f.start()
        f.tick.assert_called_once_with()


class ListenerTest(FreshHome):
    def setUp(self):
        super().setUp()
        from glade.config import KEY_PATH
        self.net = FakeNetwork()
        a, self.a_key = make_user("l-a")
        b, self.b_key = make_user("l-b")
        self.a = Forager(a, "a", [self.net.endpoint(self.a_key)], Store(KEY_PATH / "la.db"), tick_every=None)
        self.b = Forager(b, "b", [self.net.endpoint(self.b_key)], Store(KEY_PATH / "lb.db"), tick_every=None)
        for f in (self.a, self.b):
            self.addCleanup(f.store.close)
            f.start()

    def test_every_listener_hears_every_event_in_order(self):
        one, two = [], []
        self.a.subscribe(lambda ev, b: one.append((ev, b.state)))
        self.a.subscribe(lambda ev, b: two.append(ev))
        self.a.send(self.b_key, "hi")
        self.assertEqual(one, [("updated", S.PENDING), ("updated", S.SENT)])
        self.assertEqual(two, ["updated", "updated"])

    def test_the_receiver_hears_received_once_with_the_basket(self):
        got = []
        self.b.subscribe(lambda ev, b: got.append((ev, b.msg, b.state, b.from_addr)))
        self.a.send(self.b_key, "hi")
        self.assertEqual(got, [("received", "hi", S.RECEIVED, self.a.me_hex)])

    def test_a_listener_may_unsubscribe_itself_while_being_called(self):
        calls = []

        def once(ev, b):
            calls.append(ev)
            off()
        off = self.a.subscribe(once)
        later = []
        self.a.subscribe(lambda ev, b: later.append(ev))
        self.a.send(self.b_key, "hi")
        self.assertEqual(calls, ["updated"])                  # called once, then gone
        self.assertEqual(len(later), 2)                       # the others were not skipped

    def test_nothing_to_report_is_not_reported(self):
        calls = []
        self.a.subscribe(lambda ev, b: calls.append(ev))
        self.a._notify("updated", None)
        self.a._result(b"\x00" * 8, True)                      # an ack for a basket we never had
        self.a._result(b"\x00" * 8, False)
        self.assertEqual(calls, [])

    def test_a_second_ack_and_a_late_failure_are_not_reported_again(self):
        calls = []
        b = self.a.send(self.b_key, "hi")
        self.a.subscribe(lambda ev, x: calls.append(x.state))
        self.a._result(b.id, True)
        self.a._result(b.id, False)
        self.assertEqual(calls, [])

    def test_a_packet_from_the_transport_reaches_receive(self):
        got = []
        self.b.subscribe(lambda ev, b: got.append(b.msg))
        from glade._mycel import packet
        self.net.endpoints[self.b_key].inject(
            packet.seal(self.a.identity.sig_prv_bytes, self.b_key, "injected").to_bytes())
        self.assertEqual(got, ["injected"])

    def test_history_of_a_stranger_is_empty(self):
        self.assertEqual(self.a.history(make_user("l-nobody")[1]), [])


if __name__ == "__main__":
    unittest.main()
