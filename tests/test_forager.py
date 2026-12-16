"""Two Forager instances talking over the in-memory network."""
import dataclasses
import unittest
from unittest import mock

from glade._mycel import packet
from glade.core.basket import BasketState
from glade.forest import forager as fg
from glade.forest.forager import Forager, MessageTooLong
from glade.river import rns
from glade.river.fake import FakeNetwork
from glade.store import Store
from tests import FreshHome, SilentTransport, make_user

S = BasketState


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


class World(FreshHome):
    """alice and bob on one fake network. Foragers have no timer: tests call tick()."""

    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.net = FakeNetwork()
        self.alice = self.user("alice")
        self.bob = self.user("bob")
        self.events = {"alice": [], "bob": []}
        for name, f in (("alice", self.alice), ("bob", self.bob)):
            f.subscribe(lambda ev, b, name=name: self.events[name].append((ev, b)))
            f.start()

    def user(self, name, started=True):
        ident, key = make_user(name)
        f = Forager(ident, name, [self.net.endpoint(key)], Store(self.path(name)),
                    clock=self.clock, tick_every=None)
        self.addCleanup(f.store.close)
        return f

    def path(self, name):
        from glade.config import KEY_PATH
        return KEY_PATH / f"{name}.db"

    def received(self, who):
        return [b for ev, b in self.events[who] if ev == "received"]

    def inbox(self, f, other):
        return [b for b in f.history(other.me) if b.state == S.RECEIVED]


class DeliveryTest(World):
    def test_message_arrives_with_both_times_and_is_acked(self):
        b = self.alice.send(self.bob.me, "hello bob")
        self.assertEqual((b.state, b.attempt), (S.SENT, 1))
        self.assertIsNotNone(b.delivered_at)
        got = self.inbox(self.bob, self.alice)
        self.assertEqual([(m.msg, m.from_addr, m.to_addr) for m in got],
                         [("hello bob", self.alice.me_hex, self.bob.me_hex)])
        self.assertEqual(got[0].id, b.id)                 # same 8-byte id on both sides
        self.assertEqual(len(b.id), 8)
        self.assertIsNotNone(got[0].received_at)
        self.assertEqual(got[0].sent_at, b.sent_at)
        self.assertEqual(len(self.received("bob")), 1)
        self.assertEqual(self.alice.store.unsent(), [])

    def test_both_directions_and_history_order(self):
        self.alice.send(self.bob.me, "one")
        self.bob.send(self.alice.me, "two")
        self.assertEqual([b.msg for b in self.alice.history(self.bob.me)], ["one", "two"])
        self.assertEqual([b.msg for b in self.bob.history(self.alice.me)], ["one", "two"])

    def test_update_events_go_pending_then_sent(self):
        self.alice.send(self.bob.me, "x")
        self.assertEqual([(ev, b.state) for ev, b in self.events["alice"]],
                         [("updated", S.PENDING), ("updated", S.SENT)])


class OfflineTest(World):
    def test_offline_friend_stays_pending_and_gets_it_when_back(self):
        self.bob.transports[0].go_offline()
        b = self.alice.send(self.bob.me, "are you there")
        self.assertEqual((b.state, b.attempt), (S.TO_RETRY, 1))
        self.assertEqual(self.inbox(self.bob, self.alice), [])
        self.bob.transports[0].go_online()                # announce -> immediate retry
        sent = self.alice.store.get(b.id)
        self.assertEqual(sent.state, S.SENT)
        self.assertEqual([m.msg for m in self.inbox(self.bob, self.alice)], ["are you there"])

    def test_pending_survives_a_restart(self):
        self.bob.transports[0].go_offline()
        b = self.alice.send(self.bob.me, "later")
        self.alice.stop()
        self.alice.store.close()
        again = Forager(self.alice.identity, "alice", [self.net.endpoint(self.alice.me)],
                        Store(self.path("alice")), clock=self.clock, tick_every=None)
        self.addCleanup(again.store.close)
        self.assertEqual(len(again.store.unsent()), 1)
        self.bob.transports[0].go_online()
        again.start()
        self.clock.now += fg.backoff(1)
        again.tick()
        self.assertEqual(again.store.get(b.id).state, S.SENT)
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 1)

    def test_no_transport_at_all_keeps_it_pending(self):
        ident, _ = make_user("solo")
        f = Forager(ident, "solo", [], Store(self.path("solo")), clock=self.clock, tick_every=None)
        self.addCleanup(f.store.close)
        b = f.send(self.bob.me, "queued while the network is off")
        self.assertEqual((b.state, b.attempt), (S.PENDING, 0))   # nothing was tried
        for _ in range(20):
            self.clock.now += fg.BACKOFF_CAP
            f.tick()
        self.assertEqual(f.store.get(b.id).attempt, 0)           # and nothing is used up
        self.assertEqual(len(f.store.unsent()), 1)

    def test_a_transport_that_fails_to_start_is_reported_and_dropped(self):
        class Broken(type(self.alice.transports[0])):
            def start(self):
                raise OSError("port in use")
        ident, key = make_user("dave")
        f = Forager(ident, "dave", [Broken(self.net, key)], Store(self.path("dave")), tick_every=None)
        self.addCleanup(f.store.close)
        with self.assertLogs("glade.forest.forager", "ERROR"):
            f.start()
        self.assertEqual(f.transports, [])
        self.assertIn("port in use", f.problems[0])
        self.assertEqual(f.send(self.bob.me, "x").state, S.PENDING)

    def test_a_new_run_gets_a_fresh_retry_budget(self):
        self.bob.transports[0].go_offline()
        b = self.alice.send(self.bob.me, "x")
        for _ in range(30):
            self.clock.now += fg.BACKOFF_CAP
            self.alice.tick()
        self.assertTrue(fg.gave_up(self.alice.store.get(b.id)))
        self.alice.stop()
        self.bob.transports[0].go_online()
        self.alice.start()
        self.assertEqual(self.alice.store.get(b.id).state, S.SENT)


