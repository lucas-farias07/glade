"""Conformance tests for proofs/ (see docs/proofs.md).

Each class runs the cases of one Lean file through the REAL code. A theorem says "for every
input"; here that is a fixed list of edge cases plus seeded random inputs (`random.Random(n)`,
so a failure repeats). If one of these disagrees with the Lean model, one of them is wrong:
that is a bug report (docs/bugs-m1.md).

    Packet.lean -> PacketIdTest, PacketParseTest
    Size.lean   -> SizeLimitTest
    Dedup.lean  -> DedupTest
    Retry.lean  -> RetryModelTest (the Python twin of Retry.lean's `step`, run against the
                   real Store and Forager on random event sequences)
"""
import dataclasses
import hashlib
import random
import threading
import unittest

from nacl.signing import SigningKey

from glade._mycel import packet
from glade.core.basket import BasketState as S
from glade.forest import forager as fg
from glade.forest.forager import Forager, MessageTooLong
from glade.river.fake import FakeNetwork
from glade.river.transport import Transport
from glade.store import Store
from tests import FreshHome, make_user


def keypair():
    sk = SigningKey.generate()
    return bytes(sk), bytes(sk.verify_key)


class PacketIdTest(unittest.TestCase):
    """Packet.lean (a): id_ignores_hops, verify_ignores_hops, hopped_id,
    id_is_hash_of_wire_without_hops, same_id_if_only_hops_differ."""

    def setUp(self):
        self.rng = random.Random(1)
        self.a_seed, self.a_pub = keypair()
        self.b_seed, self.b_pub = keypair()

    def packets(self, n=40):
        for i in range(n):
            text = "x" * self.rng.randrange(1, 238)
            yield packet.seal(self.a_seed, self.b_pub, text, sent_ms=self.rng.randrange(2 ** 63))

    def test_id_ignores_hops_for_every_hop_value(self):
        p = next(self.packets(1))
        for hops in range(256):
            h = dataclasses.replace(p, hops=hops)
            self.assertEqual(h.id, p.id, hops)
            self.assertEqual(packet.verify(h), True, hops)
            self.assertEqual(packet.parse(h.to_bytes()).id, p.id, hops)   # also through the wire

    def test_hopped_copy_has_the_same_id_and_still_verifies(self):
        for p in self.packets():
            h = packet.hopped(p)
            self.assertEqual((h.hops, h.id, packet.verify(h)), (p.hops + 1, p.id, True))

    def test_id_is_sha256_of_the_wire_bytes_without_the_hops_byte(self):
        for p in self.packets():
            raw = p.to_bytes()
            self.assertEqual(p.id, hashlib.sha256(raw[:1] + raw[2:]).digest()[:8])
            self.assertEqual(len(p.id), 8)

    def test_copies_that_differ_only_in_byte_1_have_the_same_id(self):
        for p in self.packets(10):
            raw = bytearray(p.to_bytes())
            for hops in (0, 1, 127, 254, 255):
                raw[1] = hops
                self.assertEqual(packet.parse(bytes(raw)).id, p.id)

    def test_every_other_byte_changes_the_id(self):
        # The id covers the whole packet except hops: flip any one other byte, the id changes.
        p = next(self.packets(1))
        raw = p.to_bytes()
        for i in range(len(raw)):
            if i == 1:
                continue
            flipped = bytearray(raw)
            flipped[i] ^= 1
            try:
                other = packet.parse(bytes(flipped))
            except ValueError:          # byte 0 = version: refused, fine
                self.assertEqual(i, 0)
                continue
            self.assertNotEqual(other.id, p.id, i)

    def test_received_time_cannot_change_the_id(self):
        # Two devices with clocks a day apart receive the same bytes: same id, different times.
        net = FakeNetwork()
        alice, bob_key = make_user("conf-a")[0], make_user("conf-b")
        raw = packet.seal(alice.sig_prv_bytes, bob_key[1], "once").to_bytes()
        got = []
        for name, clock_now in (("c1", 1_800_000_000.0), ("c2", 1_800_086_400.0)):
            ident, key = make_user(name)
            raw_for = packet.seal(alice.sig_prv_bytes, key, "once", sent_ms=5).to_bytes()
            f = Forager(ident, name, [net.endpoint(key)], Store(self._db(name)),
                        clock=lambda t=clock_now: t, tick_every=None)
            self.addCleanup(f.store.close)
            f.receive(raw_for)
            got.append(f.history(alice.sig_pub_bytes)[0])
        self.assertNotEqual(got[0].received_at, got[1].received_at)
        # (different recipients make different ciphertexts; the same bytes at two times:)
        ident, key = make_user("c3")
        same = packet.seal(alice.sig_prv_bytes, key, "once", sent_ms=5).to_bytes()
        ids = []
        for i, t in enumerate((1_800_000_000.0, 1_900_000_000.0)):
            f = Forager(ident, "c3", [], Store(self._db(f"c3-{i}")), clock=lambda t=t: t, tick_every=None)
            self.addCleanup(f.store.close)
            f.receive(same)
            ids.append(f.history(alice.sig_pub_bytes)[0].id)
        self.assertEqual(ids[0], ids[1])

    def _db(self, name):
        from glade.config import KEY_PATH
        KEY_PATH.mkdir(exist_ok=True)
        return KEY_PATH / f"{name}.db"

    def test_ids_do_not_collide_in_a_few_thousand_packets(self):
        ids = {packet.seal(self.a_seed, self.b_pub, "hi", sent_ms=1).id for _ in range(3000)}
        self.assertEqual(len(ids), 3000)    # fresh nonce each time

    def test_changing_any_signed_field_changes_the_id(self):
        p = next(self.packets(1))
        for change in ({"sent_ms": p.sent_ms ^ 1}, {"nonce": bytes(24)}, {"sender": self.b_pub},
                       {"ciphertext": p.ciphertext[::-1]}, {"signature": bytes(64)}):
            self.assertNotEqual(dataclasses.replace(p, **change).id, p.id, change.keys())


