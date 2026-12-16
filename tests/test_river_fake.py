import unittest

from glade.river.fake import FakeNetwork
from glade.river.transport import Transport
from tests import pubkey


class FakeTransportTest(unittest.TestCase):
    def setUp(self):
        self.net = FakeNetwork()
        self.ka, self.kb = pubkey(), pubkey()
        self.a, self.b = self.net.endpoint(self.ka), self.net.endpoint(self.kb)
        self.got, self.peers, self.results = [], [], []
        self.b.on_packet(self.got.append)
        self.b.on_peer(self.peers.append)
        self.a.start()
        self.b.start()

    def test_implements_the_interface(self):
        self.assertIsInstance(self.a, Transport)

    def test_delivers_and_reports_ok(self):
        self.a.send(b"hello", self.kb, self.results.append)
        self.assertEqual(self.got, [b"hello"])
        self.assertEqual(self.results, [True])

    def test_offline_destination_fails_and_delivers_nothing(self):
        self.b.go_offline()
        self.a.send(b"hello", self.kb, self.results.append)
        self.assertEqual((self.got, self.results), ([], [False]))

    def test_offline_sender_fails(self):
        self.a.go_offline()
        self.a.send(b"hello", self.kb, self.results.append)
        self.assertEqual((self.got, self.results), ([], [False]))

    def test_unknown_destination_and_too_big_fail(self):
        self.a.send(b"x", pubkey(), self.results.append)
        self.a.send(b"x" * (self.a.max_packet + 1), self.kb, self.results.append)
        self.assertEqual((self.got, self.results), ([], [False, False]))

    def test_coming_back_online_announces_to_online_peers(self):
        seen_by_a = []
        self.a.on_peer(seen_by_a.append)
        self.b.go_offline()
        self.b.go_online()
        self.assertEqual(seen_by_a, [self.kb])
        self.assertEqual(self.peers, [])           # nobody announced to b

    def test_duplicates_and_inject(self):
        self.net.copies = 2
        self.a.send(b"p", self.kb)
        self.b.inject(b"forged")
        self.assertEqual(self.got, [b"p", b"p", b"forged"])

    def test_send_without_callbacks_registered_is_fine(self):
        c = self.net.endpoint(pubkey())
        c.start()
        self.a.send(b"p", c.key)


if __name__ == "__main__":
    unittest.main()