class RetryTest(World):
    def setUp(self):
        super().setUp()
        self.bob.transports[0].go_offline()
        self.b = self.alice.send(self.bob.me, "hi")

    def attempts(self):
        return self.alice.store.get(self.b.id).attempt

    def test_backoff_doubles_and_is_capped(self):
        self.assertEqual([fg.backoff(n) for n in range(1, 8)],
                         [15, 30, 60, 120, 240, 300, 300])

    def test_no_retry_before_the_backoff_then_one_after(self):
        self.clock.now += fg.backoff(1) - 1
        self.alice.tick()
        self.assertEqual(self.attempts(), 1)
        self.clock.now += 1
        self.alice.tick()
        self.assertEqual(self.attempts(), 2)
        self.alice.tick()                                  # same instant: not again
        self.assertEqual(self.attempts(), 2)
        self.clock.now += fg.backoff(2) - 1
        self.alice.tick()
        self.assertEqual(self.attempts(), 2)               # the wait grew

    def test_gives_up_after_the_maximum_then_a_comeback_resets_it(self):
        for _ in range(50):
            self.clock.now += fg.BACKOFF_CAP
            self.alice.tick()
        b = self.alice.store.get(self.b.id)
        self.assertEqual(b.attempt, fg.MAX_ATTEMPTS)
        self.assertTrue(fg.gave_up(b))
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 0)
        self.bob.transports[0].go_online()                 # they are back: budget restarts
        self.assertEqual(self.alice.store.get(self.b.id).state, S.SENT)
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 1)

    def test_retry_resends_the_same_packet(self):
        self.bob.transports[0].go_online()                 # announce delivers it...
        self.assertEqual(len(self.net.log), 1)
        self.assertEqual(packet.parse(self.net.log[0][2]).id, self.b.id)

    def test_announce_from_someone_else_does_not_send_to_bob(self):
        carol = self.user("carol")
        carol.start()
        sent_before = self.alice.transports[0].sent
        carol.transports[0].go_online()
        self.assertEqual(self.alice.transports[0].sent, sent_before)

    def test_a_late_failure_does_not_undo_an_ack(self):
        self.bob.transports[0].go_online()
        self.alice._result(self.b.id, False)
        self.assertEqual(self.alice.store.get(self.b.id).state, S.SENT)