class PacketParseTest(unittest.TestCase):
    """Packet.lean (d): parse_short, parse_accepts_only_long, toBytes_length, parse_toBytes,
    toBytes_parse, hopped_wellformed."""

    def setUp(self):
        self.rng = random.Random(2)
        self.a_seed, self.a_pub = keypair()
        self.b_seed, self.b_pub = keypair()

    def test_constants_match_the_model(self):
        self.assertEqual((packet.VERSION, packet._HEADER.size, packet._SIG_LEN, packet._BOX_OVERHEAD),
                         (1, 66, 64, 16))
        self.assertEqual(packet.MIN_LEN, 146)

    def test_no_input_shorter_than_min_len_is_accepted(self):
        raw = packet.seal(self.a_seed, self.b_pub, "hello").to_bytes()
        for n in range(packet.MIN_LEN):                      # every prefix, 0..145
            with self.assertRaises(ValueError, msg=n):
                packet.parse(raw[:n] if n <= len(raw) else raw)
        for n in range(packet.MIN_LEN):                      # and random junk with version 1
            junk = bytes([1]) + self.rng.randbytes(max(0, n - 1)) if n else b""
            with self.assertRaises(ValueError, msg=n):
                packet.parse(junk)

    def test_exactly_min_len_is_accepted_and_is_an_empty_text(self):
        raw = packet.seal(self.a_seed, self.b_pub, "").to_bytes()       # seal allows ""; send() does not
        self.assertEqual(len(raw), packet.MIN_LEN)
        p = packet.parse(raw)
        self.assertEqual(len(p.ciphertext), 16)
        self.assertEqual(packet.open_packet(self.b_seed, p), "")

    def test_only_version_1_is_accepted(self):
        raw = bytearray(packet.seal(self.a_seed, self.b_pub, "hi").to_bytes())
        for v in range(256):
            raw[0] = v
            if v == 1:
                packet.parse(bytes(raw))
            else:
                with self.assertRaises(ValueError, msg=v):
                    packet.parse(bytes(raw))

    def test_round_trip_for_edge_and_random_packets(self):
        cases = [("", 0, 0), ("a", 0, 0), ("a", 255, 2 ** 64 - 1), ("é" * 118, 1, 1),
                 ("🌲" * 59, 254, 1_800_000_000_000), ("a" * 237, 0, 2 ** 63)]
        for _ in range(60):
            cases.append(("z" * self.rng.randrange(0, 238), self.rng.randrange(256),
                          self.rng.randrange(2 ** 64)))
        for text, hops, sent in cases:
            p = dataclasses.replace(packet.seal(self.a_seed, self.b_pub, text, sent_ms=sent), hops=hops)
            raw = p.to_bytes()
            self.assertEqual(len(raw), 66 + len(p.ciphertext) + 64)
            self.assertEqual(len(p.ciphertext), len(text.encode()) + 16)
            self.assertEqual(packet.parse(raw), p)                       # parse_toBytes
            self.assertEqual(packet.parse(raw).to_bytes(), raw)

    def test_whatever_parse_accepts_is_written_back_byte_for_byte(self):
        for _ in range(300):
            n = self.rng.choice([146, 147, 200, 383, 600])
            raw = bytes([1]) + self.rng.randbytes(n - 1)
            p = packet.parse(raw)
            self.assertEqual(p.to_bytes(), raw)                          # toBytes_parse
            self.assertEqual(len(p.sender) + len(p.nonce) + len(p.signature), 32 + 24 + 64)

    def test_sent_ms_range(self):
        for ok in (0, 1, 2 ** 64 - 1):
            self.assertEqual(packet.parse(packet.seal(self.a_seed, self.b_pub, "x", sent_ms=ok)
                                          .to_bytes()).sent_ms, ok)

    def test_hopped_stays_encodable_and_refuses_at_255(self):
        p = packet.seal(self.a_seed, self.b_pub, "x")
        for _ in range(255):
            q = packet.hopped(p)
            self.assertEqual(packet.parse(q.to_bytes()).hops, p.hops + 1)
            p = q
        self.assertEqual(p.hops, 255)
        with self.assertRaises(ValueError):                       # hopped_refuses_at_max
            packet.hopped(p)


