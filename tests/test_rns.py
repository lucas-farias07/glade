"""RNS transport, the parts that do not need a running Reticulum (RNS can start only
once per process; the real two-process run is in test_rns_live.py)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import RNS

from glade._mycel import identity, packet
from glade.river import rns
from tests import FreshHome, pubkey


class DestinationTest(FreshHome):
    def test_destination_is_computed_from_the_32_byte_key_alone(self):
        ident = identity.create_identity(None)
        key = identity.user_id(ident)
        mine = RNS.Destination.hash(ident, rns.APP, rns.ASPECT)   # what the owner listens on
        self.assertEqual(rns.destination_hash(key), mine)
        self.assertEqual(identity.public_identity(key).get_public_key(), ident.get_public_key())

    def test_different_keys_different_destinations(self):
        self.assertNotEqual(rns.destination_hash(pubkey()), rns.destination_hash(pubkey()))

    def test_loaded_identity_gives_the_same_destination(self):
        ident = identity.create_identity("pass1")
        again = identity.load_identity("pass1")
        self.assertEqual(rns.destination_hash(identity.user_id(again)),
                         RNS.Destination.hash(ident, rns.APP, rns.ASPECT))


class PayloadLimitTest(FreshHome):
    """The numbers written in docs/03-messages.md."""

    def test_limit_values(self):
        self.assertEqual((RNS.Reticulum.MTU, RNS.Packet.ENCRYPTED_MDU), (500, 383))
        self.assertEqual(rns.MAX_PACKET, 383)
        self.assertEqual(packet.MIN_LEN, 146)
        self.assertEqual(rns.MAX_PACKET - packet.MIN_LEN, 237)

    def _raw_len(self, n):
        dest = RNS.Destination(identity.public_identity(pubkey()), RNS.Destination.OUT,
                               RNS.Destination.SINGLE, rns.APP, rns.ASPECT)
        p = RNS.Packet(dest, b"x" * n)
        p.pack()
        return len(p.raw)

    def test_a_full_packet_fits_with_room_for_a_transport_header(self):
        # direct header is 19 bytes, a packet that went through a transport node has 16 more
        self.assertLessEqual(self._raw_len(rns.MAX_PACKET) + 16, RNS.Reticulum.MTU)

    def test_rns_refuses_far_bigger_payloads(self):
        with self.assertRaises(IOError):
            self._raw_len(RNS.Packet.ENCRYPTED_MDU + 40)

    def test_text_of_exactly_the_limit_makes_a_packet_that_fits(self):
        seed = identity.create_identity(None).sig_prv_bytes
        p = packet.seal(seed, pubkey(), "a" * (rns.MAX_PACKET - packet.MIN_LEN))
        self.assertEqual(len(p.to_bytes()), rns.MAX_PACKET)


class ConfigTest(FreshHome):
    def test_default_config_is_local_only(self):
        path = rns.write_config(Path(tempfile.mkdtemp(dir=os.environ["GLADE_HOME"])) / "ret")
        text = path.read_text()
        self.assertIn("type = AutoInterface", text)
        self.assertNotIn("TCP", text)
        self.assertIn("share_instance = No", text)      # never attach to a user's own rnsd
        self.assertIn("enable_transport = No", text)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def conf(self, **kw):
        path = rns.write_config(Path(os.environ["GLADE_HOME"]) / "ret", **kw)
        from RNS.vendor.configobj import ConfigObj
        return path.read_text(), ConfigObj(str(path))["interfaces"]

    def test_internet_node_is_a_tcp_client(self):
        text, ifaces = self.conf(node="a.example:4965")
        self.assertEqual(set(ifaces), {"Local network", "Internet node"})
        self.assertEqual(dict(ifaces["Internet node"]),
                         {"type": "TCPClientInterface", "enabled": "yes",
                          "target_host": "a.example", "target_port": "4965"})

    def test_ipv6_node_loses_its_brackets(self):
        _, ifaces = self.conf(node="[::1]:4965")
        self.assertEqual(ifaces["Internet node"]["target_host"], "::1")

    def test_hosting_is_a_tcp_server_and_both_can_be_on(self):
        _, ifaces = self.conf(listen_port=5000)
        self.assertEqual(dict(ifaces["Hosted node"]),
                         {"type": "TCPServerInterface", "enabled": "yes",
                          "listen_ip": "0.0.0.0", "listen_port": "5000"})
        _, ifaces = self.conf(node="a.example:1", listen_port=5000)
        self.assertEqual(set(ifaces), {"Local network", "Internet node", "Hosted node"})

    def test_turning_it_off_again_removes_the_interfaces(self):
        self.conf(node="a.example:1", listen_port=5000)
        text, ifaces = self.conf()
        self.assertEqual(set(ifaces), {"Local network"})
        self.assertNotIn("TCP", text)

    def test_config_parses_with_rns_own_parser(self):
        _, ifaces = self.conf(node="a.example:4965")
        self.assertEqual(ifaces["Internet node"]["target_port"], "4965")

    def test_every_interface_is_enabled(self):
        # RNS silently skips an interface without this, which the first live run showed
        _, ifaces = self.conf(node="a.example:4965", listen_port=5000)
        for name in ifaces:
            self.assertTrue(ifaces[name].as_bool("enabled"), name)

    def test_local_network_can_be_left_out(self):
        _, ifaces = self.conf(node="a.example:4965", local=False)
        self.assertEqual(set(ifaces), {"Internet node"})


class AnnounceTest(FreshHome):
    def test_a_few_early_announces_then_the_slow_cycle(self):
        t = rns.RnsTransport(identity.create_identity(None), Path(os.environ["GLADE_HOME"]) / "r",
                             announce_interval=0.2, early_announces=(0.01, 0.01, 0.01))
        t._inbox = mock.Mock()
        import threading
        th = threading.Thread(target=t._announce_loop)
        th.start()
        import time
        time.sleep(0.12)
        self.assertEqual(t._inbox.announce.call_count, 3)    # the early ones, the slow cycle not yet
        time.sleep(0.3)
        self.assertGreaterEqual(t._inbox.announce.call_count, 4)
        t._stop.set()
        th.join(2)
        self.assertFalse(th.is_alive())

    def test_defaults_are_a_few_seconds_apart_then_five_minutes(self):
        self.assertEqual(rns.EARLY_ANNOUNCES, (3.0, 5.0, 10.0))
        self.assertEqual(rns.ANNOUNCE_INTERVAL, 300.0)

    def test_rns_cannot_kill_the_process_while_starting(self):
        with self.assertRaisesRegex(OSError, "could not start"):
            rns._refuse_to_exit()


class SendTest(FreshHome):
    def setUp(self):
        super().setUp()
        self.t = rns.RnsTransport(identity.create_identity(None), Path(os.environ["GLADE_HOME"]) / "r")
        self.results = []

    def send(self, receipt):
        with mock.patch.object(rns.RNS, "Packet") as P:
            P.return_value.send.return_value = receipt
            self.t.send(b"x", pubkey(), self.results.append)

    def test_no_interface_fails_at_once(self):
        self.send(False)
        self.assertEqual(self.results, [False])

    def test_proof_then_timeout_reports_only_once(self):
        receipt = mock.Mock()
        self.send(receipt)
        self.assertEqual(self.results, [])
        receipt.set_timeout.assert_called_once_with(rns.ACK_TIMEOUT)
        receipt.set_delivery_callback.call_args[0][0](receipt)
        receipt.set_timeout_callback.call_args[0][0](receipt)
        self.assertEqual(self.results, [True])

    def test_timeout_reports_failure(self):
        receipt = mock.Mock()
        self.send(receipt)
        receipt.set_timeout_callback.call_args[0][0](receipt)
        self.assertEqual(self.results, [False])

    def test_exception_from_rns_is_a_failure_not_a_crash(self):
        with mock.patch.object(rns.RNS, "Packet", side_effect=IOError("too big")):
            self.t.send(b"x", pubkey(), self.results.append)
        self.assertEqual(self.results, [False])

    def test_incoming_and_announces_reach_callbacks_only_while_running(self):
        got, peers = [], []
        self.t.on_packet(got.append)
        self.t.on_peer(peers.append)
        self.t._received(b"data", None)
        self.t._heard(pubkey())
        self.assertEqual((got, peers), ([], []))
        self.t._running = True
        self.t._received(bytearray(b"data"), None)
        other = pubkey()
        self.t._heard(other)
        self.t._heard(identity.user_id(self.t._identity))   # our own announce is ignored
        self.assertEqual((got, peers), ([b"data"], [other]))


class StartStopTest(FreshHome):
    """RnsTransport.start/stop with the RNS library replaced by mocks (RNS can start only once
    per process; the real thing runs in test_rns_live.py)."""

    def setUp(self):
        super().setUp()
        import signal
        self.signal = signal
        self.addCleanup(setattr, rns.RNS, "panic", rns.RNS.panic)
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        for name in ("Reticulum", "Destination", "Transport"):
            p = mock.patch.object(rns.RNS, name)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        self.dir = Path(os.environ["GLADE_HOME"]) / "ret"
        self.t = rns.RnsTransport(identity.create_identity(None), self.dir,
                                  announce_interval=60, early_announces=(60,))

    def stop(self):
        self.t.stop()
        for th in __import__("threading").enumerate():
            if th.name == "glade-announce":
                th.join(2)
                self.assertFalse(th.is_alive())

    def test_start_writes_the_config_listens_acks_and_announces(self):
        self.t.start()
        self.addCleanup(self.stop)
        self.assertTrue((self.dir / "config").exists())
        kw = self.Reticulum.call_args.kwargs
        self.assertEqual((kw["configdir"], kw["logdest"]), (str(self.dir), rns.RNS.LOG_FILE))
        inbox = self.Destination.return_value
        self.Destination.assert_called_once_with(self.t._identity, self.Destination.IN,
                                                 self.Destination.SINGLE, "glade", "inbox")
        inbox.set_proof_strategy.assert_called_once_with(self.Destination.PROVE_ALL)   # this is the ack
        inbox.set_packet_callback.assert_called_once_with(self.t._received)
        (handler,) = self.Transport.register_announce_handler.call_args.args
        self.assertEqual(handler.aspect_filter, "glade.inbox")
        inbox.announce.assert_called_once_with()                                        # at once
        self.assertTrue(self.t._running)

    def test_stop_unregisters_and_ends_the_announce_thread(self):
        self.t.start()
        self.stop()
        (handler,) = self.Transport.register_announce_handler.call_args.args
        self.Transport.deregister_announce_handler.assert_called_once_with(handler)
        self.Transport.deregister_destination.assert_called_once_with(self.Destination.return_value)
        self.assertFalse(self.t._running)
        got = []
        self.t.on_packet(got.append)
        self.t._received(b"late", None)
        self.assertEqual(got, [])                                # nothing is delivered after stop

    def test_stop_before_start_is_harmless(self):
        self.t.stop()
        self.Transport.deregister_announce_handler.assert_not_called()

    def test_a_failed_start_gives_back_panic_and_ctrl_c(self):
        original_panic, original_int = rns.RNS.panic, self.signal.getsignal(self.signal.SIGINT)
        inside = {}

        def boom(**kw):
            inside["panic"] = rns.RNS.panic
            self.signal.signal(self.signal.SIGINT, self.signal.SIG_IGN)   # what RNS does to Ctrl+C
            raise OSError("port in use")
        self.Reticulum.side_effect = boom
        with self.assertRaisesRegex(OSError, "port in use"):
            self.t.start()
        self.assertIs(inside["panic"], rns._refuse_to_exit)       # RNS could not os._exit while starting
        self.assertIs(rns.RNS.panic, original_panic)
        self.assertEqual(self.signal.getsignal(self.signal.SIGINT), original_int)
        self.assertFalse(self.t._running)
        self.Destination.assert_not_called()                      # nothing half-built

    def test_ctrl_c_handler_is_restored_after_a_good_start_too(self):
        original = self.signal.getsignal(self.signal.SIGINT)
        self.Reticulum.side_effect = lambda **kw: self.signal.signal(self.signal.SIGINT, self.signal.SIG_IGN)
        self.t.start()
        self.addCleanup(self.stop)
        self.assertEqual(self.signal.getsignal(self.signal.SIGINT), original)

    def test_internet_mode_options_reach_the_generated_config(self):
        t = rns.RnsTransport(identity.create_identity(None, path=Path(os.environ["GLADE_HOME"]) / "id2"),
                             self.dir, node="n.example:4965", listen_port=5000, local=False,
                             announce_interval=60, early_announces=(60,))
        t.start()
        self.addCleanup(t.stop)
        text = (self.dir / "config").read_text()
        self.assertIn("target_host = n.example", text)
        self.assertIn("listen_port = 5000", text)
        self.assertNotIn("AutoInterface", text)

    def test_the_announce_handler_hands_over_the_ed25519_key(self):
        key = pubkey()
        seen = []
        rns._Birdsong(seen.append).received_announce(b"hash", mock.Mock(sig_pub_bytes=key), b"")
        self.assertEqual(seen, [key])

    def test_a_failing_announce_does_not_end_the_loop(self):
        self.t._inbox = mock.Mock()
        self.t._inbox.announce.side_effect = RuntimeError("no interface")
        self.t._early = [0.01, 0.01]
        th = __import__("threading").Thread(target=self.t._announce_loop)
        th.start()
        import time
        time.sleep(0.1)
        self.t._stop.set()
        th.join(2)
        self.assertFalse(th.is_alive())
        self.assertEqual(self.t._inbox.announce.call_count, 2)    # both tried despite the first failing


if __name__ == "__main__":
    unittest.main()