class DedupTest(World):
    def test_duplicate_copies_from_the_network_show_once(self):
        self.net.copies = 3
        self.alice.send(self.bob.me, "once")
        self.assertEqual([m.msg for m in self.inbox(self.bob, self.alice)], ["once"])
        self.assertEqual(len(self.received("bob")), 1)

    def test_replaying_a_saved_packet_later_shows_nothing_new(self):
        self.alice.send(self.bob.me, "once")
        raw = self.net.log[0][2]
        self.bob.transports[0].inject(raw)
        self.bob.transports[0].inject(raw)
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 1)
        self.assertEqual(len(self.received("bob")), 1)

    def test_a_relayed_copy_with_more_hops_is_the_same_message(self):
        self.alice.send(self.bob.me, "once")
        p = packet.parse(self.net.log[0][2])
        self.bob.transports[0].inject(packet.hopped(p).to_bytes())
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 1)

    def test_resend_after_a_lost_ack_is_not_shown_twice(self):
        self.alice.send(self.bob.me, "once")
        b = self.alice.history(self.bob.me)[0]
        raw = self.net.log[0][2]
        self.alice._attempt(b.id, raw, self.bob.me)        # the retry a sender does when the ack is lost
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 1)

    def test_seen_ids_survive_a_restart(self):
        self.alice.send(self.bob.me, "once")
        raw = self.net.log[0][2]
        self.bob.store.close()
        bob2 = Forager(self.bob.identity, "bob", [self.net.endpoint(self.bob.me)],
                       Store(self.path("bob")), clock=self.clock, tick_every=None)
        self.addCleanup(bob2.store.close)
        bob2.receive(raw)
        self.assertEqual(len([b for b in bob2.history(self.alice.me) if b.state == S.RECEIVED]), 1)


class DropTest(World):
    def raw(self, text="hi", to=None):
        """A valid packet from alice, not delivered to anyone."""
        return packet.seal(self.alice.identity.sig_prv_bytes, (to or self.bob).me, text).to_bytes()

    def nothing_for_bob(self):
        self.assertEqual(self.inbox(self.bob, self.alice), [])
        self.assertEqual(self.received("bob"), [])

    def test_valid_packet_is_accepted_by_this_helper(self):
        self.bob.receive(self.raw())
        self.assertEqual(len(self.received("bob")), 1)

    def test_forged_signature_is_dropped(self):
        p = packet.parse(self.raw())
        self.bob.receive(dataclasses.replace(p, signature=bytes(64)).to_bytes())
        self.nothing_for_bob()
        self.assertFalse(self.bob.store.is_seen(p.id))

    def test_tampered_ciphertext_is_dropped(self):
        p = packet.parse(self.raw())
        flipped = bytes([p.ciphertext[0] ^ 1]) + p.ciphertext[1:]
        self.bob.receive(dataclasses.replace(p, ciphertext=flipped).to_bytes())
        self.nothing_for_bob()

    def test_signed_by_someone_else_than_the_claimed_sender_is_dropped(self):
        p = packet.parse(self.raw())
        self.bob.receive(dataclasses.replace(p, sender=self.bob.me).to_bytes())
        self.nothing_for_bob()

    def test_valid_signature_but_garbage_ciphertext_is_dropped_and_not_remembered(self):
        # an attacker with their own key can sign anything; it still must not decrypt
        from nacl.signing import SigningKey
        sk = SigningKey.generate()
        p = packet.seal(bytes(sk), self.bob.me, "x")
        p = dataclasses.replace(p, ciphertext=bytes(len(p.ciphertext)), signature=b"")
        p = dataclasses.replace(p, signature=sk.sign(p.signed).signature)
        self.bob.receive(p.to_bytes())
        self.assertEqual(self.received("bob"), [])
        self.assertFalse(self.bob.store.is_seen(p.id))     # junk cannot fill the seen table

    def test_junk_bytes_short_packets_and_wrong_version_are_dropped(self):
        raw = self.raw()
        for junk in (b"", b"\x00", b"x" * 400, raw[:-1], raw[:100], b"\x02" + raw[1:]):
            self.bob.receive(junk)
        self.nothing_for_bob()

    def test_packet_for_someone_else_is_ignored(self):
        carol = self.user("carol")
        carol.start()
        raw = self.raw(to=carol)                           # alice -> carol
        self.bob.transports[0].inject(raw)                 # bob overhears it
        carol.receive(raw)
        self.nothing_for_bob()
        self.assertFalse(self.bob.store.is_seen(packet.parse(raw).id))
        self.assertEqual([b.msg for b in self.inbox(carol, self.alice)], ["hi"])

    def test_own_packet_coming_back_is_ignored(self):
        raw = self.raw()
        self.alice.receive(raw)
        self.assertEqual(self.inbox(self.alice, self.bob), [])
        self.assertEqual(self.received("alice"), [])

    def test_absurd_sent_time_is_dropped_not_a_crash(self):
        p = packet.seal(self.alice.identity.sig_prv_bytes, self.bob.me, "x", sent_ms=2 ** 62)
        self.bob.receive(p.to_bytes())
        self.nothing_for_bob()

    def test_a_crashing_listener_does_not_stop_delivery(self):
        def boom(ev, b):
            raise RuntimeError("ui bug")
        self.bob.subscribe(boom)
        with self.assertLogs("glade.forest.forager", "ERROR"):
            self.alice.send(self.bob.me, "still arrives")
        self.assertEqual(len(self.inbox(self.bob, self.alice)), 1)

    def test_unsubscribe(self):
        calls = []
        off = self.bob.subscribe(lambda ev, b: calls.append(ev))
        off()
        off()
        self.alice.send(self.bob.me, "x")
        self.assertEqual(calls, [])

    def test_unknown_sender_is_stored_not_lost(self):
        # the Forager has no contact list: a valid message from a new key is kept
        self.alice.send(self.bob.me, "hi stranger")
        self.assertEqual(self.received("bob")[0].from_addr, self.alice.me_hex)