class SizeLimitTest(FreshHome):
    """Size.lean: limit_is_237, limit_without_network, limit_at_most_237, accepted_fits,
    refused_does_not_fit, utf8_widths."""

    def forager(self, name, *max_packets):
        ident, key = make_user(name)
        net = [FakeNetwork(max_packet=m).endpoint(key) for m in max_packets]
        from glade.config import KEY_PATH
        f = Forager(ident, name, net, Store(KEY_PATH / f"{name}.db"), tick_every=None)
        self.addCleanup(f.store.close)
        return f

    def test_limit_values(self):
        self.assertEqual(self.forager("s1", 383).max_text_bytes, 237)
        self.assertEqual(self.forager("s2").max_text_bytes, 237)                 # no network
        self.assertEqual(self.forager("s3", 5000).max_text_bytes, 237)           # never above 383
        self.assertEqual(self.forager("s4", 383, 200).max_text_bytes, 54)        # smallest wins
        for tiny in (0, 1, 145, 146):
            self.assertEqual(self.forager(f"t{tiny}", tiny).max_text_bytes, 0, tiny)
        self.assertEqual(self.forager("s5", 147).max_text_bytes, 1)

    def test_limit_never_above_237_for_random_networks(self):
        rng = random.Random(3)
        for i in range(30):
            sizes = [rng.randrange(0, 1000) for _ in range(rng.randrange(0, 4))]
            f = self.forager(f"r{i}", *sizes)
            self.assertEqual(f.max_text_bytes, max(0, min([383, *sizes]) - 146))
            self.assertLessEqual(f.max_text_bytes, 237)

    def test_237_bytes_fit_238_do_not_and_the_packet_is_383_bytes(self):
        net = FakeNetwork()
        a_ident, a_key = make_user("sa")
        _, b_key = make_user("sb")
        net.endpoint(b_key).start()                  # bob is online, with no Forager behind it
        from glade.config import KEY_PATH
        a = Forager(a_ident, "sa", [net.endpoint(a_key)], Store(KEY_PATH / "sa.db"), tick_every=None)
        self.addCleanup(a.store.close)
        a.start()
        texts = {                                    # text -> its UTF-8 size
            "a": 1, "a" * 236: 236, "a" * 237: 237,
            "é" * 118: 236, "é" * 118 + "a": 237,
            "🌲" * 59: 236, "🌲" * 59 + "a": 237, "€" * 79: 237,
            "x" + "é" * 118: 237,
        }
        for text, size in texts.items():
            self.assertEqual(len(text.encode()), size)
            b = a.send(b_key, text)
            self.assertEqual(b.msg, text)
            self.assertEqual(len(net.log[-1][2]), size + 146)            # packetLen_eq
            self.assertLessEqual(len(net.log[-1][2]), 383)
        self.assertEqual(len(net.log[-1][2]) if texts else 0, 237 + 146)
        for text in ("a" * 238, "é" * 119, "🌲" * 60, "é" * 118 + "ab", "€" * 80):
            with self.assertRaisesRegex(MessageTooLong, f"{len(text.encode())} of 237"):
                a.send(b_key, text)
        self.assertEqual(len(a.history(b_key)), len(texts))              # refused: not stored

    def test_empty_and_blank_are_refused_even_though_seal_allows_them(self):
        a = self.forager("e1", 383)
        peer = make_user("e-peer")[1]
        for text in ("", " ", "\t\n", "\u00a0", "\u3000"):
            with self.assertRaises(ValueError, msg=repr(text)):
                a.send(peer, text)

    def test_a_packet_of_the_limit_fits_every_network_that_set_it(self):
        a = self.forager("m1", 300, 383)
        self.assertEqual(a.max_text_bytes, 154)
        key = make_user("m-peer")[1]
        a.send(key, "a" * 154)
        with self.assertRaises(MessageTooLong):
            a.send(key, "a" * 155)