class SizeLimitTest(World):
    def test_limit_is_the_rns_payload_minus_the_packet_overhead(self):
        self.assertEqual(fg.DEFAULT_MAX_PACKET, rns.MAX_PACKET)
        self.assertEqual(self.alice.max_text_bytes, 237)

    def test_exactly_the_limit_is_delivered_one_more_byte_is_refused(self):
        ok = self.alice.send(self.bob.me, "a" * 237)
        self.assertEqual(ok.state, S.SENT)
        self.assertEqual(self.inbox(self.bob, self.alice)[0].msg, "a" * 237)
        with self.assertRaisesRegex(MessageTooLong, "238 of 237"):
            self.alice.send(self.bob.me, "a" * 238)
        self.assertEqual(len(self.alice.history(self.bob.me)), 1)     # refused = not stored

    def test_limit_counts_bytes_not_characters(self):
        self.alice.send(self.bob.me, "é" * 118)            # 236 bytes
        with self.assertRaises(MessageTooLong):
            self.alice.send(self.bob.me, "é" * 119)        # 238 bytes
        with self.assertRaises(MessageTooLong):
            self.alice.send(self.bob.me, "🌲" * 60)         # 240 bytes, 60 characters

    def test_empty_or_blank_is_refused(self):
        for text in ("", "   ", "\n\t"):
            with self.assertRaisesRegex(ValueError, "empty"):
                self.alice.send(self.bob.me, text)

    def test_the_smallest_network_decides(self):
        small = FakeNetwork(max_packet=200)
        ident, key = make_user("tiny")
        f = Forager(ident, "tiny", [small.endpoint(key)], Store(self.path("tiny")), tick_every=None)
        self.addCleanup(f.store.close)
        self.assertEqual(f.max_text_bytes, 200 - packet.MIN_LEN)
        with self.assertRaises(MessageTooLong):
            f.send(self.bob.me, "a" * 55)

    def test_unsendable_input_is_a_value_error_not_a_crash(self):
        # regression, docs/bugs-m1.md bug 5: the UI catches ValueError only
        with self.assertRaisesRegex(ValueError, "cannot be sent"):
            self.alice.send(self.bob.me, "broken \ud800 paste")
        for key in (bytes(32), b"\xff" * 32, b"short"):
            with self.assertRaisesRegex(ValueError, "valid public key|32 bytes"):
                self.alice.send(key, "hi")
        self.assertEqual(self.alice.history(self.bob.me), [])      # nothing stored

    def test_limit_applies_with_no_network_too(self):
        ident, _ = make_user("solo")
        f = Forager(ident, "solo", [], Store(self.path("solo")), tick_every=None)
        self.addCleanup(f.store.close)
        self.assertEqual(f.max_text_bytes, 237)