class DedupTest(FreshHome):
    """Dedup.lean: never_shown_twice, invalid_changes_nothing, duplicate_changes_nothing,
    restart_changes_nothing, first_copy_is_shown."""

    def setUp(self):
        super().setUp()
        from glade.config import KEY_PATH
        self.path = KEY_PATH / "bob-dedup.db"
        self.alice, self.alice_key = make_user("dd-alice")
        self.bob, self.bob_key = make_user("dd-bob")
        self.shown = []

    def open_bob(self):
        f = Forager(self.bob, "bob", [], Store(self.path), tick_every=None)
        f.subscribe(lambda ev, b: ev == "received" and self.shown.append(b.id))
        return f

    def raw(self, text, to=None, sent_ms=None):
        return packet.seal(self.alice.sig_prv_bytes, to or self.bob_key, text, sent_ms).to_bytes()

    def test_random_streams_with_duplicates_junk_and_restarts_show_each_message_once(self):
        rng = random.Random(4)
        carol_key = make_user("dd-carol")[1]
        valid = [packet.parse(self.raw(f"m{i}", sent_ms=i)) for i in range(25)]
        junk = [dataclasses.replace(valid[0], signature=bytes(64)).to_bytes(),     # forged
                self.raw("not for bob", to=carol_key),                             # other recipient
                self.raw("x")[:100], b"", b"\x01" * 400,                           # junk
                dataclasses.replace(valid[1], ciphertext=bytes(len(valid[1].ciphertext))).to_bytes()]
        f = self.open_bob()
        sent_to_ui = []
        for step in range(400):
            roll = rng.random()
            if roll < 0.05:                                    # restart: close and reopen the file
                f.stop()
                f.store.close()
                f = self.open_bob()
            elif roll < 0.25:
                f.receive(rng.choice(junk))
            else:
                p = rng.choice(valid)
                raw = dataclasses.replace(p, hops=rng.randrange(256)).to_bytes()   # relayed copies
                f.receive(raw)
                sent_to_ui.append(p.id)
        self.addCleanup(f.store.close)
        self.assertEqual(len(self.shown), len(set(self.shown)))                   # never twice
        self.assertEqual(set(self.shown), set(sent_to_ui))                        # first copy shown
        rows = f.store._db.execute("SELECT COUNT(*) FROM seen").fetchone()[0]
        self.assertEqual(rows, len(set(sent_to_ui)))                              # junk not remembered
        self.assertEqual(len(f.history(self.alice_key)), len(set(sent_to_ui)))

    def test_same_packet_from_many_threads_is_shown_once(self):
        f = self.open_bob()
        self.addCleanup(f.store.close)
        raw = self.raw("race")
        start = threading.Barrier(16)

        def hit():
            start.wait()
            for _ in range(10):
                f.receive(raw)
        ts = [threading.Thread(target=hit) for _ in range(16)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.shown), 1)
        self.assertEqual(len(f.history(self.alice_key)), 1)

    def test_copy_arriving_after_a_restart_is_still_a_duplicate(self):
        raw = self.raw("once")
        f = self.open_bob()
        f.receive(raw)
        f.stop()
        f.store.close()
        f = self.open_bob()
        self.addCleanup(f.store.close)
        f.receive(raw)
        f.receive(dataclasses.replace(packet.parse(raw), hops=7).to_bytes())
        self.assertEqual(len(self.shown), 1)