class NoAnswerTest(FreshHome):
    """A network that never calls back (docs/05 allows it): regression for docs/bugs-m1.md bug 3."""

    def test_eight_attempts_with_no_answer_end_as_failed_not_pending_forever(self):
        ident, _ = make_user("quiet")
        _, peer = make_user("quiet-peer")
        clock, t, seen = Clock(), SilentTransport(), []
        f = Forager(ident, "quiet", [t], Store(KEY_PATH_DB("quiet")), clock=clock, tick_every=None)
        self.addCleanup(f.store.close)
        f.subscribe(lambda ev, b: seen.append(b.state))
        f.start()
        b = f.send(peer, "anyone?")
        for _ in range(fg.MAX_ATTEMPTS - 1):
            clock.now += fg.BACKOFF_CAP
            f.tick()
        got = f.store.get(b.id)
        self.assertEqual((got.state, got.attempt), (S.PENDING, fg.MAX_ATTEMPTS))
        self.assertFalse(fg.gave_up(got))                  # the 8th is still waiting for an answer
        self.assertEqual(len(t.calls), fg.MAX_ATTEMPTS)
        clock.now += fg.BACKOFF_CAP - 1
        f.tick()
        self.assertEqual(f.store.get(b.id).state, S.PENDING)    # not yet: one full window
        clock.now += 1
        f.tick()
        got = f.store.get(b.id)
        self.assertEqual((got.state, got.attempt), (S.TO_RETRY, fg.MAX_ATTEMPTS))
        self.assertTrue(fg.gave_up(got))
        self.assertEqual(seen[-1], S.TO_RETRY)             # the UI was told
        self.assertEqual(len(t.calls), fg.MAX_ATTEMPTS)    # and nothing more is sent
        clock.now += 10 * fg.BACKOFF_CAP
        f.tick()
        self.assertEqual(len(t.calls), fg.MAX_ATTEMPTS)
        t.announce(peer)                                    # the friend is back: budget restarts
        self.assertEqual(f.store.get(b.id).attempt, 1)

    def test_a_late_ack_after_failed_still_counts(self):
        ident, _ = make_user("quiet2")
        _, peer = make_user("quiet2-peer")
        clock, t = Clock(), SilentTransport()
        f = Forager(ident, "quiet2", [t], Store(KEY_PATH_DB("quiet2")), clock=clock, tick_every=None)
        self.addCleanup(f.store.close)
        f.start()
        b = f.send(peer, "x")
        for _ in range(fg.MAX_ATTEMPTS + 1):
            clock.now += fg.BACKOFF_CAP
            f.tick()
        self.assertEqual(f.store.get(b.id).state, S.TO_RETRY)
        t.calls[0](True)
        self.assertEqual(f.store.get(b.id).state, S.SENT)


def KEY_PATH_DB(name):
    from glade.config import KEY_PATH
    return KEY_PATH / f"{name}.db"


class TransportMisbehaviourTest(FreshHome):
    """The contract says `send` never raises; if one does anyway, send() still works."""

    def test_a_transport_that_raises_does_not_break_send_or_the_others(self):
        ident, _ = make_user("raiser")
        _, peer = make_user("raiser-peer")
        bad, good = SilentTransport(), SilentTransport()

        def boom(*a, **k):
            raise RuntimeError("radio on fire")
        bad.send = boom
        f = Forager(ident, "raiser", [bad, good], Store(KEY_PATH_DB("raiser")), tick_every=None)
        self.addCleanup(f.store.close)
        f.start()
        with self.assertLogs("glade.forest.forager", "ERROR"):
            b = f.send(peer, "hi")
        self.assertEqual(len(good.calls), 1)               # the other network still got it
        self.assertEqual(f.store.get(b.id).state, S.PENDING)   # and the message is kept to retry


class StoreFailureTest(FreshHome):
    def test_a_message_that_cannot_be_saved_is_a_clear_error_and_nothing_is_sent(self):
        import sqlite3
        ident, _ = make_user("full")
        _, peer = make_user("full-peer")
        net = SilentTransport()
        f = Forager(ident, "full", [net], Store(KEY_PATH_DB("full")), tick_every=None)
        self.addCleanup(f.store.close)
        f.start()
        with mock.patch.object(f.store, "add_outgoing", side_effect=sqlite3.OperationalError("database or disk is full")):
            with self.assertRaisesRegex(ValueError, "not sent.*disk is full"):
                f.send(peer, "hi")
        self.assertEqual(net.calls, [])                    # never sent what was never saved
        self.assertEqual(f.history(peer), [])


class StopTest(FreshHome):
    def test_stop_waits_for_the_retry_thread_to_end(self):
        ident, _ = make_user("stopper")
        f = Forager(ident, "stopper", [SilentTransport()], Store(KEY_PATH_DB("stopper")), tick_every=0.01)
        self.addCleanup(f.store.close)
        f.start()
        thread = f._thread
        self.assertTrue(thread.is_alive())
        f.stop()
        self.assertFalse(thread.is_alive())
        self.assertIsNone(f._thread)

    def test_stop_without_start_is_fine(self):
        ident, _ = make_user("stopper2")
        f = Forager(ident, "stopper2", [SilentTransport()], Store(KEY_PATH_DB("stopper2")), tick_every=None)
        self.addCleanup(f.store.close)
        f.stop()