class SilentTransport(Transport):
    """Accepts every send and answers nothing: the test decides if and when the ack comes."""
    max_packet = 383

    def __init__(self):
        self.calls = []

    def start(self):
        pass

    def stop(self):
        pass

    def send(self, packet_bytes, destination, on_result=None):
        self.calls.append(on_result)

    def announce(self, key):
        self._peer_seen(key)


class ModelBasket:
    """The Python twin of Retry.lean's `step`, with the clock the Lean model leaves free:
    `due` is "attempt == 0 or now >= last + backoff(attempt)" exactly as in Forager.tick."""

    def __init__(self, now):
        self.st, self.attempt, self.in_outbox, self.last = "PENDING", 0, True, None
        self.attempt_op(now)                       # send() tries at once

    def attempt_op(self, now):                    # store.start_attempt
        if self.st != "SENT":
            self.attempt, self.st, self.last = self.attempt + 1, "PENDING", now

    def reset(self):                              # store.reset_attempts
        if self.in_outbox:
            self.attempt = 0

    def tick(self, now):
        due = self.attempt == 0 or now >= self.last + fg.backoff(self.attempt)
        if self.in_outbox and self.attempt < fg.MAX_ATTEMPTS and due:
            self.attempt_op(now)

    def peer_back(self, now):
        self.reset()
        if self.in_outbox:
            self.attempt_op(now)

    def ack(self):
        if self.st != "SENT":
            self.st = "SENT"
        self.in_outbox = False

    def nack(self):
        if self.st == "PENDING":
            self.st = "TO_RETRY"

    def restart(self, now):
        self.reset()
        self.tick(now)


class RetryModelTest(FreshHome):
    """Retry.lean, as a differential test: random events (ticks at random times, announces,
    acks, failures, late and repeated results, restarts) hit the real Forager and the model
    twin. After every event they must agree, and the proved properties must hold."""

    def run_sequence(self, seed, events=40):
        rng = random.Random(seed)
        ident, _ = make_user(f"rt{seed}")
        _, peer = make_user(f"rt{seed}-peer")
        clock = [1_800_000_000.0]
        t = SilentTransport()
        from glade.config import KEY_PATH
        f = Forager(ident, "me", [t], Store(KEY_PATH / f"rt{seed}.db"), clock=lambda: clock[0],
                    tick_every=None)
        f.start()
        t.on_peer(f._peer_back)
        b = f.send(peer, "hello")
        model = ModelBasket(clock[0])
        seen_sent = False
        history = [f"send"]
        try:
            for _ in range(events):
                ev = rng.choice(["tick", "tick", "announce", "ack", "nack", "restart", "wait"])
                history.append(ev)
                if ev == "wait":
                    clock[0] += rng.choice([1, 14, 15, 16, 30, 59, 61, 120, 299, 301, 2000])
                elif ev == "tick":
                    f.tick()
                    model.tick(clock[0])
                elif ev == "announce":
                    t.announce(peer)
                    model.peer_back(clock[0])
                elif ev == "ack" and t.calls:
                    rng.choice(t.calls)(True)
                    model.ack()
                elif ev == "nack" and t.calls:
                    rng.choice(t.calls)(False)
                    model.nack()
                elif ev == "restart":
                    f.stop()
                    f.start()
                    model.restart(clock[0])
                real = f.store.get(b.id)
                in_outbox = any(x.id == b.id for x, _ in f.store.unsent())
                where = f"seed {seed} after {history}"
                self.assertEqual((real.state.name, real.attempt, in_outbox),
                                 (model.st, model.attempt, model.in_outbox), where)
                # the proved properties
                self.assertLessEqual(real.attempt, fg.MAX_ATTEMPTS, where)       # attempts_bounded
                if seen_sent:
                    self.assertEqual(real.state, S.SENT, where)                  # sent_absorbing
                seen_sent = seen_sent or real.state == S.SENT
                self.assertEqual(real.state == S.SENT, not in_outbox, where)     # outbox invariant
                if ev in ("announce", "restart") and in_outbox:
                    self.assertLessEqual(real.attempt, 1, where)                 # fresh budget
                    self.assertFalse(fg.gave_up(real), where)
        finally:
            f.stop()
            f.store.close()

    def test_random_event_sequences_agree_with_the_model(self):
        for seed in range(25):
            self.run_sequence(seed)

    def test_announce_during_backoff_sends_at_once_with_a_fresh_budget(self):
        ident, _ = make_user("ab")
        _, peer = make_user("ab-peer")
        clock = [1_800_000_000.0]
        t = SilentTransport()
        from glade.config import KEY_PATH
        f = Forager(ident, "me", [t], Store(KEY_PATH / "ab.db"), clock=lambda: clock[0], tick_every=None)
        self.addCleanup(f.store.close)
        f.start()
        t.on_peer(f._peer_back)
        b = f.send(peer, "x")
        for _ in range(30):                      # run the budget out: 8 attempts, no answer
            clock[0] += fg.BACKOFF_CAP
            f.tick()
            t.calls[-1](False)
        self.assertEqual(f.store.get(b.id).attempt, fg.MAX_ATTEMPTS)
        self.assertTrue(fg.gave_up(f.store.get(b.id)))
        sends = len(t.calls)
        t.announce(peer)                         # no time has passed: still "in backoff"
        self.assertEqual(len(t.calls), sends + 1)
        got = f.store.get(b.id)
        self.assertEqual((got.attempt, got.state), (1, S.PENDING))
        self.assertFalse(fg.gave_up(got))

    def test_backoff_numbers(self):
        self.assertEqual([fg.backoff(n) for n in range(1, 8)], [15, 30, 60, 120, 240, 300, 300])
        self.assertEqual(sum(fg.backoff(n) for n in range(1, fg.MAX_ATTEMPTS)), 1065)   # time_to_give_up
        for n in range(1, 8):
            self.assertLessEqual(fg.backoff(n), fg.backoff(n + 1))                       # backoff_mono


if __name__ == "__main__":
    unittest.main()
